"""UE 5.9 Batch Importer & NightWatch Map Builder (Phase 4D + Phase 5).

1. Imports Phase 4D Black Mountain Netherworld Shrine backdrop (`T_BG_BlackMountainShrine` + `MI_BG_BlackMountainShrine`).
2. Imports Phase 5 NightWatch Lantern-Wraith sprite (`T_NW_LanternWraith` + `MI_NW_LanternWraith`).
3. Creates isolated UE 5.9 map `/Game/NightWatch/Maps/L_NightWatch_Alley` bound to `NightWatchGameMode`
   (ZERO modification to `L_RiftTable_Main.umap` or `L_LanruoCourtyard_VS.umap`).
"""

from __future__ import annotations

import json
from pathlib import Path

import unreal

PROJECT_DIR = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()


def _import_tex(png_path: Path, pkg: str, name: str) -> Any:
    if not png_path.is_file():
        raise FileNotFoundError(f"Missing PNG: {png_path}")
    task = unreal.AssetImportTask()
    task.filename = str(png_path)
    task.destination_path = pkg
    task.destination_name = name
    task.automated = True
    task.replace_existing = True
    task.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    tex_path = f"{pkg}/{name}"
    tex = unreal.load_asset(tex_path)
    if tex is None:
        raise RuntimeError(f"Failed to load imported texture {tex_path}")
    tex.set_editor_property("srgb", True)
    tex.set_editor_property("address_x", unreal.TextureAddress.TA_CLAMP)
    tex.set_editor_property("address_y", unreal.TextureAddress.TA_CLAMP)
    unreal.EditorAssetLibrary.save_asset(tex_path)
    return tex


def _make_mi(mat_pkg: str, mat_name: str, parent_path: str, ref_mi_path: str, tex: Any) -> str:
    mat_path = f"{mat_pkg}/{mat_name}"
    mi = unreal.load_asset(mat_path)
    if mi is None:
        factory = unreal.MaterialInstanceConstantFactoryNew()
        mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            mat_name, mat_pkg, unreal.MaterialInstanceConstant, factory
        )
    parent = unreal.load_asset(parent_path)
    if parent is not None:
        mi.set_editor_property("parent", parent)
    pnames = []
    ref_mi = unreal.load_asset(ref_mi_path)
    if ref_mi is not None:
        try:
            for tpv in ref_mi.get_editor_property("texture_parameter_values"):
                pnames.append(str(tpv.get_editor_property("parameter_info").get_editor_property("name")))
        except Exception:
            pass
    if not pnames:
        pnames = ["SpriteTex", "BaseTex", "Texture", "Albedo"]
    for pn in pnames:
        try:
            unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(mi, pn, tex)
        except Exception:
            pass
    unreal.EditorAssetLibrary.save_asset(mat_path)
    return mat_path


def main() -> None:
    # 1. Phase 4D Black Mountain Netherworld Shrine Backdrop (Game #1 Wave 4-5)
    bg_png = PROJECT_DIR / "RawAssets" / "TabletopArt" / "T_BG_BlackMountainShrine.png"
    bg_tex = _import_tex(bg_png, "/Game/RiftTable/Textures", "T_BG_BlackMountainShrine")
    bg_parent = "/Game/RiftTable/Materials/M_LiaozhaiSprite25D"
    ref_bg = unreal.load_asset("/Game/RiftTable/Materials/MI_BG_LiaozhaiLanruoTemple")
    if ref_bg is not None:
        try:
            p_obj = ref_bg.get_editor_property("parent")
            if p_obj is not None:
                bg_parent = p_obj.get_path_name()
        except Exception:
            pass
    bg_mi = _make_mi(
        "/Game/RiftTable/Materials",
        "MI_BG_BlackMountainShrine",
        bg_parent,
        "/Game/RiftTable/Materials/MI_BG_LiaozhaiLanruoTemple",
        bg_tex,
    )

    # 2. Phase 5 NightWatch Lantern-Wraith Demon (Game #2 Area Boss)
    nw_png = PROJECT_DIR / "RawAssets" / "NightWatchArt" / "T_NW_LanternWraith.png"
    nw_tex = _import_tex(nw_png, "/Game/NightWatch/Textures", "T_NW_LanternWraith")
    nw_mi = _make_mi(
        "/Game/NightWatch/Materials",
        "MI_NW_LanternWraith",
        "/Game/RiftTable/Materials/M_LiaozhaiSprite25D",
        "/Game/RiftTable/Materials/MI_CHAR_PaintedSkin",
        nw_tex,
    )

    # 3. Build isolated UE 5.9 Map `/Game/NightWatch/Maps/L_NightWatch_Alley`
    nw_map = "/Game/NightWatch/Maps/L_NightWatch_Alley"
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    les.new_level(nw_map)
    from nightwatch import nightwatch_game

    nightwatch_game.wire_nightwatch_gamemode()
    les.save_current_level()

    unreal.log(
        f"[PHASE5_IMPORT] {json.dumps({'bg_mi': bg_mi, 'nw_mi': nw_mi, 'nw_map': nw_map}, ensure_ascii=False)}"
    )


main()
