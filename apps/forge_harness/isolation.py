"""Deterministic Isolation Layer for AegisForge Agent Harness.

Enforces:
1. Lockfile Concurrency Guard (`.aegisforge.lock`) — prevents concurrent overlapping edits.
2. Read-before-Write Snapshot Gate — forces pre-write state/SHA-256 capture before any file mutation.
3. Git Worktree Transaction (`WorktreeTransaction`) — executes candidate edits in an isolated temporary
   git worktree branch and deterministically rolls back & archives full traceback on failure, guaranteeing
   zero pollution of the primary working tree.
4. UE 5.9 `GameThreadSerialQueue` — single-worker FIFO serializer for UE5 asset/PIE writes paired with
   `ParallelVerifyPool` for read-only simulation, PNG QA, and workflow normalization.
"""
from __future__ import annotations

import ctypes
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, TypeVar

from apps.forge_harness.state_store import (
    ProcessProbeFn,
    ProcessProbeStatus,
    atomic_write_json_file,
    conservative_probe_process,
    get_process_creation_time,
)

T = TypeVar("T")

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOCKFILE = REPO_ROOT / ".aegisforge.lock"
ROLLBACK_ARCHIVE_DIR = REPO_ROOT / "artifacts" / "phase_d7" / "worktree_rollbacks"


class LockAcquisitionError(RuntimeError):
    """Raised when `.aegisforge.lock` is already held by another active operation."""


class ReadBeforeWriteError(RuntimeError):
    """Raised when a mutation is attempted without prior Read-before-Write snapshot capture."""


class PathBoundaryError(PermissionError):
    """Raised when a controlled write attempts to escape authorized roots or target forbidden paths."""


class BaselineDriftError(ReadBeforeWriteError):
    """Raised when a protected baseline file hash drifted externally before a controlled write."""


def _is_pid_alive(pid: int, expected_create_time: int | None = None) -> bool:
    """Conservative wrapper over unified 3-state `conservative_probe_process` (NEVER treats UNKNOWN as dead)."""
    status, _ = conservative_probe_process(pid, expected_create_time)
    return status != ProcessProbeStatus.DEAD


