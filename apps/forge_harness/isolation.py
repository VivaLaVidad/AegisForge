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

import datetime
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import traceback
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, TypeVar

T = TypeVar("T")

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOCKFILE = REPO_ROOT / ".aegisforge.lock"
ROLLBACK_ARCHIVE_DIR = REPO_ROOT / "artifacts" / "phase_d7" / "worktree_rollbacks"


class LockAcquisitionError(RuntimeError):
    """Raised when `.aegisforge.lock` is already held by another active operation."""


class ReadBeforeWriteError(RuntimeError):
    """Raised when a mutation is attempted without prior Read-before-Write snapshot capture."""


class FileLockGuard:
    """Atomic OS-level exclusive lockfile guard (`.aegisforge.lock`)."""

    def __init__(self, lock_path: Path = DEFAULT_LOCKFILE, owner: str = "forge_harness") -> None:
        self.lock_path = Path(lock_path)
        self.owner = owner
        self._fd: int | None = None
        self.acquired = False

    def acquire(self) -> None:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        try:
            fd = os.open(str(self.lock_path), flags)
        except FileExistsError as exc:
            holder = ""
            try:
                holder = self.lock_path.read_text(encoding="utf-8").strip()
            except OSError:
                holder = "<unreadable>"
            raise LockAcquisitionError(
                f"LOCK_CONFLICT: {self.lock_path.name} is already held ({holder})"
            ) from exc
        payload = json.dumps({
            "pid": os.getpid(),
            "owner": self.owner,
            "acquired_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        })
        os.write(fd, payload.encode("utf-8"))
        os.close(fd)
        self._fd = None
        self.acquired = True

    def release(self) -> None:
        if self.acquired:
            try:
                if self.lock_path.exists():
                    self.lock_path.unlink()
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
