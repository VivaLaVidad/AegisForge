"""Import Phase D3 Song-dynasty Dark Ink & Matte Gilded UI PNGs into /Game/UI/InkStyle/.

Runs inside UnrealEditor-Cmd.exe (zero C++, NEVER touches any .umap).
"""
from __future__ import annotations

import json
from pathlib import Path

import unreal

ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = ROOT / "ue5_rift_echoes" / "RawAssets" / "UI" / "InkStyle"
OUT_REPORT = ROOT / "artifacts" / "phase_d3" / "ui_texture_import.json"
DEST_FOLDER = "/Game/UI/InkStyle"

imported: list[str] = []
errors: list[str] = []

for src in sorted(SRC_DIR.glob("*.png")):
    asset_name = src.stem
    asset_path = f"{DEST_FOLDER}/{asset_name}"
    try:
        task = unreal.AssetImportTask()
        task.filename = str(src)
        task.destination_path = DEST_FOLDER
        task.destination_name = asset_name
        task.automated = True
        task.replace_existing = True
        task.save = True
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
        tex = unreal.load_asset(asset_path)
        if tex is None:
            raise RuntimeError(f"Failed to load imported texture: {asset_path}")
        try:
            tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_UI)
            tex.set_editor_property("never_stream", True)
            tex.set_editor_property("srgb", True)
        except Exception as prop_exc:
            unreal.log_warning(f"[PHASE_D3_IMPORT] property warn on {asset_path}: {prop_exc}")
        unreal.EditorAssetLibrary.save_loaded_asset(tex, only_if_is_dirty=False)
        imported.append(asset_path)
    except Exception as exc:
        errors.append(f"{asset_path}: {exc}")
        unreal.log_error(f"[REAL_RUNTIME_ERROR] D3 UI texture import {asset_path}: {exc}")

OUT_REPORT.parent.mkdir(parents=True, exist_ok=True)
OUT_REPORT.write_text(
    json.dumps({"imported": imported, "errors": errors}, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
unreal.log(f"[PHASE_D3_IMPORT_DONE] count={len(imported)} errors={len(errors)}")
