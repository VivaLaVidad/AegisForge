"""Single Authoritative Loader for 《聊斋志异 · 五行铸剑》 canonical game entities.

Resolution order:
1. If `data/releases/active_release.json` exists, verify target snapshot existence and full
   per-file SHA-256 against `manifest.json`, then load strictly validated entities from that
   immutable release snapshot. (Corrupted/missing active snapshots raise loudly — NEVER
   silently fall back to stale or hardcoded definitions!)
2. Otherwise load strictly validated entities from `data/canonical/`.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from apps.forge_backend.game_data.schemas.entities import (
    GAME_DATA_SCHEMA_VERSION,
    BestiaryCatalogSpec,
    CanonicalGameDataBundle,
    CardEntitySpec,
    EventsCatalogSpec,
)

_DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[4]


class CanonicalDataSourceError(RuntimeError):
    """Raised when canonical data or the active release snapshot is missing or corrupted."""


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class CanonicalGameDataLoader:
    """Loads strictly schema-validated game entities from active release or canonical source."""

    def __init__(
        self,
        *,
        repo_root: Path | None = None,
        canonical_dir: Path | None = None,
        releases_root: Path | None = None,
    ) -> None:
        self.repo_root = (repo_root or _DEFAULT_REPO_ROOT).resolve()
        self.canonical_dir = (canonical_dir or (self.repo_root / "data" / "canonical")).resolve()
        self.releases_root = (releases_root or (self.repo_root / "data" / "releases")).resolve()

    def _resolve_active_data_dir(self) -> tuple[Path, str, str]:
        """Return (directory, content_version, source_tag) after strict integrity checks."""
        ptr_path = self.releases_root / "active_release.json"
        if ptr_path.is_file():
            try:
                ptr = json.loads(ptr_path.read_text(encoding="utf-8"))
            except Exception as exc:
                raise CanonicalDataSourceError(f"Corrupted active_release.json pointer: {exc}") from exc
            release_id = ptr.get("active_release_id")
            if not release_id or not isinstance(release_id, str):
                raise CanonicalDataSourceError("active_release.json missing valid 'active_release_id'.")
            snap_dir = (self.releases_root / "snapshots" / release_id).resolve()
            if not snap_dir.is_relative_to(self.releases_root.resolve()) or not snap_dir.is_dir():
                raise CanonicalDataSourceError(f"Active release snapshot directory missing: {release_id}")
            manifest_path = snap_dir / "manifest.json"
            if not manifest_path.is_file():
                raise CanonicalDataSourceError(f"Active release '{release_id}' missing manifest.json.")
            expected_manifest_sha = ptr.get("manifest_sha256")
            if expected_manifest_sha:
                actual_manifest_sha = _sha256_file(manifest_path)
                if actual_manifest_sha != expected_manifest_sha:
                    raise CanonicalDataSourceError(
                        f"manifest.json SHA-256 mismatch for active release '{release_id}': "
                        f"expected={expected_manifest_sha}, actual={actual_manifest_sha}."
                    )
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("release_status") != "PUBLISHED" or manifest.get("validation_status") != "PASSED":
                raise CanonicalDataSourceError(
                    f"Active release '{release_id}' is not PUBLISHED/PASSED "
                    f"(status={manifest.get('release_status')}, validation={manifest.get('validation_status')})."
                )
            file_hashes: dict[str, str] = dict(manifest.get("file_sha256") or {})
            entity_files: dict[str, str] = dict(manifest.get("entity_files") or {})
            for key, rel_fname in entity_files.items():
                fpath = (snap_dir / rel_fname).resolve()
                if not fpath.is_relative_to(snap_dir) or not fpath.is_file():
                    raise CanonicalDataSourceError(
                        f"Active release '{release_id}' missing entity file '{rel_fname}'."
                    )
                expected_hash = file_hashes.get(rel_fname) or file_hashes.get(key)
                actual_hash = _sha256_file(fpath)
                if not expected_hash or actual_hash != expected_hash:
                    raise CanonicalDataSourceError(
                        f"SHA-256 mismatch for '{rel_fname}' in release '{release_id}': "
                        f"expected={expected_hash}, actual={actual_hash}."
                    )
            return snap_dir, str(manifest.get("content_version", release_id)), f"release:{release_id}"

        if not self.canonical_dir.is_dir():
            raise CanonicalDataSourceError(f"Canonical data directory not found: {self.canonical_dir}")
        return self.canonical_dir, "0.0.0-canonical", "canonical"

    def resolve_source_metadata(self) -> dict[str, str]:
        data_dir, content_version, source_tag = self._resolve_active_data_dir()
        return {
            "data_dir": str(data_dir),
            "content_version": content_version,
            "source_tag": source_tag,
        }

    def load_bundle(self) -> CanonicalGameDataBundle:
        data_dir, content_version, _source_tag = self._resolve_active_data_dir()
        cards_path = data_dir / "card_catalog.json"
        bestiary_path = data_dir / "liaozhai_bestiary.json"
        events_path = data_dir / "liaozhai_events.json"

        for p in (cards_path, bestiary_path, events_path):
            if not p.is_file():
                raise CanonicalDataSourceError(f"Missing required canonical entity file: {p}")

        raw_cards = json.loads(cards_path.read_text(encoding="utf-8"))
        raw_bestiary = json.loads(bestiary_path.read_text(encoding="utf-8"))
        raw_events = json.loads(events_path.read_text(encoding="utf-8"))

        cards = [CardEntitySpec.model_validate(c) for c in raw_cards]
        bestiary = BestiaryCatalogSpec.model_validate(raw_bestiary)
        events = EventsCatalogSpec.model_validate(raw_events)

        return CanonicalGameDataBundle(
            schema_version=GAME_DATA_SCHEMA_VERSION,
            content_version=content_version,
            cards=cards,
            bestiary=bestiary,
            events=events,
        )

    def load_card_dicts(self) -> list[dict[str, Any]]:
        return [c.to_runtime_dict() for c in self.load_bundle().cards]

    def load_bestiary_waves(self) -> list[dict[str, Any]]:
        return [w.to_runtime_dict() for w in self.load_bundle().bestiary.waves]

    def load_events(self) -> list[dict[str, Any]]:
        return [e.to_runtime_dict() for e in self.load_bundle().events.events]


def get_default_loader() -> CanonicalGameDataLoader:
    return CanonicalGameDataLoader()


def load_canonical_bundle() -> CanonicalGameDataBundle:
    return get_default_loader().load_bundle()


def load_canonical_card_dicts() -> list[dict[str, Any]]:
    return get_default_loader().load_card_dicts()


def load_canonical_bestiary_waves() -> list[dict[str, Any]]:
    return get_default_loader().load_bestiary_waves()


def load_canonical_events() -> list[dict[str, Any]]:
    return get_default_loader().load_events()
