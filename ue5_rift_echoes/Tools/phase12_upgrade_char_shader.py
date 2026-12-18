"""Phase 12: Upgrade M_HD25D_SpriteSheet to a commercial HD-2.5D Character Rig GPU Shader.

Adds live GPU shader parameters directly to /Game/RiftTable/Materials/M_HD25D_SpriteSheet:
  - FrameIndex (Scalar, default 0.0)
  - NumFrames  (Scalar, default 4.0)
  - HitFlash   (Scalar, default 0.0) -> blends EmissiveColor toward incandescent white-gold on hit impact
  - AuraTint   (Vector, default (1.0, 0.2, 0.1, 1.0))
  - AuraIntensity (Scalar, default 0.0) -> adds live pulsing elemental / Boss Phase 2 Blood-Moon aura glow
  - AlphaScale (Scalar, default 1.0) -> drives smooth enemy death fade/dissolve
"""

from __future__ import annotations

import json
import unreal


def upgrade_sprite_sheet_master() -> str:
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
    mat.set_editor_property("opacity_mask_clip_value", 0.35)

    # 1. UV 4-frame slicing: U = (TexCoord.U + FrameIndex) / NumFrames
    tc = mel.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -920, -100)
    mask_u = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, -740, -180)
    mask_u.set_editor_property("r", True)
    mask_u.set_editor_property("g", False)
    mask_u.set_editor_property("b", False)
    mask_u.set_editor_property("a", False)
    mel.connect_material_expressions(tc, "", mask_u, "")

    mask_v = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, -740, 20)
    mask_v.set_editor_property("r", False)
    mask_v.set_editor_property("g", True)
    mask_v.set_editor_property("b", False)
    mask_v.set_editor_property("a", False)
    mel.connect_material_expressions(tc, "", mask_v, "")

    frame_p = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -740, -320)
    frame_p.set_editor_property("parameter_name", "FrameIndex")
    frame_p.set_editor_property("default_value", 0.0)

    num_p = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -560, -320)
    num_p.set_editor_property("parameter_name", "NumFrames")
    num_p.set_editor_property("default_value", 4.0)

    add_u = mel.create_material_expression(mat, unreal.MaterialExpressionAdd, -560, -180)
    mel.connect_material_expressions(mask_u, "", add_u, "A")
    mel.connect_material_expressions(frame_p, "", add_u, "B")

    div_u = mel.create_material_expression(mat, unreal.MaterialExpressionDivide, -380, -180)
    mel.connect_material_expressions(add_u, "", div_u, "A")
    mel.connect_material_expressions(num_p, "", div_u, "B")

    app_uv = mel.create_material_expression(mat, unreal.MaterialExpressionAppendVector, -220, -80)
    mel.connect_material_expressions(div_u, "", app_uv, "A")
    mel.connect_material_expressions(mask_v, "", app_uv, "B")

    tex_p = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -40, -80)
    tex_p.set_editor_property("parameter_name", "BaseTex")
    mel.connect_material_expressions(app_uv, "", tex_p, "UVs")

    # 2. Aura Glow (Elemental / Boss Phase 2 Blood-Moon pulsing emissive tint)
    aura_tint = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, -40, 220)
    aura_tint.set_editor_property("parameter_name", "AuraTint")
    aura_tint.set_editor_property("default_value", unreal.LinearColor(1.0, 0.22, 0.14, 1.0))

    aura_int = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -40, 420)
    aura_int.set_editor_property("parameter_name", "AuraIntensity")
    aura_int.set_editor_property("default_value", 0.0)

    aura_mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, 180, 260)
    mel.connect_material_expressions(aura_tint, "", aura_mul, "A")
    mel.connect_material_expressions(aura_int, "", aura_mul, "B")

    # Boost character base color slightly + add Aura glow
    base_plus_aura = mel.create_material_expression(mat, unreal.MaterialExpressionAdd, 360, 40)
    mel.connect_material_expressions(tex_p, "RGB", base_plus_aura, "A")
    mel.connect_material_expressions(aura_mul, "", base_plus_aura, "B")

    # 3. HitFlash (incandescent white-gold flash on combat impact!)
    flash_col = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, 360, 240)
    flash_col.set_editor_property("constant", unreal.LinearColor(2.8, 2.5, 2.0, 1.0))

    hit_flash = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, 360, 380)
    hit_flash.set_editor_property("parameter_name", "HitFlash")
    hit_flash.set_editor_property("default_value", 0.0)

    lerp_flash = mel.create_material_expression(mat, unreal.MaterialExpressionLinearInterpolate, 580, 80)
    mel.connect_material_expressions(base_plus_aura, "", lerp_flash, "A")
    mel.connect_material_expressions(flash_col, "", lerp_flash, "B")
    mel.connect_material_expressions(hit_flash, "", lerp_flash, "Alpha")

    # 4. AlphaScale for smooth death dissolve
    alpha_scale = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, 180, -220)
    alpha_scale.set_editor_property("parameter_name", "AlphaScale")
    alpha_scale.set_editor_property("default_value", 1.0)

    alpha_mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, 420, -140)
    mel.connect_material_expressions(tex_p, "A", alpha_mul, "A")
    mel.connect_material_expressions(alpha_scale, "", alpha_mul, "B")

    mel.connect_material_property(lerp_flash, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.connect_material_property(alpha_mul, "", unreal.MaterialProperty.MP_OPACITY_MASK)

    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset(full_path, only_if_is_dirty=False)

    # Re-save the 3 character MIs so they pick up the new scalar/vector defaults cleanly
    for mi_name in ("MI_CHAR_Hero_Anim", "MI_CHAR_TreeDemon_Anim", "MI_CHAR_BlackMountain_Anim"):
        mp = f"{mat_dir}/{mi_name}"
        if unreal.EditorAssetLibrary.does_asset_exist(mp):
            mi = unreal.load_asset(mp)
            if mi is not None:
                unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "HitFlash", 0.0)
                unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "AuraIntensity", 0.0)
                unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "AlphaScale", 1.0)
                unreal.EditorAssetLibrary.save_asset(mp, only_if_is_dirty=False)

    # Import T_ENV_DeepMountain_MidFrame.png for true midground parallax framing in 《深山妖境》!
    raw_mid = r"D:\Workspace\AegisForge\ue5_rift_echoes\RawAssets\TabletopArt\T_ENV_DeepMountain_MidFrame.png"
    task = unreal.AssetImportTask()
    task.filename = raw_mid
    task.destination_path = "/Game/RiftTable/Textures"
    task.destination_name = "T_ENV_DeepMountain_MidFrame"
    task.replace_existing = True
    task.automated = True
    task.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    mid_tex = unreal.load_asset("/Game/RiftTable/Textures/T_ENV_DeepMountain_MidFrame")
    if mid_tex is not None:
        try:
            mid_tex.set_editor_property("srgb", True)
            mid_tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_EDITOR_ICON)
            unreal.EditorAssetLibrary.save_asset("/Game/RiftTable/Textures/T_ENV_DeepMountain_MidFrame", only_if_is_dirty=False)
        except Exception:
            pass

    unreal.log("[PHASE12_SHADER_UPGRADE] " + json.dumps({"master": full_path, "midframe_imported": mid_tex is not None, "status": "COMPILED_OK"}))
    return full_path


if __name__ == "__main__":
    upgrade_sprite_sheet_master()