class FileLockGuard:
    """Atomic OS-level exclusive lockfile guard (`.aegisforge.lock`) with ownership verification & serialized stale recovery."""

    def __init__(
        self,
        lock_path: Path = DEFAULT_LOCKFILE,
        owner: str = "forge_harness",
        *,
        request_id: str | None = None,
        stale_ttl_seconds: float = 300.0,
        recover_stale: bool = True,
        process_probe: ProcessProbeFn = conservative_probe_process,
    ) -> None:
        self.lock_path = Path(lock_path)
        self.owner = owner
        self.request_id = request_id
        self.stale_ttl_seconds = float(stale_ttl_seconds)
        self.recover_stale = bool(recover_stale)
        self._process_probe = process_probe
        self.lock_id: str = uuid.uuid4().hex
        self.owner_pid: int = os.getpid()
        self.owner_process_create_time: int | None = get_process_creation_time(self.owner_pid)
        self._fd: int | None = None
        self.acquired = False
        self.recovered_stale_lock = False
        self.recovered_stale_info: dict[str, Any] | None = None
        self.release_conflict: bool = False
        self.release_conflict_detail: str | None = None

    def _build_payload(self) -> bytes:
        return json.dumps({
            "protocol_version": 2,
            "lock_id": self.lock_id,
            "pid": self.owner_pid,
            "owner_pid": self.owner_pid,
            "owner_process_create_time": self.owner_process_create_time,
            "owner": self.owner,
            "request_id": self.request_id,
            "acquired_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "recovered_stale_lock": self.recovered_stale_lock,
        }).encode("utf-8")

    def _try_acquire_with_serialized_stale_recovery(self) -> int | None:
        """Serialized fail-closed stale lock recovery using a dedicated O_CREAT|O_EXCL recovery mutex.

        Returns an open exclusive fd for `self.lock_path` on success, or None if recovery is refused/lost.
        NEVER removes a lock whose owner is ALIVE, UNKNOWN, corrupted, or replaced mid-check.
        """
        if not self.recover_stale or not self.lock_path.exists():
            return None
        recover_mutex = self.lock_path.parent / f".{self.lock_path.name}.recover.lock"
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        try:
            rfd = os.open(str(recover_mutex), flags)
        except FileExistsError:
            # Another process is actively recovering this stale lock -> fail closed
            return None
        try:
            os.write(rfd, f"pid={os.getpid()}".encode("utf-8"))
            os.close(rfd)
            if not self.lock_path.exists():
                return None
            try:
                raw = self.lock_path.read_text(encoding="utf-8").strip()
                meta = json.loads(raw) if raw else None
            except (OSError, json.JSONDecodeError):
                return None
            if not isinstance(meta, dict):
                return None

            holder_pid = meta.get("owner_pid", meta.get("pid"))
            holder_ct = meta.get("owner_process_create_time")
            holder_lock_id = meta.get("lock_id")
            if not isinstance(holder_pid, int) or holder_pid <= 0:
                return None

            probe_status, probe_detail = self._process_probe(holder_pid, holder_ct)
            if probe_status != ProcessProbeStatus.DEAD:
                # Conservative: ALIVE or UNKNOWN -> NEVER steal lock!
                return None

            acq_str = meta.get("acquired_at_utc")
            age_sec: float | None = None
            if isinstance(acq_str, str) and acq_str:
                try:
                    acq_dt = datetime.datetime.fromisoformat(acq_str.replace("Z", "+00:00"))
                    age_sec = (datetime.datetime.now(datetime.timezone.utc) - acq_dt).total_seconds()
                except ValueError:
                    age_sec = None
            if age_sec is None:
                try:
                    age_sec = datetime.datetime.now(datetime.timezone.utc).timestamp() - self.lock_path.stat().st_mtime
                except OSError:
                    return None
            if age_sec < self.stale_ttl_seconds:
                return None

            # Re-verify lock identity immediately before unlinking to prevent deleting a newly replaced lock
            try:
                raw_again = self.lock_path.read_text(encoding="utf-8").strip()
                meta_again = json.loads(raw_again) if raw_again else None
            except (OSError, json.JSONDecodeError):
                return None
            if not isinstance(meta_again, dict):
                return None
            if meta_again.get("lock_id") != holder_lock_id or meta_again.get("owner_pid", meta_again.get("pid")) != holder_pid:
                return None

            try:
                self.lock_path.unlink()
            except OSError:
                return None

            self.recovered_stale_lock = True
            self.recovered_stale_info = {
                "previous_lock_id": holder_lock_id,
                "previous_pid": holder_pid,
                "previous_owner": meta.get("owner"),
                "previous_acquired_at_utc": acq_str,
                "age_seconds": round(age_sec, 3),
                "probe_detail": probe_detail,
                "recovered_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }
            try:
                return os.open(str(self.lock_path), flags)
            except FileExistsError:
                self.recovered_stale_lock = False
                return None
        finally:
            try:
                if recover_mutex.exists():
                    recover_mutex.unlink()
            except OSError:
                pass

    def acquire(self) -> None:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self.lock_id = uuid.uuid4().hex
        self.owner_pid = os.getpid()
        self.owner_process_create_time = get_process_creation_time(self.owner_pid)
        self.release_conflict = False
        self.release_conflict_detail = None
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        try:
            fd = os.open(str(self.lock_path), flags)
        except FileExistsError as exc:
            fd_recovered = self._try_acquire_with_serialized_stale_recovery()
            if fd_recovered is None:
                holder = ""
                try:
                    holder = self.lock_path.read_text(encoding="utf-8").strip()
                except OSError:
                    holder = "<unreadable>"
                raise LockAcquisitionError(
                    f"LOCK_CONFLICT: {self.lock_path.name} is already held ({holder})"
                ) from exc
            fd = fd_recovered
        try:
            os.write(fd, self._build_payload())
            os.fsync(fd)
        finally:
            os.close(fd)
        self._fd = None
        self.acquired = True

    def release(self) -> bool:
        """Ownership-verified release: ONLY unlinks if disk lockfile still matches our lock_id and owner_pid."""
        if not self.acquired:
            return False
        try:
            if not self.lock_path.exists():
                self.release_conflict = True
                self.release_conflict_detail = "Lockfile disappeared before release"
                return False
            try:
                disk = json.loads(self.lock_path.read_text(encoding="utf-8").strip())
            except (OSError, json.JSONDecodeError) as exc:
                self.release_conflict = True
                self.release_conflict_detail = f"Lockfile unreadable/corrupted on release: {exc}"
                return False
            if not isinstance(disk, dict) or disk.get("lock_id") != self.lock_id or disk.get("owner_pid", disk.get("pid")) != self.owner_pid:
                self.release_conflict = True
                self.release_conflict_detail = (
                    f"OWNERSHIP_MISMATCH: expected lock_id={self.lock_id} pid={self.owner_pid}, "
                    f"found lock_id={disk.get('lock_id') if isinstance(disk, dict) else None} "
                    f"pid={disk.get('owner_pid', disk.get('pid')) if isinstance(disk, dict) else None}"
                )
                return False
            self.lock_path.unlink()
            return True
        finally:
            self.acquired = False

    def __enter__(self) -> "FileLockGuard":
        self.acquire()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.release()


@dataclass(frozen=True)
class FileStateRecord:
    path: str
    exists: bool
    size_bytes: int
    sha256: str
    captured_at_utc: str


class ReadBeforeWriteSnapshot:
    """Enforces ibrews/ue5-mcp Read-before-Write discipline via SHA-256 pre-write snapshots."""

    def __init__(self) -> None:
        self._snapshots: dict[str, FileStateRecord] = {}

    @staticmethod
    def _hash_path(p: Path) -> tuple[bool, int, str]:
        if not p.exists():
            return False, 0, ""
        data = p.read_bytes()
        return True, len(data), hashlib.sha256(data).hexdigest()

    def capture_before_write(self, path: str | Path) -> FileStateRecord:
        rp = str(Path(path).resolve())
        exists, size_b, sha = self._hash_path(Path(rp))
        rec = FileStateRecord(
            path=rp,
            exists=exists,
            size_bytes=size_b,
            sha256=sha,
            captured_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        )
        self._snapshots[rp] = rec
        return rec

    def assert_ready_for_write(self, path: str | Path) -> FileStateRecord:
        rp = str(Path(path).resolve())
        rec = self._snapshots.get(rp)
        if rec is None:
            raise ReadBeforeWriteError(f"READ_BEFORE_WRITE_VIOLATION: must capture snapshot before writing {rp}")
        exists_now, _, sha_now = self._hash_path(Path(rp))
        if exists_now != rec.exists or sha_now != rec.sha256:
            raise ReadBeforeWriteError(
                f"CONCURRENT_DRIFT_DETECTED: {rp} changed since snapshot ({rec.sha256[:12]} -> {sha_now[:12]})"
            )
        return rec

    def write_text_checked(self, path: str | Path, content: str, encoding: str = "utf-8") -> FileStateRecord:
        target = Path(path).resolve()
        self.assert_ready_for_write(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding=encoding)
        return self.capture_before_write(target)

    def dump_manifest(self) -> list[dict[str, Any]]:
        return [
            {
                "path": r.path,
                "exists": r.exists,
                "size_bytes": r.size_bytes,
                "sha256": r.sha256,
                "captured_at_utc": r.captured_at_utc,
            }
            for r in self._snapshots.values()
        ]


class ControlledWriteGuard(ReadBeforeWriteSnapshot):
    """Application-level controlled write guard enforcing path boundaries, symlink/junction checks,
    and protected baseline SHA-256 drift detection (RT-06).

    NOTE: Application-level WriteGuard constrains all controlled harness write paths,
    and is NOT an OS-level process sandbox.
    """

    def __init__(
        self,
        *,
        allowed_roots: list[Path],
        forbidden_paths: list[Path] | None = None,
        protected_files: list[Path] | None = None,
    ) -> None:
        super().__init__()
        self.allowed_roots: list[Path] = [Path(os.path.realpath(str(p))) for p in allowed_roots]
        default_forbidden = [REPO_ROOT / "data" / "releases"]
        self.forbidden_paths: list[Path] = [
            Path(os.path.realpath(str(p))) for p in (forbidden_paths if forbidden_paths is not None else default_forbidden)
        ]
        self._protected_baselines: dict[Path, str] = {}
        for pf in (protected_files or []):
            rp = Path(os.path.realpath(str(pf)))
            _, _, sha = self._hash_path(rp)
            self._protected_baselines[rp] = sha

    @staticmethod
    def _is_within(child: Path, parent: Path) -> bool:
        c = os.path.normcase(os.path.realpath(str(child)))
        p = os.path.normcase(os.path.realpath(str(parent)))
        try:
            return os.path.commonpath([c, p]) == p
        except ValueError:
            return False

    def validate_target_path(self, target: str | Path) -> Path:
        raw_p = Path(target)
        if ".." in raw_p.parts:
            raise PathBoundaryError(f"PATH_TRAVERSAL_BLOCKED: '..' segment forbidden in target path: {target}")

        # Resolve symlinks & Windows NTFS junctions via os.path.realpath
        real_target = Path(os.path.realpath(str(raw_p)))

        for forb in self.forbidden_paths:
            if self._is_within(real_target, forb):
                raise PathBoundaryError(
                    f"FORBIDDEN_PATH_BLOCKED: refusing to write inside protected path '{forb}': {real_target}"
                )

        if not any(self._is_within(real_target, root) for root in self.allowed_roots):
            raise PathBoundaryError(
                f"OUTSIDE_ALLOWED_ROOTS: '{real_target}' escapes authorized roots {[str(r) for r in self.allowed_roots]}"
            )
        return real_target

    def verify_protected_baselines(self) -> None:
        for rp, expected_sha in self._protected_baselines.items():
            _, _, actual_sha = self._hash_path(rp)
            if actual_sha != expected_sha:
                raise BaselineDriftError(
                    f"BASELINE_DRIFT_DETECTED: protected file '{rp}' drifted externally "
                    f"({expected_sha[:12]} -> {actual_sha[:12]}); aborting write."
                )

    def write_json_atomic(self, path: str | Path, payload: Any) -> Path:
        real_target = self.validate_target_path(path)
        self.verify_protected_baselines()
        atomic_write_json_file(real_target, payload)
        return real_target

    def write_text_atomic(self, path: str | Path, content: str, encoding: str = "utf-8") -> Path:
        real_target = self.validate_target_path(path)
        self.verify_protected_baselines()
        real_target.parent.mkdir(parents=True, exist_ok=True)
        tmp = real_target.parent / f".{real_target.name}.tmp.{uuid.uuid4().hex}"
        try:
            with open(tmp, "wb") as f:
                f.write(content.encode(encoding))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, real_target)
        except Exception:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
            raise
        return real_target


