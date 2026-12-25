"""UE 5.9 Phase 11 Importer & Animated HD-2.5D Sprite-Sheet Master Material Builder.

Builds:
  - `/Game/RiftTable/Materials/M_HD25D_SpriteSheet` (Masked material with `BaseTex`, `FrameIndex`, `NumFrames`
    so real 3D UE 5.9 character standees animate smoothly across Idle / Attack / Phase2 / Hit / Death!)
Imports & creates Material Instances for:
  - `/Game/RiftTable/Textures/T_BG_DeepMountainMist` (replaced with brand-new original Nano Banana 16:9 painting!)
  - `/Game/RiftTable/Textures/T_CHAR_Hero_AnimSheet` + `MI_CHAR_Hero_Anim`
  - `/Game/RiftTable/Textures/T_CHAR_TreeDemon_AnimSheet` + `MI_CHAR_TreeDemon_Anim`
  - `/Game/RiftTable/Textures/T_CHAR_BlackMountain_AnimSheet` + `MI_CHAR_BlackMountain_Anim`
"""

from __future__ import annotations

import json
from pathlib import Path

import unreal

RAW_ART = Path(r"D:\Workspace\AegisForge\ue5_rift_echoes\RawAssets\TabletopArt")


def _import_tex(src: Path, dest_path: str, name: str) -> str:
    task = unreal.AssetImportTask()
    task.filename = str(src)
    task.destination_path = dest_path
    task.destination_name = name
    task.replace_existing = True
    task.automated = True
    task.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    obj = f"{dest_path}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(obj):
        unreal.EditorAssetLibrary.save_asset(obj, only_if_is_dirty=False)
    return obj


def _build_sprite_sheet_master() -> str:
    """Create `/Game/RiftTable/Materials/M_HD25D_SpriteSheet` (UV frame-slicing Masked material)."""
    mat_dir = "/Game/RiftTable/Materials"
    mat_name = "M_HD25D_SpriteSheet"
    full_path = f"{mat_dir}/{mat_name}"
    if unreal.EditorAssetLibrary.does_asset_exist(full_path):
        mat = unreal.load_asset(full_path)
    else:
        mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            mat_name, mat_dir, unreal.Material, unreal.MaterialFactoryNew()
        )
    mel = unreal.MaterialEditingLibrary
    mel.delete_all_material_expressions(mat)
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    mat.set_editor_property("two_sided", True)

    # U_final = (U / NumFrames) + (FrameIndex / NumFrames), V_final = V
    uv = mel.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -920, -100)
    mask_u = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, -740, -140)
    mask_u.set_editor_property("r", True)
    mask_u.set_editor_property("g", False)
    mask_u.set_editor_property("b", False)
    mask_u.set_editor_property("a", False)
    mel.connect_material_expressions(uv, "", mask_u, "")

    mask_v = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, -740, 40)
    mask_v.set_editor_property("r", False)
    mask_v.set_editor_property("g", True)
    mask_v.set_editor_property("b", False)
    mask_v.set_editor_property("a", False)
    mel.connect_material_expressions(uv, "", mask_v, "")

    frame_p = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -740, -260)
    frame_p.set_editor_property("parameter_name", "FrameIndex")
    frame_p.set_editor_property("default_value", 0.0)

    num_p = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -740, -360)
    num_p.set_editor_property("parameter_name", "NumFrames")
    num_p.set_editor_property("default_value", 4.0)

    add_u = mel.create_material_expression(mat, unreal.MaterialExpressionAdd, -540, -160)
    mel.connect_material_expressions(mask_u, "", add_u, "A")
    mel.connect_material_expressions(frame_p, "", add_u, "B")

    div_u = mel.create_material_expression(mat, unreal.MaterialExpressionDivide, -380, -160)
    mel.connect_material_expressions(add_u, "", div_u, "A")
    mel.connect_material_expressions(num_p, "", div_u, "B")

    app_uv = mel.create_material_expression(mat, unreal.MaterialExpressionAppendVector, -220, -80)
    mel.connect_material_expressions(div_u, "", app_uv, "A")
    mel.connect_material_expressions(mask_v, "", app_uv, "B")

    tex_p = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -40, -80)
    tex_p.set_editor_property("parameter_name", "BaseTex")
    mel.connect_material_expressions(app_uv, "", tex_p, "UVs")
    mel.connect_material_property(tex_p, "RGB", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.connect_material_property(tex_p, "A", unreal.MaterialProperty.MP_OPACITY_MASK)

    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset(full_path, only_if_is_dirty=False)
    return full_path


def _create_anim_mi(parent_path: str, tex_path: str, mi_name: str) -> str:
    mat_dir = "/Game/RiftTable/Materials"
    full_path = f"{mat_dir}/{mi_name}"
    parent = unreal.load_asset(parent_path)
    tex = unreal.load_asset(tex_path)
    if unreal.EditorAssetLibrary.does_asset_exist(full_path):
        mi = unreal.load_asset(full_path)
    else:
        mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            mi_name, mat_dir, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew()
        )
    if mi is not None and parent is not None:
        mi.set_editor_property("parent", parent)
        if tex is not None:
            unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(mi, "BaseTex", tex)
        unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "NumFrames", 4.0)
        unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "FrameIndex", 0.0)
        unreal.EditorAssetLibrary.save_asset(full_path, only_if_is_dirty=False)
    return full_path


def main() -> None:
    # 1. Import brand-new original Nano Banana Deep Mountain Mist backdrop & bind MI_BG_DeepMountainMist
    t_bg = _import_tex(RAW_ART / "T_BG_DeepMountainMist_P11.png", "/Game/RiftTable/Textures", "T_BG_DeepMountainMist")
    bg_mi = unreal.load_asset("/Game/RiftTable/Materials/MI_BG_DeepMountainMist")
    bg_tex = unreal.load_asset(t_bg)
    if bg_mi is not None and bg_tex is not None:
        try:
            unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(bg_mi, "BaseTex", bg_tex)
            unreal.EditorAssetLibrary.save_asset("/Game/RiftTable/Materials/MI_BG_DeepMountainMist", only_if_is_dirty=False)
        except Exception:
            pass

    # 2. Build M_HD25D_SpriteSheet & import all 3 animated character sheets
    master = _build_sprite_sheet_master()
    imported_mis = []
    for raw_name, tex_name, mi_name in [
        ("T_CHAR_Hero_AnimSheet.png", "T_CHAR_Hero_AnimSheet", "MI_CHAR_Hero_Anim"),
        ("T_CHAR_TreeDemon_AnimSheet.png", "T_CHAR_TreeDemon_AnimSheet", "MI_CHAR_TreeDemon_Anim"),
        ("T_CHAR_BlackMountain_AnimSheet.png", "T_CHAR_BlackMountain_AnimSheet", "MI_CHAR_BlackMountain_Anim"),
    ]:
        tp = _import_tex(RAW_ART / raw_name, "/Game/RiftTable/Textures", tex_name)
        imported_mis.append(_create_anim_mi(master, tp, mi_name))

    unreal.log("[PHASE11_IMPORT] " + json.dumps({
        "master_material": master,
        "bg_updated": t_bg,
        "anim_materials": imported_mis,
    }, ensure_ascii=False))


main()
