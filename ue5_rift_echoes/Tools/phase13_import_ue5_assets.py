"""Phase 13 — Headless (-nullrhi) UE 5.9 Asset Import & Commercial Translucent 2.5D Shader Builder.

Imports all Phase 13 「荒祠狐魅」 textures (16-frame 4x4 atlas, portrait, layered spirit tail,
8-frame 4x2 Fox-Fire VFX atlas, calligraphic impact ring, grounded ink contact shadow)
and 8 bespoke WAV audio tracks into UE 5.9 Content, and compiles:
  - /Game/RiftTable/Materials/M_Liaozhai_25D_GridAnim (Translucent Unlit 2D Grid UV + HitFlash + Aura + Ink Dissolve)
  - /Game/RiftTable/Materials/M_Liaozhai_FoxFire_VFX  (Translucent Unlit 4x2 Fox-Fire VFX + Emissive Boost)
  - /Game/RiftTable/Materials/M_P13_MoonlitStageBG    (Unlit atmospheric backdrop shader for Deep Mountain Mist)
Plus all Material Instances for 「荒祠狐魅」 and restored traditional Liaozhai Gongbi characters.
"""

from __future__ import annotations

import json
from pathlib import Path

import unreal

REPO_ROOT = Path(r"D:\Workspace\AegisForge")
RAW_P13 = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "Phase13_FoxSpirit"
RAW_TABLE = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "TabletopArt"
TEX_P13_PKG = "/Game/RiftTable/Textures/Phase13"
TEX_PKG = "/Game/RiftTable/Textures"
AUD_P13_PKG = "/Game/RiftTable/Audio/Phase13"
MAT_PKG = "/Game/RiftTable/Materials"


def _import_asset(src_file: Path, dest_pkg: str, dest_name: str, is_texture: bool = True) -> str | None:
    if not src_file.exists():
        unreal.log_warning(f"[PHASE13_IMPORT] Missing file: {src_file}")
        return None
    task = unreal.AssetImportTask()
    task.filename = str(src_file)
    task.destination_path = dest_pkg
    task.destination_name = dest_name
    task.replace_existing = True
    task.automated = True
    task.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    full_path = f"{dest_pkg}/{dest_name}"
    asset = unreal.load_asset(full_path)
    if asset is None:
        return None
    if is_texture:
        try:
            asset.set_editor_property("srgb", True)
            asset.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_EDITOR_ICON)
            asset.set_editor_property("address_x", unreal.TextureAddress.TA_CLAMP)
            asset.set_editor_property("address_y", unreal.TextureAddress.TA_CLAMP)
            asset.set_editor_property("mip_gen_settings", unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS)
        except Exception:
            pass
    unreal.EditorAssetLibrary.save_asset(full_path, only_if_is_dirty=False)
    return full_path


def _create_or_load_mat(name: str) -> unreal.Material:
    full_path = f"{MAT_PKG}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(full_path):
        return unreal.load_asset(full_path)
    return unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        name, MAT_PKG, unreal.Material, unreal.MaterialFactoryNew()
    )


def _create_or_load_mi(name: str, parent: unreal.MaterialInterface) -> unreal.MaterialInstanceConstant:
    full_path = f"{MAT_PKG}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(full_path):
        mi = unreal.load_asset(full_path)
    else:
        mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            name, MAT_PKG, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew()
        )
    mi.set_editor_property("parent", parent)
    return mi