@dataclass
class WorktreeContext:
    tx_id: str
    worktree_path: Path
    branch_name: str
    snapshot: ReadBeforeWriteSnapshot
    rolled_back: bool = False
    rollback_archive_path: Path | None = None


class WorktreeTransaction:
    """Isolated Git Worktree transaction with Lockfile guard & automatic rollback/traceback archive on failure."""

    def __init__(
        self,
        repo_root: Path = REPO_ROOT,
        *,
        lock_path: Path | None = None,
        rollback_dir: Path = ROLLBACK_ARCHIVE_DIR,
        owner: str = "worktree_tx",
        keep_on_success: bool = False,
    ) -> None:
        self.repo_root = Path(repo_root).resolve()
        self.lock_guard = FileLockGuard(lock_path or (self.repo_root / ".aegisforge.lock"), owner=owner)
        self.rollback_dir = Path(rollback_dir)
        self.keep_on_success = keep_on_success
        self.tx_id = f"wt_{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        self.branch_name = f"aegis-{self.tx_id}"
        self._tmp_root: Path | None = None
        self.ctx: WorktreeContext | None = None

    def _run_git(self, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=str(self.repo_root),
            capture_output=True,
            text=True,
            check=check,
            timeout=60,
        )

    def __enter__(self) -> WorktreeContext:
        self.lock_guard.acquire()
        try:
            self._tmp_root = Path(tempfile.mkdtemp(prefix=f"aegisforge_{self.tx_id}_"))
            wt_dir = self._tmp_root / "wt"
            res = self._run_git(["worktree", "add", "-b", self.branch_name, str(wt_dir), "HEAD"], check=False)
            if res.returncode != 0:
                raise RuntimeError(f"git worktree add failed: {res.stderr.strip() or res.stdout.strip()}")
            self.ctx = WorktreeContext(
                tx_id=self.tx_id,
                worktree_path=wt_dir,
                branch_name=self.branch_name,
                snapshot=ReadBeforeWriteSnapshot(),
            )
            return self.ctx
        except Exception:
            self._teardown_worktree()
            self.lock_guard.release()
            raise

    def _teardown_worktree(self) -> None:
        if self.ctx is not None:
            self._run_git(["worktree", "remove", "--force", str(self.ctx.worktree_path)], check=False)
            self._run_git(["worktree", "prune"], check=False)
            self._run_git(["branch", "-D", self.branch_name], check=False)
        if self._tmp_root is not None and self._tmp_root.exists():
            shutil.rmtree(self._tmp_root, ignore_errors=True)

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        try:
            if exc_type is not None and self.ctx is not None:
                self.ctx.rolled_back = True
                self.rollback_dir.mkdir(parents=True, exist_ok=True)
                archive_path = self.rollback_dir / f"{self.tx_id}_rollback.json"
                archive_payload = {
                    "tx_id": self.tx_id,
                    "branch_name": self.branch_name,
                    "rolled_back_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    "exception_type": exc_type.__name__,
                    "exception_message": str(exc),
                    "traceback": "".join(traceback.format_exception(exc_type, exc, tb)),
                    "snapshots": self.ctx.snapshot.dump_manifest(),
                }
                archive_path.write_text(json.dumps(archive_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                self.ctx.rollback_archive_path = archive_path
                self._teardown_worktree()
            elif not self.keep_on_success:
                self._teardown_worktree()
        finally:
            self.lock_guard.release()
        return False  # Never silently swallow exceptions


class GameThreadSerialQueue:
    """Single-queue FIFO serializer enforcing UE 5.9 GameThread safety for all UE asset writes & PIE runs."""

    def __init__(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ue5_gamethread")
        self._lock = threading.Lock()
        self._in_flight = 0
        self.max_concurrent_observed = 0
        self.completed_tasks: list[str] = []

    def submit(self, task_name: str, fn: Callable[..., T], *args: Any, **kwargs: Any) -> Future[T]:
        def _wrapped() -> T:
            with self._lock:
                self._in_flight += 1
                self.max_concurrent_observed = max(self.max_concurrent_observed, self._in_flight)
            try:
                return fn(*args, **kwargs)
            finally:
                with self._lock:
                    self._in_flight -= 1
                    self.completed_tasks.append(task_name)

        return self._pool.submit(_wrapped)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=True)


class ParallelVerifyPool:
    """Parallel execution lane for read-only CRN sims, PNG QA, and workflow normalization."""

    def __init__(self, max_workers: int = 4) -> None:
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="forge_verify")

    def run_all(self, tasks: list[tuple[str, Callable[[], Any]]]) -> dict[str, Any]:
        futs = {name: self._pool.submit(fn) for name, fn in tasks}
        return {name: fut.result() for name, fut in futs.items()}

    def shutdown(self) -> None:
        self._pool.shutdown(wait=True)
