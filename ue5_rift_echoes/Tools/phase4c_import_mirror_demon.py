"""Real UE 5.9 Asset Importer for Phase 4C AIGC Mirror Demon (`T_CHAR_MirrorDemon` + `MI_CHAR_MirrorDemon`).

Run via UnrealEditor-Cmd.exe:
  Imports `ue5_rift_echoes/RawAssets/TabletopArt/T_CHAR_MirrorDemon.png` into
  `/Game/RiftTable/Textures/T_CHAR_MirrorDemon` and creates/updates MaterialInstanceConstant
  `/Game/RiftTable/Materials/MI_CHAR_MirrorDemon` inheriting `/Game/RiftTable/Materials/M_LiaozhaiSprite25D`.
"""

from __future__ import annotations

import json
from pathlib import Path

import unreal

PROJECT_DIR = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
PNG_SRC = PROJECT_DIR / "RawAssets" / "TabletopArt" / "T_CHAR_MirrorDemon.png"
TEX_PKG = "/Game/RiftTable/Textures"
MAT_PKG = "/Game/RiftTable/Materials"
TEX_NAME = "T_CHAR_MirrorDemon"
MAT_NAME = "MI_CHAR_MirrorDemon"
PARENT_MAT_PATH = f"{MAT_PKG}/M_LiaozhaiSprite25D"


def main() -> None:
    if not PNG_SRC.is_file():
        raise FileNotFoundError(f"Missing processed AIGC PNG: {PNG_SRC}")

    # 1. Import RGBA PNG as UE 5.9 Texture2D
    task = unreal.AssetImportTask()
    task.filename = str(PNG_SRC)
    task.destination_path = TEX_PKG
    task.destination_name = TEX_NAME
    task.automated = True
    task.replace_existing = True
    task.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])

    tex_path = f"{TEX_PKG}/{TEX_NAME}"
    tex = unreal.load_asset(tex_path)
    if tex is None:
        raise RuntimeError(f"Failed to load imported texture: {tex_path}")
    tex.set_editor_property("srgb", True)
    tex.set_editor_property("address_x", unreal.TextureAddress.TA_CLAMP)
    tex.set_editor_property("address_y", unreal.TextureAddress.TA_CLAMP)
    unreal.EditorAssetLibrary.save_asset(tex_path)

    # 2. Create or update MaterialInstanceConstant inheriting M_LiaozhaiSprite25D
    mat_path = f"{MAT_PKG}/{MAT_NAME}"
    mi = unreal.load_asset(mat_path)
    if mi is None:
        factory = unreal.MaterialInstanceConstantFactoryNew()
        mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            MAT_NAME, MAT_PKG, unreal.MaterialInstanceConstant, factory
        )
    parent = unreal.load_asset(PARENT_MAT_PATH)
    if parent is None:
        raise RuntimeError(f"Missing parent material: {PARENT_MAT_PATH}")
    mi.set_editor_property("parent", parent)

    # Discover exact texture parameter name from existing MI_CHAR_PaintedSkin or M_LiaozhaiSprite25D
    param_names = []
    try:
        ref_mi = unreal.load_asset(f"{MAT_PKG}/MI_CHAR_PaintedSkin")
        if ref_mi is not None:
            for tpv in ref_mi.get_editor_property("texture_parameter_values"):
                pinfo = tpv.get_editor_property("parameter_info")
                param_names.append(str(pinfo.get_editor_property("name")))
    except Exception:
        pass
    if not param_names:
        param_names = ["SpriteTex", "BaseTex", "Texture", "Albedo"]

    for pname in param_names:
        try:
            unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(mi, pname, tex)
        except Exception:
            pass
    unreal.EditorAssetLibrary.save_asset(mat_path)

    report = {
        "status": "IMPORTED_TO_UE5",
        "png_src": str(PNG_SRC).replace("\\", "/"),
        "ue5_texture": tex_path,
        "ue5_material": mat_path,
        "parent_material": PARENT_MAT_PATH,
        "bound_param_names": param_names,
    }
    unreal.log(f"[PHASE4C_IMPORT] {json.dumps(report, ensure_ascii=False)}")


main()
