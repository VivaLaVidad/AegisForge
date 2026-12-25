"""Read-Only UE 5.9 AssetRegistry Dependency Snapshot Exporter (~80 lines, Read-before-Write).

Exports incoming referencers & outgoing dependencies for:
- /Game/UI/StudioInk
- /Game/Audio/BGM
- /Game/RiftTable/Maps/L_LanruoCourtyard_VS

Run via:
  UnrealEditor-Cmd.exe ue5_rift_echoes/RiftEchoes.uproject -run=pythonscript
    -script=scripts/dump_ue_asset_deps.py -unattended -nop4 -nosplash -nullrhi
Never mutates or saves any UE asset or .umap.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path

import unreal

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = REPO_ROOT / "artifacts" / "phase_d4" / "ue_asset_deps.json"
SCAN_PATHS = ["/Game/UI/StudioInk", "/Game/Audio/BGM"]
CORE_PACKAGES = [
    "/Game/RiftTable/Maps/L_LanruoCourtyard_VS",
    "/Game/RiftTable/Maps/L_RiftTable_Main",
]


def _str_list(items) -> list[str]:
    return sorted({str(x) for x in (items or []) if str(x).startswith("/Game/")})


def main() -> None:
    reg = unreal.AssetRegistryHelpers.get_asset_registry()
    reg.scan_paths_synchronous(SCAN_PATHS + ["/Game/RiftTable/Maps"], force_rescan=True)
    dep_opts = unreal.AssetRegistryDependencyOptions(
        include_soft_package_references=True,
        include_hard_package_references=True,
        include_searchable_names=False,
        include_soft_management_references=False,
        include_hard_management_references=False,
    )

    packages: set[str] = set(CORE_PACKAGES)
    for folder in SCAN_PATHS:
        for asset_data in reg.get_assets_by_path(folder, recursive=True) or []:
            packages.add(str(asset_data.package_name))

    nodes: dict[str, dict[str, object]] = {}
    for pkg in sorted(packages):
        deps = _str_list(reg.get_dependencies(pkg, dep_opts))
        refs = _str_list(reg.get_referencers(pkg, dep_opts))
        nodes[pkg] = {
            "dependencies_count": len(deps),
            "referencers_count": len(refs),
            "dependencies": deps,
            "referencers": refs,
        }

    payload = {
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "read_only": True,
        "scanned_folders": SCAN_PATHS,
        "core_packages": CORE_PACKAGES,
        "total_assets": len(nodes),
        "studio_ink_count": sum(1 for k in nodes if k.startswith("/Game/UI/StudioInk/")),
        "bgm_count": sum(1 for k in nodes if k.startswith("/Game/Audio/BGM/")),
        "assets": nodes,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    unreal.log(f"[UE_ASSET_DEPS_DUMP] total_assets={len(nodes)} out={OUT_PATH}")


if __name__ == "__main__":
    main()
