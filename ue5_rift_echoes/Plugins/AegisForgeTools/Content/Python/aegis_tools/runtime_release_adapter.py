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
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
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

    def locate(self, *, releases_root: Path | str | None = None, channel: str | None = None) -> ReleaseLocation:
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

        ch_name = (channel or "").strip()
        if ch_name:
            if not _SAFE_RELEASE_ID_RE.match(ch_name):
                raise ValueError(f"Invalid release channel name: {ch_name!r}")
            ptr_path = root / "channels" / f"{ch_name}_active_release.json"
            source_kind = f"{source_kind}:channel={ch_name}"
        else:
            ptr_path = root / "active_release.json"

        return ReleaseLocation(
            releases_root=root,
            pointer_path=ptr_path,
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


_CARD_ID_RE = re.compile(r"^CARD_[A-Z][A-Za-z0-9_]{2,48}$")

SUPPORTED_ELEMENTS: frozenset[str] = frozenset(
    {"METAL", "WOOD", "WATER", "FIRE", "EARTH", "PACT_GOLD"}
)
SUPPORTED_TARGETS: frozenset[str] = frozenset({"SINGLE_ENEMY", "ALL_ENEMIES", "SELF"})
SUPPORTED_STATUS_CMDS: frozenset[str] = frozenset(
    {
        "NONE",
        "MARK_FIRE",
        "MARK_WATER",
        "MARK_WATER_ALL",
        "MARK_METAL",
        "MARK_WOOD",
        "MARK_EARTH",
        "CHAIN_6",
        "SHATTER_SHIELD",
        "DOUBLE_BURN",
        "TEMPER",
        "THORNS_12",
        "SHIFT_WEAK",
        "FLOW_DRAW",
        "KILL_MAXHP",
        "SELF_BURN_3",
        "SHIELD_SLAM",
    }
)
_KNOWN_CARD_FIELDS: frozenset[str] = frozenset(
    {
        "card_id",
        "name_zh",
        "tag_zh",
        "element",
        "cost",
        "target",
        "damage",
        "shield",
        "draw",
        "energy_gain",
        "apply_status",
        "temper_mult",
        "desc_zh",
        "starter_count",
        "hits",
        "apply_burn",
        "retain",
        "break_power",
        "self_cost_hp",
    }
)
_FORBIDDEN_ENTITY_KEYS: frozenset[str] = frozenset(
    {
        "git_branch_override",
        "execution_payload_override",
        "simulate_failure",
        "simulate_error",
        "simulate_sleep_sec",
        "simulate_l4_failure",
        "__proto__",
        "constructor",
        "prototype",
        "eval",
        "exec",
        "shell_cmd",
        "python_code",
        "override",
        "hp_cost",
    }
)


def _is_forbidden_key(key: str) -> bool:
    kl = key.lower()
    return (
        kl in _FORBIDDEN_ENTITY_KEYS
        or kl.endswith("_override")
        or kl.startswith("simulate_")
        or kl.startswith("__")
    )


def _require_int_range(
    raw: dict[str, Any],
    field_name: str,
    lo: int,
    hi: int,
    *,
    default: int | None = None,
    entity_id: str,
) -> int | None:
    if field_name not in raw or raw[field_name] is None:
        return default
    val = raw[field_name]
    if isinstance(val, bool) or not isinstance(val, int) or not (lo <= val <= hi):
        raise ReleaseVerificationError(
            ReleaseErrorCode.INVALID_ENTITY_DATA,
            f"Card '{entity_id}' has invalid integer field '{field_name}'={val!r} (expected [{lo}, {hi}]).",
            failed_file="card_catalog.json",
            entity_id=entity_id,
        )
    return val


@dataclass(frozen=True)
class RuntimeCardEntity:
    """Immutable UE 5.9 runtime DTO for a Canonical Card with full M1 release provenance."""

    card_id: str
    name_zh: str
    tag_zh: str
    element: str
    cost: int
    target: str
    damage: int
    shield: int
    draw: int
    energy_gain: int
    apply_status: str
    temper_mult: float
    desc_zh: str
    starter_count: int
    hits: int | None = None
    apply_burn: int | None = None
    retain: bool | None = None
    break_power: int | None = None
    self_cost_hp: int | None = None
    extensions: dict[str, Any] = field(default_factory=dict)
    # Release provenance (attached by RuntimeCardFactory, not mutated by gameplay)
    release_id: str = ""
    content_version: str = ""
    manifest_sha256: str = ""
    schema_version: str = SUPPORTED_SCHEMA_VERSION

    def to_runtime_dict(self) -> dict[str, Any]:
        """Export exact runtime dict compatible with rift_table_game.py and liaozhai_combat_kernel."""
        out: dict[str, Any] = {
            "card_id": self.card_id,
            "name_zh": self.name_zh,
            "tag_zh": self.tag_zh,
            "element": self.element,
            "cost": self.cost,
            "target": self.target,
            "damage": self.damage,
            "shield": self.shield,
            "draw": self.draw,
            "energy_gain": self.energy_gain,
            "apply_status": self.apply_status,
            "temper_mult": self.temper_mult,
            "desc_zh": self.desc_zh,
            "starter_count": self.starter_count,
        }
        if self.hits is not None:
            out["hits"] = self.hits
        if self.apply_burn is not None:
            out["apply_burn"] = self.apply_burn
        if self.retain is not None:
            out["retain"] = self.retain
        if self.break_power is not None:
            out["break_power"] = self.break_power
        if self.self_cost_hp is not None:
            out["self_cost_hp"] = self.self_cost_hp
        for k, v in self.extensions.items():
            if k not in out:
                out[k] = v
        return out


class RuntimeCardFactory:
    """Strictly maps verified Canonical Card dicts into immutable UE 5.9 RuntimeCardEntity objects."""

    def build_cards(self, verified: VerifiedReleasePayload) -> dict[str, RuntimeCardEntity]:
        if not verified.raw_cards:
            raise ReleaseVerificationError(
                ReleaseErrorCode.EMPTY_RELEASE,
                f"Release '{verified.release_id}' contains zero cards.",
                failed_file="card_catalog.json",
            )

        cards: dict[str, RuntimeCardEntity] = {}
        for idx, raw in enumerate(verified.raw_cards):
            if not isinstance(raw, dict):
                raise ReleaseVerificationError(
                    ReleaseErrorCode.INVALID_ENTITY_DATA,
                    f"Card entry at index {idx} is not a JSON object.",
                    failed_file="card_catalog.json",
                )

            card_id = raw.get("card_id")
            if not isinstance(card_id, str) or not _CARD_ID_RE.match(card_id):
                raise ReleaseVerificationError(
                    ReleaseErrorCode.INVALID_ENTITY_DATA,
                    f"Card entry at index {idx} has invalid card_id={card_id!r}.",
                    failed_file="card_catalog.json",
                    entity_id=str(card_id),
                )
            if card_id in cards:
                raise ReleaseVerificationError(
                    ReleaseErrorCode.DUPLICATE_ENTITY_ID,
                    f"Duplicate card_id '{card_id}' in release '{verified.release_id}'.",
                    failed_file="card_catalog.json",
                    entity_id=card_id,
                )

            extensions: dict[str, Any] = {}
            for k, v in raw.items():
                ks = str(k)
                if _is_forbidden_key(ks):
                    raise ReleaseVerificationError(
                        ReleaseErrorCode.INVALID_ENTITY_DATA,
                        f"Card '{card_id}' contains forbidden or unsafe key '{ks}'.",
                        failed_file="card_catalog.json",
                        entity_id=card_id,
                    )
                if ks not in _KNOWN_CARD_FIELDS:
                    extensions[ks] = v

            for req_str in ("name_zh", "tag_zh", "desc_zh"):
                sv = raw.get(req_str)
                if not isinstance(sv, str) or not sv.strip():
                    raise ReleaseVerificationError(
                        ReleaseErrorCode.INVALID_ENTITY_DATA,
                        f"Card '{card_id}' missing required string field '{req_str}'.",
                        failed_file="card_catalog.json",
                        entity_id=card_id,
                    )

            element = raw.get("element")
            if not isinstance(element, str) or element not in SUPPORTED_ELEMENTS:
                raise ReleaseVerificationError(
                    ReleaseErrorCode.INVALID_ENTITY_DATA,
                    f"Card '{card_id}' has unsupported element={element!r}.",
                    failed_file="card_catalog.json",
                    entity_id=card_id,
                )

            target = raw.get("target")
            if not isinstance(target, str) or target not in SUPPORTED_TARGETS:
                raise ReleaseVerificationError(
                    ReleaseErrorCode.INVALID_ENTITY_DATA,
                    f"Card '{card_id}' has unsupported target={target!r}.",
                    failed_file="card_catalog.json",
                    entity_id=card_id,
                )

            apply_status = raw.get("apply_status", "NONE")
            if not isinstance(apply_status, str) or apply_status not in SUPPORTED_STATUS_CMDS:
                raise ReleaseVerificationError(
                    ReleaseErrorCode.INVALID_ENTITY_DATA,
                    f"Card '{card_id}' uses unsupported gameplay effect '{apply_status}'; "
                    "unknown effects are strictly rejected from playable runtime content.",
                    failed_file="card_catalog.json",
                    entity_id=card_id,
                )

            cost = _require_int_range(raw, "cost", 0, 5, entity_id=card_id)
            if cost is None:
                raise ReleaseVerificationError(
                    ReleaseErrorCode.INVALID_ENTITY_DATA,
                    f"Card '{card_id}' missing required integer 'cost'.",
                    failed_file="card_catalog.json",
                    entity_id=card_id,
                )
            damage = _require_int_range(raw, "damage", 0, 100, default=0, entity_id=card_id)
            shield = _require_int_range(raw, "shield", 0, 100, default=0, entity_id=card_id)
            draw = _require_int_range(raw, "draw", 0, 5, default=0, entity_id=card_id)
            energy_gain = _require_int_range(raw, "energy_gain", 0, 3, default=0, entity_id=card_id)
            starter_count = _require_int_range(raw, "starter_count", 0, 4, default=0, entity_id=card_id)
            hits = _require_int_range(raw, "hits", 1, 6, default=None, entity_id=card_id)
            apply_burn = _require_int_range(raw, "apply_burn", 0, 30, default=None, entity_id=card_id)
            break_power = _require_int_range(raw, "break_power", 1, 5, default=None, entity_id=card_id)
            self_cost_hp = _require_int_range(raw, "self_cost_hp", 0, 30, default=None, entity_id=card_id)

            raw_tm = raw.get("temper_mult", 1.0)
            if isinstance(raw_tm, bool) or not isinstance(raw_tm, (int, float)) or math.isnan(float(raw_tm)) or not (1.0 <= float(raw_tm) <= 3.0):
                raise ReleaseVerificationError(
                    ReleaseErrorCode.INVALID_ENTITY_DATA,
                    f"Card '{card_id}' has invalid temper_mult={raw_tm!r}.",
                    failed_file="card_catalog.json",
                    entity_id=card_id,
                )

            raw_retain = raw.get("retain")
            if raw_retain is not None and not isinstance(raw_retain, bool):
                raise ReleaseVerificationError(
                    ReleaseErrorCode.INVALID_ENTITY_DATA,
                    f"Card '{card_id}' has non-boolean retain={raw_retain!r}.",
                    failed_file="card_catalog.json",
                    entity_id=card_id,
                )

            cards[card_id] = RuntimeCardEntity(
                card_id=card_id,
                name_zh=raw["name_zh"],
                tag_zh=raw["tag_zh"],
                element=element,
                cost=cost,
                target=target,
                damage=damage if damage is not None else 0,
                shield=shield if shield is not None else 0,
                draw=draw if draw is not None else 0,
                energy_gain=energy_gain if energy_gain is not None else 0,
                apply_status=apply_status,
                temper_mult=float(raw_tm),
                desc_zh=raw["desc_zh"],
                starter_count=starter_count if starter_count is not None else 0,
                hits=hits,
                apply_burn=apply_burn,
                retain=raw_retain,
                break_power=break_power,
                self_cost_hp=self_cost_hp,
                extensions=extensions,
                release_id=verified.release_id,
                content_version=verified.content_version,
                manifest_sha256=verified.manifest_sha256,
                schema_version=verified.schema_version,
            )

        return cards


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class RuntimeReleaseSnapshot:
    """Complete immutable runtime snapshot swapped atomically into RuntimeContentRegistry."""

    release_id: str
    content_version: str
    schema_version: str
    manifest_sha256: str
    bundle_sha256: str
    cards: dict[str, RuntimeCardEntity]
    waves: tuple[dict[str, Any], ...]
    events: tuple[dict[str, Any], ...]
    vertical_slice_card_id: str
    loaded_at_utc: str
    location_source: str


@dataclass(frozen=True)
class ReleaseLoadResult:
    """Structured result & observability payload for every load/switch attempt."""

    ok: bool
    error_code: ReleaseErrorCode
    error_message: str = ""
    failed_file: str | None = None
    failed_entity_id: str | None = None
    active_release_id: str | None = None
    content_version: str | None = None
    schema_version: str | None = None
    manifest_sha256: str | None = None
    bundle_sha256: str | None = None
    card_count: int = 0
    wave_count: int = 0
    event_count: int = 0
    used_last_known_good: bool = False
    location_source: str = ""
    loaded_at_utc: str = field(default_factory=_utc_now_iso)
    timing: LoadTimingMetrics = field(default_factory=LoadTimingMetrics)

    def to_log_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "error_code": self.error_code.value,
            "error_message": self.error_message,
            "failed_file": self.failed_file,
            "failed_entity_id": self.failed_entity_id,
            "active_release_id": self.active_release_id,
            "content_version": self.content_version,
            "schema_version": self.schema_version,
            "manifest_sha256": self.manifest_sha256,
            "bundle_sha256": self.bundle_sha256,
            "card_count": self.card_count,
            "wave_count": self.wave_count,
            "event_count": self.event_count,
            "used_last_known_good": self.used_last_known_good,
            "location_source": self.location_source,
            "loaded_at_utc": self.loaded_at_utc,
            "timing": self.timing.to_dict(),
        }


