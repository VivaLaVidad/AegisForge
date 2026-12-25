"""Batch import Phase D4 StudioInk PNGs into /Game/UI/StudioInk/ with crisp UI compression.

Enforces on every Texture2D:
- CompressionSettings = TC_UserInterface2D
- MipGenSettings = TMGS_NoMipmaps
- LODGroup = TEXTUREGROUP_UI
- NeverStream = True
- SRGB = True

Never touches or saves any .umap. Writes `artifacts/phase_d4/studio_ui_import.json`.
"""
from __future__ import annotations

import json
from pathlib import Path

import unreal

ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = ROOT / "ue5_rift_echoes" / "RawAssets" / "UI" / "StudioInk"
OUT_REPORT = ROOT / "artifacts" / "phase_d4" / "studio_ui_import.json"
DEST_FOLDER = "/Game/UI/StudioInk"

imported: list[dict] = []
errors: list[str] = []

def _pick_enum(enum_cls, keywords: tuple[str, ...]):
    for kw in keywords:
        for attr in dir(enum_cls):
            if kw in attr.upper():
                val = getattr(enum_cls, attr)
                if isinstance(val, enum_cls):
                    return val
    return None


ui_comp = _pick_enum(unreal.TextureCompressionSettings, ("USER_INTERFACE", "EDITOR_ICON"))
no_mips = _pick_enum(unreal.TextureMipGenSettings, ("NO_MIPMAPS",))

for src in sorted(SRC_DIR.glob("*.png")):
    name = src.stem
    asset_path = f"{DEST_FOLDER}/{name}"
    try:
        task = unreal.AssetImportTask()
        task.filename = str(src)
        task.destination_path = DEST_FOLDER
        task.destination_name = name
        task.automated = True
        task.replace_existing = True
        task.save = True
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
        tex = unreal.load_asset(asset_path)
        if tex is None:
            raise RuntimeError(f"Failed to load {asset_path}")

        if ui_comp is not None:
            tex.set_editor_property("compression_settings", ui_comp)
        if no_mips is not None:
            tex.set_editor_property("mip_gen_settings", no_mips)
        tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_UI)
        tex.set_editor_property("never_stream", True)
        tex.set_editor_property("srgb", True)
        unreal.EditorAssetLibrary.save_loaded_asset(tex, only_if_is_dirty=False)

        imported.append({
            "asset": asset_path,
            "compression_settings": str(tex.get_editor_property("compression_settings")),
            "mip_gen_settings": str(tex.get_editor_property("mip_gen_settings")),
            "srgb": bool(tex.get_editor_property("srgb")),
        })
    except Exception as exc:
        errors.append(f"{asset_path}: {exc}")
        unreal.log_error(f"[REAL_RUNTIME_ERROR] Phase D4 import {asset_path}: {exc}")

OUT_REPORT.parent.mkdir(parents=True, exist_ok=True)
OUT_REPORT.write_text(
    json.dumps({"count": len(imported), "imported": imported, "errors": errors}, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
unreal.log(f"[PHASE_D4_IMPORT_DONE] count={len(imported)} errors={len(errors)}")