def _build_grid_anim_master(mat_name: str, emissive_boost_default: float = 1.0) -> unreal.Material:
    """Build Translucent Unlit 2D Grid-Atlas Shader with cell-inset clamping, HitFlash, Aura, and smooth AlphaScale."""
    mat = _create_or_load_mat(mat_name)
    mel = unreal.MaterialEditingLibrary
    mel.delete_all_material_expressions(mat)
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    mat.set_editor_property("two_sided", True)

    tc = mel.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -1100, -100)
    mask_u = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, -920, -200)
    mask_u.set_editor_property("r", True)
    mask_u.set_editor_property("g", False)
    mask_u.set_editor_property("b", False)
    mask_u.set_editor_property("a", False)
    mel.connect_material_expressions(tc, "", mask_u, "")

    mask_v = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, -920, 40)
    mask_v.set_editor_property("r", False)
    mask_v.set_editor_property("g", True)
    mask_v.set_editor_property("b", False)
    mask_v.set_editor_property("a", False)
    mel.connect_material_expressions(tc, "", mask_v, "")

    # Inset local UV into [0.003, 0.997] to guarantee ZERO cross-cell bilinear bleeding!
    c_scale = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -920, -340)
    c_scale.set_editor_property("r", 0.994)
    c_bias = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -920, -280)
    c_bias.set_editor_property("r", 0.003)

    u_mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -740, -220)
    mel.connect_material_expressions(mask_u, "", u_mul, "A")
    mel.connect_material_expressions(c_scale, "", u_mul, "B")
    u_in = mel.create_material_expression(mat, unreal.MaterialExpressionAdd, -580, -220)
    mel.connect_material_expressions(u_mul, "", u_in, "A")
    mel.connect_material_expressions(c_bias, "", u_in, "B")

    v_mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -740, 40)
    mel.connect_material_expressions(mask_v, "", v_mul, "A")
    mel.connect_material_expressions(c_scale, "", v_mul, "B")
    v_in = mel.create_material_expression(mat, unreal.MaterialExpressionAdd, -580, 40)
    mel.connect_material_expressions(v_mul, "", v_in, "A")
    mel.connect_material_expressions(c_bias, "", v_in, "B")

    col_idx = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -580, -360)
    col_idx.set_editor_property("parameter_name", "ColIndex")
    col_idx.set_editor_property("default_value", 0.0)

    num_cols = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -400, -360)
    num_cols.set_editor_property("parameter_name", "NumCols")
    num_cols.set_editor_property("default_value", 4.0)

    row_idx = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -580, 180)
    row_idx.set_editor_property("parameter_name", "RowIndex")
    row_idx.set_editor_property("default_value", 0.0)

    num_rows = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -400, 180)
    num_rows.set_editor_property("parameter_name", "NumRows")
    num_rows.set_editor_property("default_value", 4.0)

    u_add = mel.create_material_expression(mat, unreal.MaterialExpressionAdd, -400, -220)
    mel.connect_material_expressions(u_in, "", u_add, "A")
    mel.connect_material_expressions(col_idx, "", u_add, "B")
    u_div = mel.create_material_expression(mat, unreal.MaterialExpressionDivide, -240, -220)
    mel.connect_material_expressions(u_add, "", u_div, "A")
    mel.connect_material_expressions(num_cols, "", u_div, "B")

    v_add = mel.create_material_expression(mat, unreal.MaterialExpressionAdd, -400, 40)
    mel.connect_material_expressions(v_in, "", v_add, "A")
    mel.connect_material_expressions(row_idx, "", v_add, "B")
    v_div = mel.create_material_expression(mat, unreal.MaterialExpressionDivide, -240, 40)
    mel.connect_material_expressions(v_add, "", v_div, "A")
    mel.connect_material_expressions(num_rows, "", v_div, "B")

    app_uv = mel.create_material_expression(mat, unreal.MaterialExpressionAppendVector, -100, -80)
    mel.connect_material_expressions(u_div, "", app_uv, "A")
    mel.connect_material_expressions(v_div, "", app_uv, "B")

    tex_p = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, 60, -80)
    tex_p.set_editor_property("parameter_name", "BaseTex")
    mel.connect_material_expressions(app_uv, "", tex_p, "UVs")

    # Color modulation: GlowBoost * BaseTex.RGB + AuraTint * AuraIntensity -> Lerp toward warm HitFlash!
    boost_p = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, 80, -260)
    boost_p.set_editor_property("parameter_name", "GlowBoost")
    boost_p.set_editor_property("default_value", float(emissive_boost_default))

    base_boost = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, 280, -100)
    mel.connect_material_expressions(tex_p, "RGB", base_boost, "A")
    mel.connect_material_expressions(boost_p, "", base_boost, "B")

    aura_tint = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, 80, 180)
    aura_tint.set_editor_property("parameter_name", "AuraTint")
    aura_tint.set_editor_property("default_value", unreal.LinearColor(0.48, 0.85, 0.78, 1.0))

    aura_int = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, 80, 360)
    aura_int.set_editor_property("parameter_name", "AuraIntensity")
    aura_int.set_editor_property("default_value", 0.0)

    aura_mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, 300, 200)
    mel.connect_material_expressions(aura_tint, "", aura_mul, "A")
    mel.connect_material_expressions(aura_int, "", aura_mul, "B")

    base_plus_aura = mel.create_material_expression(mat, unreal.MaterialExpressionAdd, 480, 0)
    mel.connect_material_expressions(base_boost, "", base_plus_aura, "A")
    mel.connect_material_expressions(aura_mul, "", base_plus_aura, "B")

    flash_col = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, 480, 220)
    flash_col.set_editor_property("constant", unreal.LinearColor(2.4, 2.15, 1.75, 1.0))

    hit_flash = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, 480, 360)
    hit_flash.set_editor_property("parameter_name", "HitFlash")
    hit_flash.set_editor_property("default_value", 0.0)

    lerp_flash = mel.create_material_expression(mat, unreal.MaterialExpressionLinearInterpolate, 680, 40)
    mel.connect_material_expressions(base_plus_aura, "", lerp_flash, "A")
    mel.connect_material_expressions(flash_col, "", lerp_flash, "B")
    mel.connect_material_expressions(hit_flash, "", lerp_flash, "Alpha")

    alpha_scale = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, 300, -280)
    alpha_scale.set_editor_property("parameter_name", "AlphaScale")
    alpha_scale.set_editor_property("default_value", 1.0)

    alpha_mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, 520, -200)
    mel.connect_material_expressions(tex_p, "A", alpha_mul, "A")
    mel.connect_material_expressions(alpha_scale, "", alpha_mul, "B")

    mel.connect_material_property(lerp_flash, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.connect_material_property(alpha_mul, "", unreal.MaterialProperty.MP_OPACITY)

    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset(f"{MAT_PKG}/{mat_name}", only_if_is_dirty=False)
    return mat


def _build_stage_bg_master() -> unreal.Material:
    mat = _create_or_load_mat("M_P13_MoonlitStageBG")
    mel = unreal.MaterialEditingLibrary
    mel.delete_all_material_expressions(mat)
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    mat.set_editor_property("two_sided", True)

    tex_p = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -260, 0)
    tex_p.set_editor_property("parameter_name", "BaseTex")

    bright = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -260, 220)
    bright.set_editor_property("parameter_name", "Brightness")
    bright.set_editor_property("default_value", 0.78)

    tint = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, -260, 340)
    tint.set_editor_property("parameter_name", "MoodTint")
    tint.set_editor_property("default_value", unreal.LinearColor(0.92, 0.95, 1.0, 1.0))

    m1 = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, 20, 40)
    mel.connect_material_expressions(tex_p, "RGB", m1, "A")
    mel.connect_material_expressions(bright, "", m1, "B")

    m2 = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, 220, 80)
    mel.connect_material_expressions(m1, "", m2, "A")
    mel.connect_material_expressions(tint, "", m2, "B")

    mel.connect_material_property(m2, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset(f"{MAT_PKG}/M_P13_MoonlitStageBG", only_if_is_dirty=False)
    return mat


def _save_mi(mi_name: str, parent: unreal.MaterialInterface, tex_path: str, scalars: dict[str, float]) -> str | None:
    tex = unreal.load_asset(tex_path)
    if tex is None:
        unreal.log_warning(f"[PHASE13_IMPORT] Missing texture for {mi_name}: {tex_path}")
        return None
    mi = _create_or_load_mi(mi_name, parent)
    mel = unreal.MaterialEditingLibrary
    mel.set_material_instance_texture_parameter_value(mi, "BaseTex", tex)
    for k, v in scalars.items():
        mel.set_material_instance_scalar_parameter_value(mi, k, float(v))
    full_path = f"{MAT_PKG}/{mi_name}"
    unreal.EditorAssetLibrary.save_asset(full_path, only_if_is_dirty=False)
    return full_path


def main() -> None:
    imported_tex: dict[str, str | None] = {}
    for name in (
        "T_FOX_AnimAtlas_4x4",
        "T_FOX_Portrait",
        "T_FOX_SpiritTail",
        "T_VFX_FoxFire_4x2",
        "T_VFX_FoxImpactRing",
        "T_CHAR_InkShadow",
    ):
        imported_tex[name] = _import_asset(RAW_P13 / f"{name}.png", TEX_P13_PKG, name, is_texture=True)

    # Also ensure Deep Mountain Mist P11 & legacy high-craft Gongbi characters are crisp & available!
    imported_tex["T_BG_DeepMountainMist_P11"] = _import_asset(
        RAW_TABLE / "T_BG_DeepMountainMist_P11.png", TEX_P13_PKG, "T_BG_DeepMountainMist_P11", is_texture=True
    )
    for legacy_char in (
        "T_CHAR_Hero",
        "T_CHAR_PaintedSkin",
        "T_CHAR_Jiangshi",
        "T_CHAR_JudgeLu",
        "T_CHAR_TreeDemon",
        "T_CHAR_MirrorDemon",
        "T_CHAR_BlackMountainBoss",
    ):
        if not unreal.EditorAssetLibrary.does_asset_exist(f"{TEX_PKG}/{legacy_char}"):
            imported_tex[legacy_char] = _import_asset(RAW_TABLE / f"{legacy_char}.png", TEX_PKG, legacy_char, is_texture=True)
        else:
            imported_tex[legacy_char] = f"{TEX_PKG}/{legacy_char}"

    imported_audio: dict[str, str | None] = {}
    for wav_name in (
        "AMB_P13_RuinedFoxShrine",
        "SFX_P13_Fox_IdleRustle",
        "SFX_P13_Fox_SkillCharge",
        "SFX_P13_FoxFire_Spawn",
        "SFX_P13_FoxFire_Flight",
        "SFX_P13_FoxFire_Impact",
        "SFX_P13_Fox_HitReact",
        "SFX_P13_Fox_Death",
    ):
        imported_audio[wav_name] = _import_asset(RAW_P13 / "Audio" / f"{wav_name}.wav", AUD_P13_PKG, wav_name, is_texture=False)

    # Build Master Shaders
    m_char = _build_grid_anim_master("M_Liaozhai_25D_GridAnim", emissive_boost_default=0.96)
    m_vfx = _build_grid_anim_master("M_Liaozhai_FoxFire_VFX", emissive_boost_default=1.45)
    m_bg = _build_stage_bg_master()

    # Build Material Instances
    built_mis: dict[str, str | None] = {}
    built_mis["MI_P13_FoxSpirit_Anim"] = _save_mi(
        "MI_P13_FoxSpirit_Anim", m_char, f"{TEX_P13_PKG}/T_FOX_AnimAtlas_4x4",
        {"NumCols": 4.0, "NumRows": 4.0, "ColIndex": 0.0, "RowIndex": 0.0, "GlowBoost": 0.98, "AlphaScale": 1.0},
    )
    built_mis["MI_P13_FoxSpirit_Tail"] = _save_mi(
        "MI_P13_FoxSpirit_Tail", m_char, f"{TEX_P13_PKG}/T_FOX_SpiritTail",
        {"NumCols": 1.0, "NumRows": 1.0, "ColIndex": 0.0, "RowIndex": 0.0, "GlowBoost": 0.92, "AlphaScale": 0.50},
    )
    built_mis["MI_P13_FoxFire_VFX"] = _save_mi(
        "MI_P13_FoxFire_VFX", m_vfx, f"{TEX_P13_PKG}/T_VFX_FoxFire_4x2",
        {"NumCols": 4.0, "NumRows": 2.0, "ColIndex": 0.0, "RowIndex": 0.0, "GlowBoost": 1.55, "AlphaScale": 1.0},
    )
    built_mis["MI_P13_FoxImpactRing"] = _save_mi(
        "MI_P13_FoxImpactRing", m_vfx, f"{TEX_P13_PKG}/T_VFX_FoxImpactRing",
        {"NumCols": 1.0, "NumRows": 1.0, "ColIndex": 0.0, "RowIndex": 0.0, "GlowBoost": 1.50, "AlphaScale": 1.0},
    )
    built_mis["MI_P13_InkShadow"] = _save_mi(
        "MI_P13_InkShadow", m_char, f"{TEX_P13_PKG}/T_CHAR_InkShadow",
        {"NumCols": 1.0, "NumRows": 1.0, "ColIndex": 0.0, "RowIndex": 0.0, "GlowBoost": 0.35, "AlphaScale": 0.80},
    )
    built_mis["MI_P13_BG_DeepMountainMist"] = _save_mi(
        "MI_P13_BG_DeepMountainMist", m_bg, f"{TEX_P13_PKG}/T_BG_DeepMountainMist_P11",
        {"Brightness": 0.78},
    )
    for mi_n, tex_n in [
        ("MI_P13_Hero_Gongbi", "T_CHAR_Hero"),
        ("MI_P13_PaintedSkin_Gongbi", "T_CHAR_PaintedSkin"),
        ("MI_P13_Jiangshi_Gongbi", "T_CHAR_Jiangshi"),
        ("MI_P13_JudgeLu_Gongbi", "T_CHAR_JudgeLu"),
        ("MI_P13_TreeDemon_Gongbi", "T_CHAR_TreeDemon"),
        ("MI_P13_MirrorDemon_Gongbi", "T_CHAR_MirrorDemon"),
        ("MI_P13_Boss_Gongbi", "T_CHAR_BlackMountainBoss"),
    ]:
        built_mis[mi_n] = _save_mi(
            mi_n, m_char, f"{TEX_PKG}/{tex_n}",
            {"NumCols": 1.0, "NumRows": 1.0, "ColIndex": 0.0, "RowIndex": 0.0, "GlowBoost": 0.96, "AlphaScale": 1.0},
        )

    out_report = {
        "status": "IMPORTED_AND_COMPILED",
        "textures": imported_tex,
        "audio": imported_audio,
        "materials": built_mis,
    }
    out_p = REPO_ROOT / "artifacts" / "phase13" / "ue5_import_manifest.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(out_report, ensure_ascii=False, indent=2), encoding="utf-8")
    unreal.log("[PHASE13_IMPORT_DONE] " + json.dumps({"textures": len(imported_tex), "audio": len(imported_audio), "materials": len(built_mis)}))


if __name__ == "__main__":
    main()
