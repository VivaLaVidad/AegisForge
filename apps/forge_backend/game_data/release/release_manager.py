"""Immutable Content Release Manager with SHA-256 sealing, exclusive locking, atomic pointer swap & rollback.

Filesystem atomicity boundary:
- Writes temp files in the same directory, flushes + calls `os.fsync(fd)`, then swaps via `os.replace`.
- Concurrent publish/rollback protection uses an OS-level exclusive lockfile (`os.O_CREAT | os.O_EXCL`).
- Guarantees zero half-written files or corrupted active pointers on single-host local storage.
- Windows NTFS does not expose POSIX directory-level `fsync(dir_fd)`, and multi-host deployments
  would require a shared DB/consensus lock; this boundary is documented explicitly.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from apps.forge_backend.game_data.release.manifest import (
    ActiveReleasePointer,
    ContentReleaseManifest,
    CorruptedReleaseError,
    ReleaseAlreadyExistsError,
    ReleaseAuditEntry,
    ReleaseConflictError,
    ReleaseNotFoundError,
    ReleaseStateError,
    ReleaseStatus,
    validate_release_transition,
)
from apps.forge_backend.game_data.schemas.entities import (
    GAME_DATA_SCHEMA_VERSION,
    BestiaryCatalogSpec,
    CanonicalGameDataBundle,
    CardEntitySpec,
    EventsCatalogSpec,
)
from apps.forge_backend.game_data.validators.rules import (
    BundleValidationReport,
    validate_game_data_bundle,
)


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _atomic_write_bytes(target: Path, data: bytes, *, pre_replace_hook: Callable[[Path], None] | None = None) -> None:
    """Write bytes to a sibling temp file, fsync to disk, and atomically replace target."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.parent / f".{target.name}.tmp.{uuid.uuid4().hex}"
    try:
        with open(tmp_path, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if pre_replace_hook is not None:
            pre_replace_hook(tmp_path)
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _atomic_write_json(
    target: Path,
    payload: Any,
    *,
    pre_replace_hook: Callable[[Path], None] | None = None,
) -> None:
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    _atomic_write_bytes(target, encoded, pre_replace_hook=pre_replace_hook)


class ContentReleaseManager:
    """Manages immutable versioned game content releases under `data/releases/`."""

    ENTITY_FILENAMES: dict[str, str] = {
        "cards": "card_catalog.json",
        "bestiary": "liaozhai_bestiary.json",
        "events": "liaozhai_events.json",
    }

    def __init__(self, releases_root: Path) -> None:
        self.releases_root = releases_root.resolve()
        self.snapshots_dir = self.releases_root / "snapshots"
        self.active_pointer_path = self.releases_root / "active_release.json"
        self.lock_path = self.releases_root / "active_release.lock"
        self.audit_log_path = self.releases_root / "release_audit.jsonl"

    @contextmanager
    def _exclusive_switch_lock(self, *, actor: str, operation: str):
        self.releases_root.mkdir(parents=True, exist_ok=True)
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        try:
            fd = os.open(str(self.lock_path), flags)
        except FileExistsError as exc:
            raise ReleaseConflictError(
                f"Concurrent release lock active at '{self.lock_path.name}' during {operation}; "
                "another publish or rollback operation is in progress."
            ) from exc
        try:
            lock_meta = json.dumps(
                {"pid": os.getpid(), "actor": actor, "operation": operation, "acquired_at": _utc_iso()},
                ensure_ascii=False,
            ).encode("utf-8")
            os.write(fd, lock_meta)
            os.fsync(fd)
            os.close(fd)
            yield
        finally:
            try:
                if self.lock_path.exists():
                    self.lock_path.unlink()
            except OSError:
                pass

    def _append_audit(
        self,
        *,
        action: str,
        release_id: str,
        actor: str,
        status: str,
        from_release_id: str | None = None,
        to_release_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> ReleaseAuditEntry:
        self.releases_root.mkdir(parents=True, exist_ok=True)
        entry = ReleaseAuditEntry(
            event_id=f"rel_evt_{uuid.uuid4().hex[:16]}",
            timestamp=_utc_iso(),
            action=action,  # type: ignore[arg-type]
            release_id=release_id,
            actor=actor,
            from_release_id=from_release_id,
            to_release_id=to_release_id,
            status=status,
            details=details or {},
        )
        line = (json.dumps(entry.model_dump(mode="json"), ensure_ascii=False) + "\n").encode("utf-8")
        with open(self.audit_log_path, "ab") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
        return entry

    def _snapshot_dir(self, release_id: str) -> Path:
        # Validate via model regex indirectly by rejecting unsafe paths
        if "/" in release_id or "\\" in release_id or ".." in release_id or not release_id.strip():
            raise ReleaseNotFoundError(f"Invalid release_id: {release_id!r}")
        snap = (self.snapshots_dir / release_id).resolve()
        if not snap.is_relative_to(self.snapshots_dir.resolve()):
            raise ReleaseNotFoundError(f"Release path escapes snapshots directory: {release_id!r}")
        return snap

    def get_manifest(self, release_id: str) -> ContentReleaseManifest:
        snap = self._snapshot_dir(release_id)
        manifest_path = snap / "manifest.json"
        if not snap.is_dir() or not manifest_path.is_file():
            raise ReleaseNotFoundError(f"Release snapshot '{release_id}' not found.")
        try:
            raw = json.loads(manifest_path.read_text(encoding="utf-8"))
            return ContentReleaseManifest.model_validate(raw)
        except Exception as exc:
            raise CorruptedReleaseError(f"Corrupted manifest.json in release '{release_id}': {exc}") from exc

    def get_active_pointer(self) -> ActiveReleasePointer | None:
        if not self.active_pointer_path.is_file():
            return None
        try:
            raw = json.loads(self.active_pointer_path.read_text(encoding="utf-8"))
            return ActiveReleasePointer.model_validate(raw)
        except Exception as exc:
            raise CorruptedReleaseError(f"Corrupted active_release.json: {exc}") from exc

    def list_releases(self) -> list[ContentReleaseManifest]:
        if not self.snapshots_dir.is_dir():
            return []
        manifests: list[ContentReleaseManifest] = []
        for entry in sorted(self.snapshots_dir.iterdir()):
            if entry.is_dir() and not entry.name.startswith(".staging."):
                if (entry / "manifest.json").is_file():
                    manifests.append(self.get_manifest(entry.name))
        return manifests

    def verify_snapshot_integrity(self, release_id: str) -> tuple[ContentReleaseManifest, CanonicalGameDataBundle]:
        """Re-verify every entity file's SHA-256, schema validity, and canonical bundle SHA-256."""
        manifest = self.get_manifest(release_id)
        snap = self._snapshot_dir(release_id)

        for key, rel_fname in manifest.entity_files.items():
            fpath = (snap / rel_fname).resolve()
            if not fpath.is_relative_to(snap) or not fpath.is_file():
                raise CorruptedReleaseError(
                    f"Release '{release_id}' missing required entity file '{rel_fname}' (key={key})."
                )
            expected = manifest.file_sha256.get(rel_fname)
            actual = _sha256_file(fpath)
            if not expected or actual != expected:
                raise CorruptedReleaseError(
                    f"SHA-256 mismatch for '{rel_fname}' in release '{release_id}': "
                    f"expected={expected}, actual={actual}."
                )

        try:
            raw_cards = json.loads((snap / manifest.entity_files["cards"]).read_text(encoding="utf-8"))
            raw_bestiary = json.loads((snap / manifest.entity_files["bestiary"]).read_text(encoding="utf-8"))
            raw_events = json.loads((snap / manifest.entity_files["events"]).read_text(encoding="utf-8"))
            bundle = CanonicalGameDataBundle(
                schema_version=manifest.schema_version,
                content_version=manifest.content_version,
                cards=[CardEntitySpec.model_validate(c) for c in raw_cards],
                bestiary=BestiaryCatalogSpec.model_validate(raw_bestiary),
                events=EventsCatalogSpec.model_validate(raw_events),
            )
        except Exception as exc:
            raise CorruptedReleaseError(f"Schema failure while verifying release '{release_id}': {exc}") from exc

        actual_bundle_hash = bundle.compute_bundle_sha256()
        if actual_bundle_hash != manifest.bundle_sha256:
            raise CorruptedReleaseError(
                f"Canonical bundle SHA-256 mismatch in release '{release_id}': "
                f"expected={manifest.bundle_sha256}, actual={actual_bundle_hash}."
            )
        return manifest, bundle

    def create_draft_release(
        self,
        *,
        release_id: str,
        content_version: str,
        source_dir: Path,
        source_version: str,
        change_summary: str,
        parent_release_id: str | None = None,
        actor: str = "release-operator",
    ) -> ContentReleaseManifest:
        """Create an immutable DRAFT snapshot from canonical JSON files using staging + atomic directory move."""
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        final_dir = self._snapshot_dir(release_id)
        if final_dir.exists():
            raise ReleaseAlreadyExistsError(
                f"Immutable release '{release_id}' already exists and cannot be overwritten."
            )

        src = source_dir.resolve()
        raw_bytes: dict[str, bytes] = {}
        for _key, fname in self.ENTITY_FILENAMES.items():
            fpath = src / fname
            if not fpath.is_file():
                raise ReleaseNotFoundError(f"Source entity file missing: {fpath}")
            raw_bytes[fname] = fpath.read_bytes()

        # Strictly parse & validate entities before creating snapshot
        raw_cards = json.loads(raw_bytes["card_catalog.json"].decode("utf-8"))
        raw_bestiary = json.loads(raw_bytes["liaozhai_bestiary.json"].decode("utf-8"))
        raw_events = json.loads(raw_bytes["liaozhai_events.json"].decode("utf-8"))
        bundle = CanonicalGameDataBundle(
            schema_version=GAME_DATA_SCHEMA_VERSION,
            content_version=content_version,
            cards=[CardEntitySpec.model_validate(c) for c in raw_cards],
            bestiary=BestiaryCatalogSpec.model_validate(raw_bestiary),
            events=EventsCatalogSpec.model_validate(raw_events),
        )

        file_sha256 = {fname: _sha256_bytes(content) for fname, content in raw_bytes.items()}
        enemy_count = sum(len(w.enemies) for w in bundle.bestiary.waves)
        manifest = ContentReleaseManifest(
            release_id=release_id,
            schema_version=GAME_DATA_SCHEMA_VERSION,
            content_version=content_version,
            created_at=_utc_iso(),
            source_version=source_version,
            parent_release_id=parent_release_id,
            entity_files=dict(self.ENTITY_FILENAMES),
            file_sha256=file_sha256,
            bundle_sha256=bundle.compute_bundle_sha256(),
            validation_status="NOT_VALIDATED",
            release_status=ReleaseStatus.DRAFT,
            change_summary=change_summary,
            entity_counts={
                "cards": len(bundle.cards),
                "waves": len(bundle.bestiary.waves),
                "enemies": enemy_count,
                "events": len(bundle.events.events),
            },
        )

        staging_dir = self.snapshots_dir / f".staging.{release_id}.{uuid.uuid4().hex}"
        staging_dir.mkdir(parents=True, exist_ok=False)
        try:
            for fname, content in raw_bytes.items():
                _atomic_write_bytes(staging_dir / fname, content)
            _atomic_write_json(staging_dir / "manifest.json", manifest.model_dump(mode="json"))
            os.replace(staging_dir, final_dir)
        except Exception:
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)
            raise

        self._append_audit(
            action="CREATE_DRAFT",
            release_id=release_id,
            actor=actor,
            status=manifest.release_status.value,
            details={"content_version": content_version, "bundle_sha256": manifest.bundle_sha256},
        )
        return manifest

    def validate_release(
        self,
        release_id: str,
        *,
        strict_copy_as_blocker: bool = False,
        actor: str = "validator",
    ) -> tuple[ContentReleaseManifest, BundleValidationReport]:
        """Run deterministic rule validation on a DRAFT snapshot and advance to VALIDATED if passed."""
        manifest, bundle = self.verify_snapshot_integrity(release_id)
        if manifest.release_status != ReleaseStatus.DRAFT:
            raise ReleaseStateError(
                f"Release '{release_id}' must be in DRAFT status to validate (current={manifest.release_status.value})."
            )

        report = validate_game_data_bundle(bundle, strict_copy_as_blocker=strict_copy_as_blocker)
        snap = self._snapshot_dir(release_id)
        report_fname = "validation_report.json"
        _atomic_write_json(snap / report_fname, report.model_dump(mode="json"))

        if report.passed:
            validate_release_transition(manifest.release_status, ReleaseStatus.VALIDATED)
            updated = manifest.model_copy(
                update={
                    "validation_status": "PASSED",
                    "validation_report_file": report_fname,
                    "validation_summary": {
                        "passed": True,
                        "blocker_count": report.blocker_count,
                        "warning_count": report.warning_count,
                        "copy_drift_count": report.copy_drift_count,
                        "strict_copy_as_blocker": strict_copy_as_blocker,
                    },
                    "release_status": ReleaseStatus.VALIDATED,
                }
            )
        else:
            updated = manifest.model_copy(
                update={
                    "validation_status": "FAILED",
                    "validation_report_file": report_fname,
                    "validation_summary": {
                        "passed": False,
                        "blocker_count": report.blocker_count,
                        "warning_count": report.warning_count,
                        "copy_drift_count": report.copy_drift_count,
                        "strict_copy_as_blocker": strict_copy_as_blocker,
                    },
                }
            )
        _atomic_write_json(snap / "manifest.json", updated.model_dump(mode="json"))
        self._append_audit(
            action="VALIDATE",
            release_id=release_id,
            actor=actor,
            status=updated.validation_status,
            details=updated.validation_summary,
        )
        return updated, report

    def approve_release(
        self,
        release_id: str,
        *,
        approved_by: str,
        reason: str,
    ) -> ContentReleaseManifest:
        """Approve a VALIDATED snapshot before publishing."""
        manifest, _bundle = self.verify_snapshot_integrity(release_id)
        validate_release_transition(manifest.release_status, ReleaseStatus.APPROVED)
        if manifest.validation_status != "PASSED":
            raise ReleaseStateError(
                f"Cannot approve release '{release_id}': validation_status={manifest.validation_status}."
            )
        updated = manifest.model_copy(
            update={
                "release_status": ReleaseStatus.APPROVED,
                "approved_by": approved_by,
                "approved_at": _utc_iso(),
                "approval_reason": reason,
            }
        )
        _atomic_write_json(self._snapshot_dir(release_id) / "manifest.json", updated.model_dump(mode="json"))
        self._append_audit(
            action="APPROVE",
            release_id=release_id,
            actor=approved_by,
            status=updated.release_status.value,
            details={"reason": reason},
        )
        return updated

    def reject_release(
        self,
        release_id: str,
        *,
        actor: str,
        reason: str,
    ) -> ContentReleaseManifest:
        manifest = self.get_manifest(release_id)
        validate_release_transition(manifest.release_status, ReleaseStatus.REJECTED)
        updated = manifest.model_copy(
            update={
                "release_status": ReleaseStatus.REJECTED,
                "approved_by": actor,
                "approved_at": _utc_iso(),
                "approval_reason": reason,
            }
        )
        _atomic_write_json(self._snapshot_dir(release_id) / "manifest.json", updated.model_dump(mode="json"))
        self._append_audit(
            action="REJECT",
            release_id=release_id,
            actor=actor,
            status=updated.release_status.value,
            details={"reason": reason},
        )
        return updated

    def publish_release(
        self,
        release_id: str,
        *,
        actor: str = "release-operator",
        reason: str = "publish approved content release",
        pre_replace_hook: Callable[[Path], None] | None = None,
    ) -> tuple[ContentReleaseManifest, ActiveReleasePointer]:
        """Atomically promote an APPROVED snapshot to Active Release under exclusive lock."""
        with self._exclusive_switch_lock(actor=actor, operation=f"publish:{release_id}"):
            manifest, _bundle = self.verify_snapshot_integrity(release_id)
            validate_release_transition(manifest.release_status, ReleaseStatus.PUBLISHED)
            if manifest.validation_status != "PASSED":
                raise ReleaseStateError(
                    f"Cannot publish release '{release_id}': validation_status={manifest.validation_status}."
                )

            current_ptr = self.get_active_pointer()
            previous_id = current_ptr.active_release_id if current_ptr is not None else None
            now_iso = _utc_iso()

            published_manifest = manifest.model_copy(
                update={
                    "release_status": ReleaseStatus.PUBLISHED,
                    "published_at": now_iso,
                }
            )
            manifest_bytes = (
                json.dumps(published_manifest.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"
            ).encode("utf-8")
            manifest_sha = _sha256_bytes(manifest_bytes)

            new_pointer = ActiveReleasePointer(
                active_release_id=release_id,
                content_version=published_manifest.content_version,
                schema_version=published_manifest.schema_version,
                bundle_sha256=published_manifest.bundle_sha256,
                manifest_sha256=manifest_sha,
                switched_at=now_iso,
                switched_by=actor,
                previous_release_id=previous_id,
                switch_reason=reason,
                switch_type="PUBLISH",
            )

            manifest_path = self._snapshot_dir(release_id) / "manifest.json"
            original_manifest_bytes = manifest_path.read_bytes()

            try:
                # 1. Seal manifest.json as PUBLISHED first so concurrent readers never observe
                #    active_release.json pointing to an unsealed or hash-mismatched manifest.
                _atomic_write_bytes(manifest_path, manifest_bytes)
                # 2. Atomically swap active_release.json as the single commit point.
                _atomic_write_json(
                    self.active_pointer_path,
                    new_pointer.model_dump(mode="json"),
                    pre_replace_hook=pre_replace_hook,
                )
            except Exception as exc:
                # Revert manifest.json back to APPROVED if the pointer swap failed.
                try:
                    _atomic_write_bytes(manifest_path, original_manifest_bytes)
                except OSError:
                    pass
                self._append_audit(
                    action="SWITCH_FAILED",
                    release_id=release_id,
                    actor=actor,
                    from_release_id=previous_id,
                    to_release_id=release_id,
                    status="FAILED",
                    details={"error": str(exc)},
                )
                raise

            self._append_audit(
                action="PUBLISH",
                release_id=release_id,
                actor=actor,
                from_release_id=previous_id,
                to_release_id=release_id,
                status="PUBLISHED",
                details={"reason": reason, "bundle_sha256": published_manifest.bundle_sha256},
            )
            return published_manifest, new_pointer

    def rollback_to_release(
        self,
        target_release_id: str,
        *,
        actor: str = "release-operator",
        reason: str = "rollback to verified prior release",
        pre_replace_hook: Callable[[Path], None] | None = None,
    ) -> ActiveReleasePointer:
        """Atomically move active_release.json to an existing, SHA-256-verified PUBLISHED release.

        Never mutates any historical snapshot files.
        """
        with self._exclusive_switch_lock(actor=actor, operation=f"rollback:{target_release_id}"):
            manifest, _bundle = self.verify_snapshot_integrity(target_release_id)
            if manifest.release_status != ReleaseStatus.PUBLISHED or manifest.validation_status != "PASSED":
                raise ReleaseStateError(
                    f"Cannot rollback to '{target_release_id}': target must be PUBLISHED & PASSED "
                    f"(status={manifest.release_status.value}, validation={manifest.validation_status})."
                )

            current_ptr = self.get_active_pointer()
            previous_id = current_ptr.active_release_id if current_ptr is not None else None
            manifest_sha = _sha256_file(self._snapshot_dir(target_release_id) / "manifest.json")

            new_pointer = ActiveReleasePointer(
                active_release_id=target_release_id,
                content_version=manifest.content_version,
                schema_version=manifest.schema_version,
                bundle_sha256=manifest.bundle_sha256,
                manifest_sha256=manifest_sha,
                switched_at=_utc_iso(),
                switched_by=actor,
                previous_release_id=previous_id,
                switch_reason=reason,
                switch_type="ROLLBACK",
            )

            try:
                _atomic_write_json(
                    self.active_pointer_path,
                    new_pointer.model_dump(mode="json"),
                    pre_replace_hook=pre_replace_hook,
                )
            except Exception as exc:
                self._append_audit(
                    action="SWITCH_FAILED",
                    release_id=target_release_id,
                    actor=actor,
                    from_release_id=previous_id,
                    to_release_id=target_release_id,
                    status="FAILED",
                    details={"error": str(exc)},
                )
                raise

            self._append_audit(
                action="ROLLBACK",
                release_id=target_release_id,
                actor=actor,
                from_release_id=previous_id,
                to_release_id=target_release_id,
                status="ROLLED_BACK",
                details={"reason": reason, "bundle_sha256": manifest.bundle_sha256},
            )
            return new_pointer
