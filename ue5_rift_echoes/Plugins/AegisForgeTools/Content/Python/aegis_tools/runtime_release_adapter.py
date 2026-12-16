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

import os
import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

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
