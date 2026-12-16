"""Standalone Zero-Dependency UE 5.9 Runtime Release Adapter for 《聊斋志异 · 五行铸剑》.

Design principles:
- Pure Python standard library ONLY (ZERO imports from `apps/forge_backend`, `pydantic`,
  `fastapi`, or `sqlalchemy`) so this module runs identically inside UE 5.9's embedded
  Python 3.13 interpreter and external CI test runners.
- Zero hardcoded developer-machine absolute paths; resolves Release directories strictly
  via explicit DI, `AEGISFORGE_RELEASES_ROOT` env var, `Config/DefaultGame.ini`, or
  project-relative discovery.
- Enforces the exact M1 Content Release contract (Pointer -> Manifest SHA-256 -> Per-file
  SHA-256 -> Canonical Bundle SHA-256 -> Schema Version -> Entity Validation -> Fail-Closed).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
import unicodedata
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

SUPPORTED_SCHEMA_VERSION = "liaozhai-game-data-v1"
DEFAULT_VERTICAL_SLICE_CARD_ID = "CARD_EmberSlash"

_SAFE_RELEASE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,63}$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


class ReleaseErrorCode(StrEnum):
    OK = "OK"
    RELEASE_NOT_FOUND = "RELEASE_NOT_FOUND"
    INVALID_POINTER = "INVALID_POINTER"
    MANIFEST_HASH_MISMATCH = "MANIFEST_HASH_MISMATCH"
    FILE_HASH_MISMATCH = "FILE_HASH_MISMATCH"
    UNSUPPORTED_SCHEMA_VERSION = "UNSUPPORTED_SCHEMA_VERSION"
    INVALID_ENTITY_DATA = "INVALID_ENTITY_DATA"
    DUPLICATE_ENTITY_ID = "DUPLICATE_ENTITY_ID"
    EMPTY_RELEASE = "EMPTY_RELEASE"
    IO_ERROR = "IO_ERROR"


@dataclass(frozen=True)
class ReleaseLocation:
    """Resolved release storage root and configuration provenance."""

    releases_root: Path
    pointer_path: Path
    snapshots_dir: Path
    source_kind: str
    vertical_slice_card_id: str = DEFAULT_VERTICAL_SLICE_CARD_ID
    supported_schema_version: str = SUPPORTED_SCHEMA_VERSION


def _parse_ue_ini_section(ini_path: Path, section_header: str) -> dict[str, str]:
    """Parse key=value pairs from an Unreal Engine .ini section without third-party libs."""
    result: dict[str, str] = {}
    if not ini_path.is_file():
        return result
    in_section = False
    target = section_header.strip()
    try:
        lines = ini_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return result
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith(";") or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_section = (line == target)
            continue
        if in_section and "=" in line:
            k, v = line.split("=", 1)
            result[k.strip()] = v.strip()
    return result


class ReleaseLocator:
    """Locates the AegisForge M1 Releases root without hardcoded machine paths.

    Resolution priority:
    1. Explicit `releases_root` argument (dependency injection / isolated tests).
    2. Environment variable `AEGISFORGE_RELEASES_ROOT`.
    3. UE project config `Config/DefaultGame.ini` (`[/Script/AegisForge.ReleaseSettings]`).
    4. Project-relative fallback (`<ProjectDir>/ContentReleases` or `<ProjectDir>/../data/releases`).
    """

    INI_SECTION = "[/Script/AegisForge.ReleaseSettings]"
    ENV_VAR = "AEGISFORGE_RELEASES_ROOT"

    def __init__(self, *, project_dir: Path | None = None) -> None:
        # Default project_dir = ue5_rift_echoes/ (5 parents up from aegis_tools/runtime_release_adapter.py)
        self.project_dir = (project_dir or Path(__file__).resolve().parents[5]).resolve()

    def _read_ini_settings(self) -> dict[str, str]:
        return _parse_ue_ini_section(self.project_dir / "Config" / "DefaultGame.ini", self.INI_SECTION)

    def locate(self, *, releases_root: Path | str | None = None) -> ReleaseLocation:
        ini = self._read_ini_settings()
        slice_card = ini.get("VerticalSliceCardId") or DEFAULT_VERTICAL_SLICE_CARD_ID
        schema_ver = ini.get("SupportedSchemaVersion") or SUPPORTED_SCHEMA_VERSION

        if releases_root is not None:
            root = Path(releases_root).expanduser().resolve()
            source_kind = "explicit_arg"
        else:
            env_val = os.environ.get(self.ENV_VAR, "").strip()
            if env_val:
                root = Path(env_val).expanduser().resolve()
                source_kind = f"env:{self.ENV_VAR}"
            elif ini.get("ReleasesRoot"):
                raw_cfg = Path(ini["ReleasesRoot"])
                root = (raw_cfg if raw_cfg.is_absolute() else (self.project_dir / raw_cfg)).resolve()
                source_kind = "ue_ini:DefaultGame.ini"
            else:
                packaged_dir = (self.project_dir / "ContentReleases").resolve()
                monorepo_dir = (self.project_dir.parent / "data" / "releases").resolve()
                if packaged_dir.is_dir():
                    root = packaged_dir
                    source_kind = "relative:ContentReleases"
                else:
                    root = monorepo_dir
                    source_kind = "relative:../data/releases"

        return ReleaseLocation(
            releases_root=root,
            pointer_path=root / "active_release.json",
            snapshots_dir=root / "snapshots",
            source_kind=source_kind,
            vertical_slice_card_id=slice_card,
            supported_schema_version=schema_ver,
        )


@dataclass(frozen=True)
class LoadTimingMetrics:
    """Granular millisecond latency breakdown for real UE 5.9 load performance baselines."""

    pointer_ms: float = 0.0
    manifest_ms: float = 0.0
    hash_ms: float = 0.0
    parse_ms: float = 0.0
    build_ms: float = 0.0
    total_ms: float = 0.0

    def to_dict(self) -> dict[str, float]:
        return {
            "pointer_ms": round(self.pointer_ms, 4),
            "manifest_ms": round(self.manifest_ms, 4),
            "hash_ms": round(self.hash_ms, 4),
            "parse_ms": round(self.parse_ms, 4),
            "build_ms": round(self.build_ms, 4),
            "total_ms": round(self.total_ms, 4),
        }


class ReleaseVerificationError(RuntimeError):
    """Structured fail-closed error identifying exact error code, file, and entity."""

    def __init__(
        self,
        error_code: ReleaseErrorCode,
        message: str,
        *,
        failed_file: str | None = None,
        entity_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.failed_file = failed_file
        self.entity_id = entity_id


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonicalize_m1_value(value: Any) -> Any:
    """Pure-stdlib exact mirror of M1 canonical JSON normalization."""
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValueError("Non-finite float is forbidden in canonical bundle.")
        if value == 0.0:
            return 0
        return int(value) if value.is_integer() else value
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, dict):
        return {
            unicodedata.normalize("NFC", str(k)): _canonicalize_m1_value(v)
            for k, v in sorted(value.items(), key=lambda kv: unicodedata.normalize("NFC", str(kv[0])))
        }
    if isinstance(value, (list, tuple)):
        return [_canonicalize_m1_value(item) for item in value]
    raise TypeError(f"Unsupported canonical JSON type: {type(value).__name__}")


def compute_canonical_bundle_sha256(
    *,
    cards: list[dict[str, Any]],
    bestiary: dict[str, Any],
    events: dict[str, Any],
    schema_version: str,
) -> str:
    """Compute exact M1 canonical bundle SHA-256 without importing apps/forge_backend."""
    envelope = {
        "scope": "game_data_bundle",
        "name": "liaozhai_wuxing",
        "schema_version": schema_version,
        "payload": {
            "cards": cards,
            "bestiary": bestiary,
            "events": events,
        },
    }
    raw = json.dumps(
        _canonicalize_m1_value(envelope),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return _sha256_bytes(raw.encode("utf-8"))


@dataclass(frozen=True)
class VerifiedReleasePayload:
    """Cryptographically verified release files prior to entity DTO construction."""

    release_id: str
    content_version: str
    schema_version: str
    manifest_sha256: str
    bundle_sha256: str
    pointer: dict[str, Any]
    manifest: dict[str, Any]
    raw_cards: list[dict[str, Any]]
    raw_bestiary: dict[str, Any]
    raw_events: dict[str, Any]
    timing: LoadTimingMetrics = field(default_factory=LoadTimingMetrics)


class ManifestIntegrityVerifier:
    """Verifies M1 Active Release Pointer, Manifest SHA-256, per-file SHA-256, Schema & Bundle SHA-256."""

    REQUIRED_ENTITY_KEYS: tuple[str, ...] = ("cards", "bestiary", "events")

    def verify_and_read(self, location: ReleaseLocation) -> VerifiedReleasePayload:
        t_start = time.perf_counter()

        # 1. Read & validate Active Release Pointer
        t_ptr0 = time.perf_counter()
        if not location.pointer_path.is_file():
            raise ReleaseVerificationError(
                ReleaseErrorCode.RELEASE_NOT_FOUND,
                f"Active release pointer missing: {location.pointer_path}",
                failed_file="active_release.json",
            )
        try:
            ptr_bytes = location.pointer_path.read_bytes()
        except OSError as exc:
            raise ReleaseVerificationError(
                ReleaseErrorCode.IO_ERROR,
                f"Failed to read active_release.json: {exc}",
                failed_file="active_release.json",
            ) from exc
        try:
            pointer = json.loads(ptr_bytes.decode("utf-8"))
        except Exception as exc:
            raise ReleaseVerificationError(
                ReleaseErrorCode.INVALID_POINTER,
                f"Corrupted JSON in active_release.json: {exc}",
                failed_file="active_release.json",
            ) from exc

        if not isinstance(pointer, dict):
            raise ReleaseVerificationError(
                ReleaseErrorCode.INVALID_POINTER,
                "active_release.json must be a JSON object.",
                failed_file="active_release.json",
            )

        required_ptr_fields = (
            "active_release_id",
            "content_version",
            "schema_version",
            "bundle_sha256",
            "manifest_sha256",
        )
        for req_f in required_ptr_fields:
            val = pointer.get(req_f)
            if not isinstance(val, str) or not val.strip():
                raise ReleaseVerificationError(
                    ReleaseErrorCode.INVALID_POINTER,
                    f"active_release.json missing required string field '{req_f}'.",
                    failed_file="active_release.json",
                )

        release_id: str = pointer["active_release_id"]
        if not _SAFE_RELEASE_ID_RE.match(release_id) or ".." in release_id:
            raise ReleaseVerificationError(
                ReleaseErrorCode.INVALID_POINTER,
                f"Unsafe or invalid active_release_id '{release_id}'.",
                failed_file="active_release.json",
            )
        if not _SHA256_HEX_RE.match(pointer["manifest_sha256"]) or not _SHA256_HEX_RE.match(pointer["bundle_sha256"]):
            raise ReleaseVerificationError(
                ReleaseErrorCode.INVALID_POINTER,
                "Pointer SHA-256 fields must be 64-char lowercase hex digests.",
                failed_file="active_release.json",
            )
        pointer_ms = (time.perf_counter() - t_ptr0) * 1000.0

        # 2. Locate snapshot dir & read Manifest + verify exact raw-byte SHA-256
        t_man0 = time.perf_counter()
        snapshots_root = location.snapshots_dir.resolve()
        snap_dir = (snapshots_root / release_id).resolve()
        if not snap_dir.is_relative_to(snapshots_root) or not snap_dir.is_dir():
            raise ReleaseVerificationError(
                ReleaseErrorCode.RELEASE_NOT_FOUND,
                f"Release snapshot directory missing: snapshots/{release_id}",
                failed_file=f"snapshots/{release_id}",
            )

        manifest_path = snap_dir / "manifest.json"
        if not manifest_path.is_file():
            raise ReleaseVerificationError(
                ReleaseErrorCode.RELEASE_NOT_FOUND,
                f"Release '{release_id}' missing manifest.json.",
                failed_file="manifest.json",
            )
        try:
            manifest_bytes = manifest_path.read_bytes()
        except OSError as exc:
            raise ReleaseVerificationError(
                ReleaseErrorCode.IO_ERROR,
                f"Failed to read manifest.json: {exc}",
                failed_file="manifest.json",
            ) from exc

        actual_manifest_sha = _sha256_bytes(manifest_bytes)
        if actual_manifest_sha != pointer["manifest_sha256"]:
            raise ReleaseVerificationError(
                ReleaseErrorCode.MANIFEST_HASH_MISMATCH,
                f"manifest.json SHA-256 mismatch for '{release_id}': "
                f"expected={pointer['manifest_sha256']}, actual={actual_manifest_sha}.",
                failed_file="manifest.json",
            )

        try:
            manifest = json.loads(manifest_bytes.decode("utf-8"))
        except Exception as exc:
            raise ReleaseVerificationError(
                ReleaseErrorCode.INVALID_POINTER,
                f"Corrupted JSON in manifest.json: {exc}",
                failed_file="manifest.json",
            ) from exc

        if not isinstance(manifest, dict) or manifest.get("release_id") != release_id:
            raise ReleaseVerificationError(
                ReleaseErrorCode.INVALID_POINTER,
                f"manifest.json release_id mismatch (expected '{release_id}').",
                failed_file="manifest.json",
            )

        if manifest.get("release_status") != "PUBLISHED" or manifest.get("validation_status") != "PASSED":
            raise ReleaseVerificationError(
                ReleaseErrorCode.INVALID_POINTER,
                f"Release '{release_id}' is not PUBLISHED & PASSED "
                f"(release_status={manifest.get('release_status')}, validation_status={manifest.get('validation_status')}).",
                failed_file="manifest.json",
            )

        schema_ver = str(manifest.get("schema_version") or "")
        if schema_ver != location.supported_schema_version or pointer["schema_version"] != location.supported_schema_version:
            raise ReleaseVerificationError(
                ReleaseErrorCode.UNSUPPORTED_SCHEMA_VERSION,
                f"Unsupported schema_version: pointer={pointer['schema_version']}, manifest={schema_ver}, "
                f"supported={location.supported_schema_version}.",
                failed_file="manifest.json",
            )
        manifest_ms = (time.perf_counter() - t_man0) * 1000.0

        # 3. Verify existence and raw-byte SHA-256 of every required entity file
        t_hash0 = time.perf_counter()
        entity_files = manifest.get("entity_files")
        file_hashes = manifest.get("file_sha256")
        if not isinstance(entity_files, dict) or not isinstance(file_hashes, dict):
            raise ReleaseVerificationError(
                ReleaseErrorCode.INVALID_POINTER,
                "manifest.json missing valid entity_files or file_sha256 maps.",
                failed_file="manifest.json",
            )

        raw_file_bytes: dict[str, bytes] = {}
        for req_key in self.REQUIRED_ENTITY_KEYS:
            rel_fname = entity_files.get(req_key)
            if not isinstance(rel_fname, str) or not rel_fname.strip() or "/" in rel_fname or "\\" in rel_fname or ".." in rel_fname:
                raise ReleaseVerificationError(
                    ReleaseErrorCode.INVALID_POINTER,
                    f"manifest.json has invalid entity filename for key '{req_key}': {rel_fname!r}",
                    failed_file="manifest.json",
                )
            fpath = (snap_dir / rel_fname).resolve()
            if not fpath.is_relative_to(snap_dir) or not fpath.is_file():
                raise ReleaseVerificationError(
                    ReleaseErrorCode.RELEASE_NOT_FOUND,
                    f"Required entity file missing in release '{release_id}': {rel_fname}",
                    failed_file=rel_fname,
                )
            try:
                fbytes = fpath.read_bytes()
            except OSError as exc:
                raise ReleaseVerificationError(
                    ReleaseErrorCode.IO_ERROR,
                    f"Failed reading entity file '{rel_fname}': {exc}",
                    failed_file=rel_fname,
                ) from exc
            expected_fsha = file_hashes.get(rel_fname)
            actual_fsha = _sha256_bytes(fbytes)
            if not isinstance(expected_fsha, str) or actual_fsha != expected_fsha:
                raise ReleaseVerificationError(
                    ReleaseErrorCode.FILE_HASH_MISMATCH,
                    f"SHA-256 mismatch for '{rel_fname}' in release '{release_id}': "
                    f"expected={expected_fsha}, actual={actual_fsha}.",
                    failed_file=rel_fname,
                )
            raw_file_bytes[req_key] = fbytes
        hash_ms = (time.perf_counter() - t_hash0) * 1000.0

        # 4. Parse JSON entity files & verify exact canonical bundle SHA-256
        t_parse0 = time.perf_counter()
        try:
            raw_cards = json.loads(raw_file_bytes["cards"].decode("utf-8"))
        except Exception as exc:
            raise ReleaseVerificationError(
                ReleaseErrorCode.INVALID_ENTITY_DATA,
                f"Corrupted JSON in {entity_files['cards']}: {exc}",
                failed_file=str(entity_files["cards"]),
            ) from exc
        try:
            raw_bestiary = json.loads(raw_file_bytes["bestiary"].decode("utf-8"))
        except Exception as exc:
            raise ReleaseVerificationError(
                ReleaseErrorCode.INVALID_ENTITY_DATA,
                f"Corrupted JSON in {entity_files['bestiary']}: {exc}",
                failed_file=str(entity_files["bestiary"]),
            ) from exc
        try:
            raw_events = json.loads(raw_file_bytes["events"].decode("utf-8"))
        except Exception as exc:
            raise ReleaseVerificationError(
                ReleaseErrorCode.INVALID_ENTITY_DATA,
                f"Corrupted JSON in {entity_files['events']}: {exc}",
                failed_file=str(entity_files["events"]),
            ) from exc

        if not isinstance(raw_cards, list) or not isinstance(raw_bestiary, dict) or not isinstance(raw_events, dict):
            raise ReleaseVerificationError(
                ReleaseErrorCode.INVALID_ENTITY_DATA,
                "Entity JSON root types invalid (expected list for cards, dict for bestiary/events).",
                failed_file=str(entity_files["cards"]),
            )

        computed_bundle_sha = compute_canonical_bundle_sha256(
            cards=raw_cards,
            bestiary=raw_bestiary,
            events=raw_events,
            schema_version=schema_ver,
        )
        manifest_bundle_sha = str(manifest.get("bundle_sha256") or "")
        if computed_bundle_sha != manifest_bundle_sha or computed_bundle_sha != pointer["bundle_sha256"]:
            raise ReleaseVerificationError(
                ReleaseErrorCode.FILE_HASH_MISMATCH,
                f"Canonical bundle SHA-256 mismatch for '{release_id}': "
                f"computed={computed_bundle_sha}, manifest={manifest_bundle_sha}, pointer={pointer['bundle_sha256']}.",
                failed_file="manifest.json",
            )
        parse_ms = (time.perf_counter() - t_parse0) * 1000.0
        total_ms = (time.perf_counter() - t_start) * 1000.0

        return VerifiedReleasePayload(
            release_id=release_id,
            content_version=str(manifest.get("content_version") or pointer["content_version"]),
            schema_version=schema_ver,
            manifest_sha256=actual_manifest_sha,
            bundle_sha256=computed_bundle_sha,
            pointer=pointer,
            manifest=manifest,
            raw_cards=raw_cards,
            raw_bestiary=raw_bestiary,
            raw_events=raw_events,
            timing=LoadTimingMetrics(
                pointer_ms=pointer_ms,
                manifest_ms=manifest_ms,
                hash_ms=hash_ms,
                parse_ms=parse_ms,
                build_ms=0.0,
                total_ms=total_ms,
            ),
        )