class RuntimeContentRegistry:
    """Thread-safe, fail-closed UE 5.9 runtime registry with atomic swap & Last-Known-Good protection."""

    def __init__(
        self,
        *,
        project_dir: Path | None = None,
        locator: ReleaseLocator | None = None,
        verifier: ManifestIntegrityVerifier | None = None,
        card_factory: RuntimeCardFactory | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._locator = locator or ReleaseLocator(project_dir=project_dir)
        self._verifier = verifier or ManifestIntegrityVerifier()
        self._card_factory = card_factory or RuntimeCardFactory()
        self._active_snapshot: RuntimeReleaseSnapshot | None = None
        self._last_load_result: ReleaseLoadResult | None = None

    @property
    def active_snapshot(self) -> RuntimeReleaseSnapshot | None:
        with self._lock:
            return self._active_snapshot

    @property
    def last_load_result(self) -> ReleaseLoadResult | None:
        with self._lock:
            return self._last_load_result

    def load_active_release(
        self,
        *,
        releases_root: Path | str | None = None,
        channel: str | None = None,
    ) -> ReleaseLoadResult:
        """Load, verify, build, and atomically activate the current Active Release (or named channel).

        On failure:
        - NEVER installs a half-loaded snapshot.
        - If a valid Last-Known-Good snapshot is already active, preserves it untouched and sets
          `used_last_known_good=True` while reporting the exact failure `error_code` & `failed_file`.
        - If no valid snapshot is active yet, leaves registry empty (fail-closed, zero silent fallback).
        """
        t0 = time.perf_counter()
        location = self._locator.locate(releases_root=releases_root, channel=channel)
        try:
            verified = self._verifier.verify_and_read(location)

            t_build0 = time.perf_counter()
            cards = self._card_factory.build_cards(verified)
            waves_raw = verified.raw_bestiary.get("waves", [])
            events_raw = verified.raw_events.get("events", [])
            if not isinstance(waves_raw, list) or not isinstance(events_raw, list):
                raise ReleaseVerificationError(
                    ReleaseErrorCode.INVALID_ENTITY_DATA,
                    "Bestiary 'waves' and Events 'events' must be JSON arrays.",
                    failed_file="liaozhai_bestiary.json",
                )
            # Normalize UE5 base_pos tuple format without mutating verified raw dicts
            norm_waves: list[dict[str, Any]] = []
            for w in waves_raw:
                wcopy = dict(w)
                enemies_copy: list[dict[str, Any]] = []
                for e in wcopy.get("enemies", []):
                    ecopy = dict(e)
                    bp = ecopy.get("base_pos", [260.0, 0.0, 1.0])
                    ecopy["base_pos"] = (float(bp[0]), float(bp[1]), float(bp[2]))
                    enemies_copy.append(ecopy)
                wcopy["enemies"] = enemies_copy
                norm_waves.append(wcopy)

            norm_events = tuple(dict(ev) for ev in events_raw)
            build_ms = (time.perf_counter() - t_build0) * 1000.0
            total_ms = (time.perf_counter() - t0) * 1000.0

            timing = LoadTimingMetrics(
                pointer_ms=verified.timing.pointer_ms,
                manifest_ms=verified.timing.manifest_ms,
                hash_ms=verified.timing.hash_ms,
                parse_ms=verified.timing.parse_ms,
                build_ms=build_ms,
                total_ms=total_ms,
            )
            loaded_at = _utc_now_iso()
            new_snapshot = RuntimeReleaseSnapshot(
                release_id=verified.release_id,
                content_version=verified.content_version,
                schema_version=verified.schema_version,
                manifest_sha256=verified.manifest_sha256,
                bundle_sha256=verified.bundle_sha256,
                cards=cards,
                waves=tuple(norm_waves),
                events=norm_events,
                vertical_slice_card_id=location.vertical_slice_card_id,
                loaded_at_utc=loaded_at,
                location_source=location.source_kind,
            )
            result = ReleaseLoadResult(
                ok=True,
                error_code=ReleaseErrorCode.OK,
                active_release_id=new_snapshot.release_id,
                content_version=new_snapshot.content_version,
                schema_version=new_snapshot.schema_version,
                manifest_sha256=new_snapshot.manifest_sha256,
                bundle_sha256=new_snapshot.bundle_sha256,
                card_count=len(new_snapshot.cards),
                wave_count=len(new_snapshot.waves),
                event_count=len(new_snapshot.events),
                used_last_known_good=False,
                location_source=location.source_kind,
                loaded_at_utc=loaded_at,
                timing=timing,
            )
            with self._lock:
                self._active_snapshot = new_snapshot
                self._last_load_result = result
            return result
        except ReleaseVerificationError as exc:
            total_ms = (time.perf_counter() - t0) * 1000.0
            with self._lock:
                lkg = self._active_snapshot
                result = ReleaseLoadResult(
                    ok=False,
                    error_code=exc.error_code,
                    error_message=exc.message,
                    failed_file=exc.failed_file,
                    failed_entity_id=exc.entity_id,
                    active_release_id=lkg.release_id if lkg is not None else None,
                    content_version=lkg.content_version if lkg is not None else None,
                    schema_version=lkg.schema_version if lkg is not None else None,
                    manifest_sha256=lkg.manifest_sha256 if lkg is not None else None,
                    bundle_sha256=lkg.bundle_sha256 if lkg is not None else None,
                    card_count=len(lkg.cards) if lkg is not None else 0,
                    wave_count=len(lkg.waves) if lkg is not None else 0,
                    event_count=len(lkg.events) if lkg is not None else 0,
                    used_last_known_good=(lkg is not None),
                    location_source=location.source_kind,
                    timing=LoadTimingMetrics(total_ms=total_ms),
                )
                self._last_load_result = result
            return result
        except Exception as exc:
            total_ms = (time.perf_counter() - t0) * 1000.0
            with self._lock:
                lkg = self._active_snapshot
                result = ReleaseLoadResult(
                    ok=False,
                    error_code=ReleaseErrorCode.IO_ERROR,
                    error_message=f"Unexpected runtime adapter failure: {exc}",
                    active_release_id=lkg.release_id if lkg is not None else None,
                    content_version=lkg.content_version if lkg is not None else None,
                    schema_version=lkg.schema_version if lkg is not None else None,
                    manifest_sha256=lkg.manifest_sha256 if lkg is not None else None,
                    bundle_sha256=lkg.bundle_sha256 if lkg is not None else None,
                    card_count=len(lkg.cards) if lkg is not None else 0,
                    wave_count=len(lkg.waves) if lkg is not None else 0,
                    event_count=len(lkg.events) if lkg is not None else 0,
                    used_last_known_good=(lkg is not None),
                    location_source=location.source_kind,
                    timing=LoadTimingMetrics(total_ms=total_ms),
                )
                self._last_load_result = result
            return result

    def get_card(self, card_id: str) -> RuntimeCardEntity | None:
        with self._lock:
            snap = self._active_snapshot
            return snap.cards.get(card_id) if snap is not None else None

    def get_vertical_slice_card(self) -> RuntimeCardEntity | None:
        with self._lock:
            snap = self._active_snapshot
            if snap is None:
                return None
            return snap.cards.get(snap.vertical_slice_card_id)

    def export_runtime_catalog_dicts(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            snap = self._active_snapshot
            if snap is None:
                return {}
            return {cid: ent.to_runtime_dict() for cid, ent in snap.cards.items()}

    def export_runtime_waves(self) -> list[dict[str, Any]]:
        with self._lock:
            snap = self._active_snapshot
            if snap is None:
                return []
            return [dict(w) for w in snap.waves]

    def export_runtime_events(self) -> list[dict[str, Any]]:
        with self._lock:
            snap = self._active_snapshot
            if snap is None:
                return []
            return [dict(ev) for ev in snap.events]

