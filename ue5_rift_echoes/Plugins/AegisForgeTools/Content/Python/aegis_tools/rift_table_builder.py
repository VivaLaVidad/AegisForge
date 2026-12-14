"""UE 5.9 High-Craft PBR Level & Multi-Material 3D Asset Builder for 《裂隙牌桌 / Pactbreaker》.

Look-Dev Upgrade:
- True PBR Master Material (M_RiftPBR_Master): Albedo Texture + Tangent-Space Normal Map +
  Metallic + Roughness + Fresnel Rim Lighting + Emissive Glow.
- Multi-Material-Slot Sculpted Models via GeometryScript material_id (0=Cloth/Wood/Obsidian,
  1=Hammered Metallic Brass/Gold, 2=Blooming Emissive Eyes/Lantern/Molten Core/Flames).
- Atmospheric Foundry/Tavern Set-Dressing: carved stone masonry backdrop & pillars, melting
  beeswax candles, leather spell grimoires, glowing alchemy flasks, real Niagara Fire braziers,
  and an ACES Filmic Bloom + Vignette PostProcessVolume (< 1.8 GB VRAM).
"""

from __future__ import annotations

import json
from pathlib import Path

import unreal

RAW_ART_DIR = Path("D:/Workspace/AegisForge/ue5_rift_echoes/RawAssets/TabletopArt")
CARD_CATALOG_PATH = Path("D:/Workspace/AegisForge/ue5_rift_echoes/RawAssets/card_catalog.json")
MAP_PATH = "/Game/RiftTable/Maps/L_RiftTable_Main"
TEX_PKG = "/Game/RiftTable/Textures"
MAT_PKG = "/Game/RiftTable/Materials"
MESH_PKG = "/Game/RiftTable/Meshes"


def _subsystems():
    return (
        unreal.get_editor_subsystem(unreal.EditorActorSubsystem),
        unreal.get_editor_subsystem(unreal.EditorAssetSubsystem),
        unreal.get_editor_subsystem(unreal.LevelEditorSubsystem),
    )


def _xf(x=0.0, y=0.0, z=0.0, pitch=0.0, yaw=0.0, roll=0.0):
    return unreal.Transform(
        location=unreal.Vector(float(x), float(y), float(z)),
        rotation=unreal.Rotator(roll=float(roll), pitch=float(pitch), yaw=float(yaw)),
        scale=unreal.Vector(1.0, 1.0, 1.0),
    )


def _opts(mat_id: int = 0) -> unreal.GeometryScriptPrimitiveOptions:
    o = unreal.GeometryScriptPrimitiveOptions()
    o.material_id = int(mat_id)
    return o


def _new_dm() -> unreal.DynamicMesh:
    dm = unreal.DynamicMesh()
    unreal.GeometryScript_Materials.enable_material_i_ds(dm)
    return dm


def _save_dm(asset_sub, dm: unreal.DynamicMesh, asset_path: str, materials: list | None = None):
    if asset_sub.does_asset_exist(asset_path):
        existing = asset_sub.load_asset(asset_path)
        copy_opts = unreal.GeometryScriptCopyMeshToAssetOptions()
        if materials:
            copy_opts.replace_materials = True
            copy_opts.new_materials = list(materials)
        unreal.GeometryScript_AssetUtils.copy_mesh_to_static_mesh(
            dm,
            existing,
            copy_opts,
            unreal.GeometryScriptMeshWriteLOD(),
        )
        sm = existing
    else:
        opts = unreal.GeometryScriptCreateNewStaticMeshAssetOptions()
        opts.enable_recompute_normals = True
        opts.enable_recompute_tangents = True
        opts.enable_collision = True
        opts.enable_nanite = False
        sm, outcome = unreal.GeometryScript_NewAssetUtils.create_new_static_mesh_asset_from_mesh(
            dm, asset_path, opts
        )
        if outcome != unreal.GeometryScriptOutcomePins.SUCCESS or sm is None:
            raise RuntimeError(f"GeometryScript failed: {asset_path}")
        if materials:
            copy_opts = unreal.GeometryScriptCopyMeshToAssetOptions()
            copy_opts.replace_materials = True
            copy_opts.new_materials = list(materials)
            unreal.GeometryScript_AssetUtils.copy_mesh_to_static_mesh(
                dm, sm, copy_opts, unreal.GeometryScriptMeshWriteLOD()
            )
    asset_sub.save_loaded_asset(sm, only_if_is_dirty=False)
    return sm


def import_tabletop_textures() -> dict[str, str]:
    """Import all card art, playmat, Chinese banners, AND PBR Albedo/Normal textures."""
    _, asset_sub, _ = _subsystems()
    asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
    tasks = []
    imported: dict[str, str] = {}
    if not RAW_ART_DIR.is_dir():
        raise FileNotFoundError(f"Missing generated art directory: {RAW_ART_DIR}")

    for png in sorted(RAW_ART_DIR.glob("*.png")):
        name = png.stem
        task = unreal.AssetImportTask()
        task.filename = str(png).replace("\\", "/")
        task.destination_path = TEX_PKG
        task.destination_name = name
        task.replace_existing = True
        task.automated = True
        task.save = True
        tasks.append(task)
        imported[name] = f"{TEX_PKG}/{name}"

    asset_tools.import_asset_tasks(tasks)
    for name, pkg_path in imported.items():
        tex = asset_sub.load_asset(pkg_path)
        if not tex:
            continue
        if name.startswith("UI_"):
            try:
                tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_EDITOR_ICON)
                tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_UI)
            except Exception:
                pass
        elif name.endswith("_Normal"):
            try:
                tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
                tex.set_editor_property("srgb", False)
            except Exception:
                pass
        asset_sub.save_loaded_asset(tex, only_if_is_dirty=False)
    return imported


def ensure_master_textured_material() -> unreal.Material:
    """Create /Game/RiftTable/Materials/M_RiftTextured for 3D Cards & Engraved Playmat."""
    _, asset_sub, _ = _subsystems()
    mat_path = f"{MAT_PKG}/M_RiftTextured"
    if asset_sub.does_asset_exist(mat_path):
        mat = asset_sub.load_asset(mat_path)
        unreal.MaterialEditingLibrary.delete_all_material_expressions(mat)
    else:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        mat = asset_tools.create_asset("M_RiftTextured", MAT_PKG, unreal.Material, unreal.MaterialFactoryNew())

    tex_node = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionTextureSampleParameter2D, -440, -80
    )
    tex_node.set_editor_property("parameter_name", "CardTex")
    default_tex = asset_sub.load_asset(f"{TEX_PKG}/T_CardBack")
    if default_tex:
        tex_node.set_editor_property("texture", default_tex)

    emissive_scalar = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionScalarParameter, -440, 160
    )
    emissive_scalar.set_editor_property("parameter_name", "EmissiveBoost")
    emissive_scalar.set_editor_property("default_value", 0.36)

    mul_node = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionMultiply, -180, 120
    )
    unreal.MaterialEditingLibrary.connect_material_expressions(tex_node, "RGB", mul_node, "A")
    unreal.MaterialEditingLibrary.connect_material_expressions(emissive_scalar, "", mul_node, "B")

    rough_scalar = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionScalarParameter, -220, 280
    )
    rough_scalar.set_editor_property("parameter_name", "Roughness")
    rough_scalar.set_editor_property("default_value", 0.36)

    unreal.MaterialEditingLibrary.connect_material_property(tex_node, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    unreal.MaterialEditingLibrary.connect_material_property(mul_node, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    unreal.MaterialEditingLibrary.connect_material_property(rough_scalar, "", unreal.MaterialProperty.MP_ROUGHNESS)

    mat.set_editor_property("two_sided", True)
    unreal.MaterialEditingLibrary.recompile_material(mat)
    asset_sub.save_loaded_asset(mat, only_if_is_dirty=False)
    return mat


def ensure_master_sprite25d_material() -> unreal.Material:
    """Create /Game/RiftTable/Materials/M_LiaozhaiSprite25D (Masked HD-2.5D Cutout Gongbi Character Shader).

    Uses BLEND_MASKED + Alpha OpacityMask + Soft Self-Illumination Boost so Nano Banana Gongbi ink
    characters have razor-sharp silhouettes, cast real 3D UE5 shadows onto the Bagua altar table,
    and suffer ZERO translucent sorting glitches.
    """
    _, asset_sub, _ = _subsystems()
    mat_path = f"{MAT_PKG}/M_LiaozhaiSprite25D"
    if asset_sub.does_asset_exist(mat_path):
        mat = asset_sub.load_asset(mat_path)
        unreal.MaterialEditingLibrary.delete_all_material_expressions(mat)
    else:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        mat = asset_tools.create_asset("M_LiaozhaiSprite25D", MAT_PKG, unreal.Material, unreal.MaterialFactoryNew())

    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
    mat.set_editor_property("opacity_mask_clip_value", 0.36)
    mat.set_editor_property("two_sided", True)

    tex_node = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionTextureSampleParameter2D, -520, -120
    )
    tex_node.set_editor_property("parameter_name", "SpriteTex")
    def_tex = asset_sub.load_asset(f"{TEX_PKG}/T_CHAR_Hero")
    if def_tex:
        tex_node.set_editor_property("texture", def_tex)

    tint = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionVectorParameter, -520, 120
    )
    tint.set_editor_property("parameter_name", "TintColor")
    tint.set_editor_property("default_value", unreal.LinearColor(1.0, 1.0, 1.0, 1.0))

    mul_base = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionMultiply, -240, -80
    )
    unreal.MaterialEditingLibrary.connect_material_expressions(tex_node, "RGB", mul_base, "A")
    unreal.MaterialEditingLibrary.connect_material_expressions(tint, "RGB", mul_base, "B")

    em_boost = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionScalarParameter, -520, 280
    )
    em_boost.set_editor_property("parameter_name", "EmissiveBoost")
    em_boost.set_editor_property("default_value", 0.58)

    mul_em = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionMultiply, -240, 140
    )
    unreal.MaterialEditingLibrary.connect_material_expressions(mul_base, "", mul_em, "A")
    unreal.MaterialEditingLibrary.connect_material_expressions(em_boost, "", mul_em, "B")

    rough = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionScalarParameter, -240, 320
    )
    rough.set_editor_property("parameter_name", "Roughness")
    rough.set_editor_property("default_value", 0.88)

    unreal.MaterialEditingLibrary.connect_material_property(mul_base, "", unreal.MaterialProperty.MP_BASE_COLOR)
    unreal.MaterialEditingLibrary.connect_material_property(mul_em, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    unreal.MaterialEditingLibrary.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    unreal.MaterialEditingLibrary.connect_material_property(tex_node, "A", unreal.MaterialProperty.MP_OPACITY_MASK)

    unreal.MaterialEditingLibrary.recompile_material(mat)
    asset_sub.save_loaded_asset(mat, only_if_is_dirty=False)
    return mat


def ensure_sprite25d_mi(
    master: unreal.Material,
    mi_name: str,
    tex_asset_path: str,
    emissive_boost: float = 0.62,
) -> unreal.MaterialInstanceConstant:
    _, asset_sub, _ = _subsystems()
    full_path = f"{MAT_PKG}/{mi_name}"
    if asset_sub.does_asset_exist(full_path):
        mi = asset_sub.load_asset(full_path)
    else:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        mi = asset_tools.create_asset(
            mi_name, MAT_PKG, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew()
        )
    unreal.MaterialEditingLibrary.set_material_instance_parent(mi, master)
    tex = asset_sub.load_asset(tex_asset_path)
    if tex:
        unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(mi, "SpriteTex", tex)
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "EmissiveBoost", emissive_boost)
    unreal.MaterialEditingLibrary.update_material_instance(mi)
    asset_sub.save_loaded_asset(mi, only_if_is_dirty=False)
    return mi


def ensure_master_vfx_additive_material() -> unreal.Material:
    """Create /Game/RiftTable/Materials/M_LiaozhaiVFX_Additive (Unlit Additive Luminous VFX Shader).

    Designed for AIGC Nano Banana black-background Bagua Shield & Wu Xing slash/lotus/vine VFX:
    pure black pixels become 100% invisible light addition with zero dark card borders!
    """
    _, asset_sub, _ = _subsystems()
    mat_path = f"{MAT_PKG}/M_LiaozhaiVFX_Additive"
    if asset_sub.does_asset_exist(mat_path):
        mat = asset_sub.load_asset(mat_path)
        unreal.MaterialEditingLibrary.delete_all_material_expressions(mat)
    else:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        mat = asset_tools.create_asset("M_LiaozhaiVFX_Additive", MAT_PKG, unreal.Material, unreal.MaterialFactoryNew())

    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_ADDITIVE)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    mat.set_editor_property("two_sided", True)

    tex_node = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionTextureSampleParameter2D, -520, -100
    )
    tex_node.set_editor_property("parameter_name", "VFXTex")
    def_tex = asset_sub.load_asset(f"{TEX_PKG}/T_VFX_BaguaShield")
    if def_tex:
        tex_node.set_editor_property("texture", def_tex)

    tint = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionVectorParameter, -520, 140
    )
    tint.set_editor_property("parameter_name", "TintColor")
    tint.set_editor_property("default_value", unreal.LinearColor(1.0, 1.0, 1.0, 1.0))

    mul_col = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionMultiply, -260, -40
    )
    unreal.MaterialEditingLibrary.connect_material_expressions(tex_node, "RGB", mul_col, "A")
    unreal.MaterialEditingLibrary.connect_material_expressions(tint, "RGB", mul_col, "B")

    em_boost = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionScalarParameter, -520, 300
    )
    em_boost.set_editor_property("parameter_name", "EmissiveBoost")
    em_boost.set_editor_property("default_value", 1.85)

    mul_em = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionMultiply, -40, 20
    )
    unreal.MaterialEditingLibrary.connect_material_expressions(mul_col, "", mul_em, "A")
    unreal.MaterialEditingLibrary.connect_material_expressions(em_boost, "", mul_em, "B")

    unreal.MaterialEditingLibrary.connect_material_property(mul_em, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    unreal.MaterialEditingLibrary.recompile_material(mat)
    asset_sub.save_loaded_asset(mat, only_if_is_dirty=False)
    return mat


def ensure_vfx_additive_mi(
    master: unreal.Material,
    mi_name: str,
    tex_asset_path: str,
    emissive_boost: float = 1.85,
) -> unreal.MaterialInstanceConstant:
    _, asset_sub, _ = _subsystems()
    full_path = f"{MAT_PKG}/{mi_name}"
    if asset_sub.does_asset_exist(full_path):
        mi = asset_sub.load_asset(full_path)
    else:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        mi = asset_tools.create_asset(
            mi_name, MAT_PKG, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew()
        )
    unreal.MaterialEditingLibrary.set_material_instance_parent(mi, master)
    tex = asset_sub.load_asset(tex_asset_path)
    if tex:
        unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(mi, "VFXTex", tex)
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "EmissiveBoost", emissive_boost)
    unreal.MaterialEditingLibrary.update_material_instance(mi)
    asset_sub.save_loaded_asset(mi, only_if_is_dirty=False)
    return mi


def ensure_master_pbr_material() -> unreal.Material:
    """Create /Game/RiftTable/Materials/M_RiftPBR_Master with Albedo, Normal, Metallic, Roughness & Fresnel Rim."""
    _, asset_sub, _ = _subsystems()
    mat_path = f"{MAT_PKG}/M_RiftPBR_Master"
    if asset_sub.does_asset_exist(mat_path):
        mat = asset_sub.load_asset(mat_path)
        unreal.MaterialEditingLibrary.delete_all_material_expressions(mat)
    else:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        mat = asset_tools.create_asset("M_RiftPBR_Master", MAT_PKG, unreal.Material, unreal.MaterialFactoryNew())

    # BaseTex * TintColor -> BaseColor
    base_tex = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionTextureSampleParameter2D, -520, -240
    )
    base_tex.set_editor_property("parameter_name", "BaseTex")
    def_albedo = asset_sub.load_asset(f"{TEX_PKG}/T_PBR_Brass_Albedo")
    if def_albedo:
        base_tex.set_editor_property("texture", def_albedo)

    tint = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionVectorParameter, -520, -40
    )
    tint.set_editor_property("parameter_name", "TintColor")
    tint.set_editor_property("default_value", unreal.LinearColor(1.0, 1.0, 1.0, 1.0))

    mul_base = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionMultiply, -220, -160
    )
    unreal.MaterialEditingLibrary.connect_material_expressions(base_tex, "RGB", mul_base, "A")
    unreal.MaterialEditingLibrary.connect_material_expressions(tint, "RGB", mul_base, "B")

    # NormalTex -> Normal
    norm_tex = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionTextureSampleParameter2D, -520, 420
    )
    norm_tex.set_editor_property("parameter_name", "NormalTex")
    norm_tex.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
    def_norm = asset_sub.load_asset(f"{TEX_PKG}/T_PBR_Brass_Normal")
    if def_norm:
        norm_tex.set_editor_property("texture", def_norm)

    # Metallic & Roughness scalars
    metal = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionScalarParameter, -260, 40
    )
    metal.set_editor_property("parameter_name", "MetallicVal")
    metal.set_editor_property("default_value", 0.15)

    rough = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionScalarParameter, -260, 140
    )
    rough.set_editor_property("parameter_name", "RoughnessVal")
    rough.set_editor_property("default_value", 0.45)

    # Fresnel * RimColor + EmissiveColor -> Emissive
    fresnel = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionFresnel, -520, 160
    )
    fresnel.set_editor_property("exponent", 3.2)

    rim_col = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionVectorParameter, -520, 260
    )
    rim_col.set_editor_property("parameter_name", "RimColor")
    rim_col.set_editor_property("default_value", unreal.LinearColor(0.0, 0.0, 0.0, 1.0))

    mul_rim = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionMultiply, -280, 240
    )
    unreal.MaterialEditingLibrary.connect_material_expressions(fresnel, "", mul_rim, "A")
    unreal.MaterialEditingLibrary.connect_material_expressions(rim_col, "RGB", mul_rim, "B")

    emissive_col = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionVectorParameter, -280, 340
    )
    emissive_col.set_editor_property("parameter_name", "EmissiveColor")
    emissive_col.set_editor_property("default_value", unreal.LinearColor(0.0, 0.0, 0.0, 1.0))

    add_emissive = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionAdd, -110, 270
    )
    unreal.MaterialEditingLibrary.connect_material_expressions(mul_rim, "", add_emissive, "A")
    unreal.MaterialEditingLibrary.connect_material_expressions(emissive_col, "RGB", add_emissive, "B")

    unreal.MaterialEditingLibrary.connect_material_property(mul_base, "", unreal.MaterialProperty.MP_BASE_COLOR)
    unreal.MaterialEditingLibrary.connect_material_property(metal, "", unreal.MaterialProperty.MP_METALLIC)
    unreal.MaterialEditingLibrary.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    unreal.MaterialEditingLibrary.connect_material_property(add_emissive, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    unreal.MaterialEditingLibrary.connect_material_property(norm_tex, "RGB", unreal.MaterialProperty.MP_NORMAL)

    # Enable SkeletalMesh usage so animated UE 5.9 characters render our PBR & Fresnel shaders cleanly!
    try:
        mat.set_editor_property("used_with_skeletal_mesh", True)
    except Exception:
        pass
    unreal.MaterialEditingLibrary.recompile_material(mat)
    asset_sub.save_loaded_asset(mat, only_if_is_dirty=False)
    return mat


def ensure_textured_mi(
    parent_mat: unreal.Material,
    mi_name: str,
    tex_path: str,
    emissive_boost: float = 0.36,
    roughness: float = 0.36,
) -> unreal.MaterialInstanceConstant:
    _, asset_sub, _ = _subsystems()
    full_path = f"{MAT_PKG}/{mi_name}"
    if asset_sub.does_asset_exist(full_path):
        mi = asset_sub.load_asset(full_path)
    else:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        mi = asset_tools.create_asset(
            mi_name, MAT_PKG, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew()
        )
    unreal.MaterialEditingLibrary.set_material_instance_parent(mi, parent_mat)
    tex = asset_sub.load_asset(tex_path)
    if tex:
        unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(mi, "CardTex", tex)
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "EmissiveBoost", float(emissive_boost))
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "Roughness", float(roughness))
    unreal.MaterialEditingLibrary.update_material_instance(mi)
    asset_sub.save_loaded_asset(mi, only_if_is_dirty=False)
    return mi


def ensure_pbr_mi(
    pbr_master: unreal.Material,
    mi_name: str,
    *,
    albedo_tex: str,
    normal_tex: str,
    tint: list[float],
    metallic: float = 0.1,
    roughness: float = 0.55,
    rim: list[float] | None = None,
    emissive: list[float] | None = None,
) -> unreal.MaterialInstanceConstant:
    _, asset_sub, _ = _subsystems()
    full_path = f"{MAT_PKG}/{mi_name}"
    if asset_sub.does_asset_exist(full_path):
        mi = asset_sub.load_asset(full_path)
    else:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        mi = asset_tools.create_asset(
            mi_name, MAT_PKG, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew()
        )
    unreal.MaterialEditingLibrary.set_material_instance_parent(mi, pbr_master)
    ta = asset_sub.load_asset(albedo_tex)
    tn = asset_sub.load_asset(normal_tex)
    if ta:
        unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(mi, "BaseTex", ta)
    if tn:
        unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(mi, "NormalTex", tn)
    unreal.MaterialEditingLibrary.set_material_instance_vector_parameter_value(
        mi, "TintColor", unreal.LinearColor(*[float(c) for c in tint])
    )
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "MetallicVal", float(metallic))
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "RoughnessVal", float(roughness))
    r_col = rim or [0.0, 0.0, 0.0, 1.0]
    e_col = emissive or [0.0, 0.0, 0.0, 1.0]
    unreal.MaterialEditingLibrary.set_material_instance_vector_parameter_value(
        mi, "RimColor", unreal.LinearColor(*[float(c) for c in r_col])
    )
    unreal.MaterialEditingLibrary.set_material_instance_vector_parameter_value(
        mi, "EmissiveColor", unreal.LinearColor(*[float(c) for c in e_col])
    )
    unreal.MaterialEditingLibrary.update_material_instance(mi)
    asset_sub.save_loaded_asset(mi, only_if_is_dirty=False)
    return mi


def build_pbr_materials(pbr_master: unreal.Material) -> dict[str, unreal.MaterialInstanceConstant]:
    """Create the complete curated Copper-Kettle & Painted Brass PBR MaterialInstance library."""
    wood_a, wood_n = f"{TEX_PKG}/T_PBR_Wood_Albedo", f"{TEX_PKG}/T_PBR_Wood_Normal"
    brass_a, brass_n = f"{TEX_PKG}/T_PBR_Brass_Albedo", f"{TEX_PKG}/T_PBR_Brass_Normal"
    stone_a, stone_n = f"{TEX_PKG}/T_PBR_Stone_Albedo", f"{TEX_PKG}/T_PBR_Stone_Normal"
    cloth_a, cloth_n = f"{TEX_PKG}/T_PBR_Cloth_Albedo", f"{TEX_PKG}/T_PBR_Cloth_Normal"

    mats = {
        "WALNUT": ensure_pbr_mi(
            pbr_master, "MI_WalnutTable", albedo_tex=wood_a, normal_tex=wood_n,
            tint=[0.86, 0.72, 0.60, 1.0], metallic=0.04, roughness=0.56,
            rim=[0.14, 0.09, 0.04, 1.0],
        ),
        "BRASS": ensure_pbr_mi(
            pbr_master, "MI_BurnishedBrass", albedo_tex=brass_a, normal_tex=brass_n,
            tint=[1.0, 0.90, 0.68, 1.0], metallic=0.92, roughness=0.24,
            rim=[0.35, 0.24, 0.08, 1.0],
        ),
        "DARK_IRON": ensure_pbr_mi(
            pbr_master, "MI_EnemyIron", albedo_tex=brass_a, normal_tex=brass_n,
            tint=[0.24, 0.23, 0.26, 1.0], metallic=0.88, roughness=0.34,
            rim=[0.28, 0.14, 0.10, 1.0],
        ),
        "STONE": ensure_pbr_mi(
            pbr_master, "MI_TavernStone", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.74, 0.78, 0.86, 1.0], metallic=0.02, roughness=0.82,
        ),
        "HERO_CLOAK": ensure_pbr_mi(
            pbr_master, "MI_HeroIvoryBrass", albedo_tex=cloth_a, normal_tex=cloth_n,
            tint=[0.22, 0.34, 0.48, 1.0], metallic=0.05, roughness=0.76,
            rim=[0.70, 0.56, 0.24, 1.0],
        ),
        "CULTIST_ROBE": ensure_pbr_mi(
            pbr_master, "MI_EnemyCrimson", albedo_tex=cloth_a, normal_tex=cloth_n,
            tint=[0.54, 0.10, 0.10, 1.0], metallic=0.05, roughness=0.78,
            rim=[0.78, 0.18, 0.08, 1.0],
        ),
        "BOSS_ARMOR": ensure_pbr_mi(
            pbr_master, "MI_EnemyBossMolten", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.20, 0.16, 0.16, 1.0], metallic=0.82, roughness=0.32,
            rim=[1.20, 0.34, 0.06, 1.0],
        ),
        "FROST_TINT": ensure_pbr_mi(
            pbr_master, "MI_EnemyFrostTint", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.42, 0.84, 1.0, 1.0], metallic=0.18, roughness=0.22,
            rim=[0.45, 0.92, 1.25, 1.0], emissive=[0.12, 0.36, 0.52, 1.0],
        ),
        "BURN_TINT": ensure_pbr_mi(
            pbr_master, "MI_EnemyBurnTint", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.82, 0.26, 0.10, 1.0], metallic=0.12, roughness=0.45,
            rim=[1.4, 0.52, 0.12, 1.0], emissive=[0.55, 0.16, 0.03, 1.0],
        ),
        "GLOW_AMBER": ensure_pbr_mi(
            pbr_master, "MI_GlowAmber", albedo_tex=brass_a, normal_tex=brass_n,
            tint=[1.0, 0.82, 0.40, 1.0], metallic=0.0, roughness=0.15,
            emissive=[5.2, 2.8, 0.65, 1.0],
        ),
        "GLOW_MOLTEN": ensure_pbr_mi(
            pbr_master, "MI_GlowMolten", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[1.0, 0.38, 0.10, 1.0], metallic=0.0, roughness=0.15,
            emissive=[6.8, 1.6, 0.22, 1.0],
        ),
        "CRYSTAL_ON": ensure_pbr_mi(
            pbr_master, "MI_CrystalOn", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.30, 0.90, 1.0, 1.0], metallic=0.25, roughness=0.08,
            rim=[0.45, 1.15, 1.50, 1.0], emissive=[0.85, 2.8, 3.8, 1.0],
        ),
        "CRYSTAL_OFF": ensure_pbr_mi(
            pbr_master, "MI_CrystalOff", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.14, 0.18, 0.24, 1.0], metallic=0.12, roughness=0.68,
        ),
        "WAX": ensure_pbr_mi(
            pbr_master, "MI_Beeswax", albedo_tex=cloth_a, normal_tex=cloth_n,
            tint=[0.95, 0.87, 0.70, 1.0], metallic=0.0, roughness=0.52,
            rim=[0.35, 0.24, 0.10, 1.0],
        ),
        "BOOK_RED": ensure_pbr_mi(
            pbr_master, "MI_BookLeather", albedo_tex=wood_a, normal_tex=wood_n,
            tint=[0.62, 0.18, 0.14, 1.0], metallic=0.05, roughness=0.58,
        ),
        "HERO_PLATE": ensure_pbr_mi(
            pbr_master, "MI_HeroPlate", albedo_tex=brass_a, normal_tex=brass_n,
            tint=[0.62, 0.74, 0.90, 1.0], metallic=0.90, roughness=0.20,
            rim=[0.85, 0.72, 0.32, 1.0],
        ),
        "FORGE_STEEL": ensure_pbr_mi(
            pbr_master, "MI_ForgeSteel", albedo_tex=brass_a, normal_tex=brass_n,
            tint=[0.74, 0.86, 1.0, 1.0], metallic=0.96, roughness=0.14,
            rim=[0.45, 0.90, 1.40, 1.0], emissive=[0.22, 0.85, 1.80, 1.0],
        ),
        "FORGE_MITHRIL": ensure_pbr_mi(
            pbr_master, "MI_ForgeMithril", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.78, 0.42, 1.0, 1.0], metallic=0.92, roughness=0.10,
            rim=[1.20, 0.55, 2.20, 1.0], emissive=[1.60, 0.45, 3.80, 1.0],
        ),
        "FORGE_DIVINE": ensure_pbr_mi(
            pbr_master, "MI_ForgeDivine", albedo_tex=brass_a, normal_tex=brass_n,
            tint=[1.0, 0.92, 0.58, 1.0], metallic=0.98, roughness=0.08,
            rim=[2.20, 1.65, 0.45, 1.0], emissive=[4.80, 3.20, 0.85, 1.0],
        ),
        "JADE_WOOD": ensure_pbr_mi(
            pbr_master, "MI_JadeWood", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.20, 0.72, 0.44, 1.0], metallic=0.18, roughness=0.18,
            rim=[0.35, 1.25, 0.65, 1.0], emissive=[0.18, 0.95, 0.45, 1.0],
        ),
        # Oriental Traditional 60/30/10 High-Craft Guofeng PBR Palette (月白/石青/明光赤金/商周古铜/玄墨)
        "MOON_WHITE": ensure_pbr_mi(
            pbr_master, "MI_MoonWhiteSilk", albedo_tex=cloth_a, normal_tex=cloth_n,
            tint=[0.86, 0.88, 0.84, 1.0], metallic=0.04, roughness=0.62,
            rim=[0.65, 0.72, 0.78, 1.0],
        ),
        "INK_BLUE": ensure_pbr_mi(
            pbr_master, "MI_InkBlueRobe", albedo_tex=cloth_a, normal_tex=cloth_n,
            tint=[0.11, 0.19, 0.28, 1.0], metallic=0.06, roughness=0.68,
            rim=[0.38, 0.56, 0.76, 1.0],
        ),
        "MIRROR_GOLD": ensure_pbr_mi(
            pbr_master, "MI_MirrorGold", albedo_tex=brass_a, normal_tex=brass_n,
            tint=[1.0, 0.84, 0.42, 1.0], metallic=1.0, roughness=0.14,
            rim=[0.95, 0.72, 0.24, 1.0],
        ),
        "ANCIENT_BRONZE": ensure_pbr_mi(
            pbr_master, "MI_AncientBronze", albedo_tex=brass_a, normal_tex=brass_n,
            tint=[0.32, 0.36, 0.28, 1.0], metallic=0.86, roughness=0.38,
            rim=[0.46, 0.52, 0.34, 1.0],
        ),
        "INK_BLACK": ensure_pbr_mi(
            pbr_master, "MI_GuofengInkBlack", albedo_tex=cloth_a, normal_tex=cloth_n,
            tint=[0.10, 0.10, 0.12, 1.0], metallic=0.08, roughness=0.64,
            rim=[0.52, 0.22, 0.14, 1.0],
        ),
        # Pu Songling Liaozhai Zhiyi (聊斋志异) Supernatural PBR Materials
        "GHOST_GREEN": ensure_pbr_mi(
            pbr_master, "MI_LiaozhaiGhostGreen", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.18, 0.56, 0.36, 1.0], metallic=0.10, roughness=0.42,
            rim=[0.30, 1.40, 0.85, 1.0], emissive=[0.06, 0.32, 0.18, 1.0],
        ),
        "PAPER_PALE": ensure_pbr_mi(
            pbr_master, "MI_LiaozhaiPaperPale", albedo_tex=cloth_a, normal_tex=cloth_n,
            tint=[0.88, 0.85, 0.78, 1.0], metallic=0.02, roughness=0.72,
            rim=[0.78, 0.24, 0.22, 1.0],
        ),
        "TALISMAN_YELLOW": ensure_pbr_mi(
            pbr_master, "MI_TalismanYellow", albedo_tex=cloth_a, normal_tex=cloth_n,
            tint=[1.0, 0.80, 0.16, 1.0], metallic=0.0, roughness=0.40,
            emissive=[2.6, 1.6, 0.18, 1.0],
        ),
        "GHOST_FLAME": ensure_pbr_mi(
            pbr_master, "MI_GhostFlameTeal", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.22, 0.96, 0.72, 1.0], metallic=0.0, roughness=0.12,
            emissive=[0.85, 4.4, 2.8, 1.0],
        ),
    }
    return mats


def build_tabletop_meshes(mats: dict[str, unreal.MaterialInstanceConstant]) -> dict[str, unreal.StaticMesh]:
    """Generate high-craft multi-material 3D sculpted meshes via UE 5.9 GeometryScripting."""
    _, asset_sub, _ = _subsystems()
    meshes: dict[str, unreal.StaticMesh] = {}

    # 1. Carved Walnut Tabletop Frame (append_box pivot is bottom face -> slab top at z=-4 so Playmat z=0.5 sits cleanly on top!)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(0, 0, -90), 1480.0, 1080.0, 86.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(0, -505, -8), 1480.0, 74.0, 26.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(0, 505, -8), 1480.0, 74.0, 26.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(-705, 0, -8), 74.0, 960.0, 26.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(705, 0, -8), 74.0, 960.0, 26.0)
    # Brass corner clasps & rivets (mat 1)
    for cx in (-705.0, 705.0):
        for cy in (-505.0, 505.0):
            unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(cx, cy, -6), 118.0, 118.0, 30.0)
            unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(1), _xf(cx, cy, 26), 12.0, 8, 10)
    meshes["TABLE_FRAME"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_TableFrame", [mats["WALNUT"], mats["BRASS"]])

    # 2. Tavern Masonry Backdrop Wall + Twin Fluted Columns (mat 0=Stone, mat 1=Brass Sconce)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(0, 0, 260), 2800.0, 80.0, 960.0)
    for px in (-680.0, 0.0, 680.0):
        unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(px, 50, 260), 150.0, 110.0, 960.0)
        unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(px, 95, 290), 174.0, 24.0, 22.0)
    meshes["BACKDROP_WALL"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_BackdropWall", [mats["STONE"], mats["BRASS"]])

    # 3. Brass Brazier Bowl (mat 0=Dark Iron stand, mat 1=Hammered Brass bowl, mat 2=Glowing Ember bed)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 0), 62.0, 22.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 22), 34.0, 56.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(1), _xf(0, 0, 76), 78.0, 46.0, 44.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(0, 0, 114), 84.0, 10.0, 16, 1, True)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(0, 0, 112), 46.0, 8, 10)
    meshes["BRAZIER"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_BrassBrazier", [mats["DARK_IRON"], mats["BRASS"], mats["GLOW_MOLTEN"]])

    # 4. Melting Beeswax Candle in Brass Dish (mat 0=Wax, mat 1=Brass Dish, mat 2=Glowing Flame)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(0, 0, 0), 38.0, 8.0, 16, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 8), 20.0, 68.0, 14, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(16, 12, 8), 14.0, 44.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(2), _xf(0, 0, 78), 8.0, 1.0, 24.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(2), _xf(16, 12, 54), 6.0, 1.0, 18.0, 10, 1, True)
    meshes["CANDLE"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_TableCandle", [mats["WAX"], mats["BRASS"], mats["GLOW_AMBER"]])

    # 5. Leather Spell Grimoire Stack (mat 0=Leather, mat 1=Gold Pages & Clasps)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(0, 0, 14), 106.0, 78.0, 26.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(4, 0, 14), 98.0, 70.0, 20.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(-6, 8, 38, yaw=16.0), 92.0, 68.0, 22.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(-2, 8, 38, yaw=16.0), 84.0, 60.0, 16.0)
    meshes["SPELLBOOK"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_SpellBook", [mats["BOOK_RED"], mats["BRASS"]])

    # 6. Glowing Alchemy Potion Flask (mat 0=Brass collar, mat 1=Glowing Potion Core)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(1), _xf(0, 0, 26), 24.0, 12, 14)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 46), 10.0, 22.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 66), 14.0, 6.0, 12, 1, True)
    meshes["POTION"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_AlchemyPotion", [mats["BRASS"], mats["CRYSTAL_ON"]])

    # 7. Clickable 3D Brass Turn Bell (mat 0=Dark Walnut plinth, mat 1=Polished Brass bell, mat 2=Glowing jewel top)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 0), 62.0, 16.0, 18, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(1), _xf(0, 0, 16), 52.0, 24.0, 56.0, 20, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(0, 0, 16), 56.0, 10.0, 20, 1, True)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(0, 0, 78), 14.0, 10, 12)
    meshes["BELL"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_TurnBell", [mats["WALNUT"], mats["BRASS"], mats["GLOW_AMBER"]])

    # 8. Faceted Mana Energy Crystal (mat 0=Crystal)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 0), 22.0, 12.0, 6, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(0), _xf(0, 0, 12), 19.0, 1.5, 58.0, 6, 1, True)
    meshes["CRYSTAL"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_ManaCrystal", [mats["CRYSTAL_ON"]])

    # 9. Pact Forge Anvil (mat 0=Walnut stump, mat 1=Forged Iron/Brass anvil, mat 2=Glowing forge rune)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 0), 48.0, 42.0, 14, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(0, 0, 58), 64.0, 44.0, 32.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(0, 0, 84), 116.0, 54.0, 24.0)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(1), _xf(58, 0, 84, pitch=-90.0), 19.0, 2.0, 46.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(2), _xf(0, 0, 98), 44.0, 18.0, 4.0)
    meshes["ANVIL"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_ForgeAnvil", [mats["WALNUT"], mats["BRASS"], mats["GLOW_AMBER"]])

    # 10. Physical Deck Stack
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(0, 0, 18), 88.0, 128.0, 36.0)
    meshes["DECK"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_DeckStack", [mats["WALNUT"]])

    # 11. Hero Figurine — 3 PBR Material Slots (0=Royal Cloak, 1=Burnished Gold Armor/Helm/Staff, 2=Glowing Lantern & Visor)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(0, 0, 0), 58.0, 16.0, 20, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(0), _xf(0, 0, 16), 46.0, 24.0, 110.0, 16, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(0, 0, 106), 36.0, 88.0, 30.0)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(1), _xf(0, -44, 112), 20.0, 10, 12)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(1), _xf(0, 44, 112), 20.0, 10, 12)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(1), _xf(0, 0, 152), 25.0, 12, 14)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(0, 0, 178), 32.0, 10.0, 22.0)
    # Glowing visor slit + Lantern Staff orb
    unreal.GeometryScript_Primitives.append_box(dm, _opts(2), _xf(22, 0, 154), 8.0, 24.0, 7.0)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(24, 48, 16), 6.0, 186.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(24, 48, 212), 18.0, 10, 12)
    meshes["HERO"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_HeroPawn", [mats["HERO_CLOAK"], mats["BRASS"], mats["GLOW_AMBER"]])

    # 12. Enemy Cultist — 3 PBR Slots (0=Crimson Robe, 1=Brass Mask & Staff, 2=Glowing Ember Eyes & Ritual Orb)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(0, 0, 0), 54.0, 16.0, 16, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(0), _xf(0, 0, 16), 44.0, 20.0, 122.0, 14, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(0, 0, 112), 34.0, 76.0, 22.0)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(0), _xf(0, 0, 154), 24.0, 10, 12)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(0), _xf(0, 0, 170), 26.0, 3.0, 44.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(-20, 0, 152), 10.0, 24.0, 26.0)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(-25, -7, 156), 4.5, 8, 8)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(-25, 7, 156), 4.5, 8, 8)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(-30, -42, 16), 6.0, 188.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(-30, -42, 212), 18.0, 10, 12)
    meshes["ENEMY_CULTIST"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_EnemyCultist", [mats["CULTIST_ROBE"], mats["BRASS"], mats["GLOW_MOLTEN"]])

    # 13. Enemy Clockwork Hound — 3 PBR Slots (0=Forged Gunmetal, 1=Brass Gears & Jaw, 2=Glowing Crimson Eyes)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(0, 0, 0), 54.0, 12.0, 16, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(0, 0, 58), 96.0, 42.0, 38.0)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(0, 0, 78, pitch=90.0), 22.0, 20.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(-54, 0, 76), 38.0, 32.0, 28.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(-68, 0, 66), 24.0, 26.0, 10.0)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(-72, -10, 82), 5.5, 8, 8)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(-72, 10, 82), 5.5, 8, 8)
    for lx in (-30.0, 30.0):
        for ly in (-22.0, 22.0):
            unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(lx, ly, 28), 14.0, 14.0, 44.0)
            unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(1), _xf(lx, ly, 46), 10.0, 8, 8)
    meshes["ENEMY_HOUND"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_EnemyHound", [mats["DARK_IRON"], mats["BRASS"], mats["GLOW_MOLTEN"]])

    # 14. Boss Forge Overseer — 3 PBR Slots (0=Charred Obsidian Plate, 1=Brass Horns & Warhammer, 2=Molten Lava Core & Eyes)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(0, 0, 0), 78.0, 20.0, 20, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 20), 56.0, 148.0, 14, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(0, 0, 148), 66.0, 142.0, 42.0)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(1), _xf(0, -68, 156), 28.0, 10, 12)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(1), _xf(0, 68, 156), 28.0, 10, 12)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(0), _xf(0, 0, 198), 34.0, 12, 14)
    # Molten Furnace Core + Twin Glowing Eyes
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(-52, 0, 118), 22.0, 10, 12)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(-32, -11, 202), 6.5, 8, 8)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(-32, 11, 202), 6.5, 8, 8)
    # Twin Brass Horns + Colossal Warhammer
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(1), _xf(0, -34, 226, roll=-24.0), 14.0, 2.0, 60.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(1), _xf(0, 34, 226, roll=24.0), 14.0, 2.0, 60.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(-44, -66, 20), 9.0, 218.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(-44, -66, 234), 54.0, 102.0, 52.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(2), _xf(-44, -66, 234), 58.0, 22.0, 56.0)
    meshes["ENEMY_BOSS"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_EnemyBoss", [mats["BOSS_ARMOR"], mats["BRASS"], mats["GLOW_MOLTEN"]])

    # 15. RESEARCH-GROUNDED CHINESE GUOFENG (中国古风·唐宋明光甲×汉服仙侠) Full-Body 5-Layer Skeletal Armor & Weapons!
    import math
    rev_opts = unreal.GeometryScriptRevolveOptions()

    # [Hero 1] Eight-Faceted Longquan Han-Jian Sword (八面龙泉汉剑: 玉环剑首 + 如意双翘云纹剑格 + 发光龙泉剑脊)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, -20), 2.5, 28.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, -23, pitch=90.0), rev_opts, 5.2, 1.6, 14, 8)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(0), _xf(0, 0, -35, pitch=180.0), 3.4, 0.8, 14.0, 8, 1, True)
    # Ruyi upturned cloud crossguard + central jade inlay
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(0, 0, 10), 6.2, 30.0, 5.8)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(1), _xf(0, -15, 14, roll=-38.0), 3.8, 1.0, 13.0, 8, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(1), _xf(0, 15, 14, roll=38.0), 3.8, 1.0, 13.0, 8, 1, True)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(0, 0, 12), 4.2, 8, 8)
    # Slender eight-faceted Han-Jian blade + glowing core spine
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(0, 0, 68), 3.2, 10.2, 114.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(2), _xf(0, 0, 66), 4.4, 4.0, 106.0)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(2), _xf(0, 0, 125), 5.6, 0.4, 28.0, 4, 1, True)
    meshes["WPN_HERO_SWORD"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_HeroSword", [mats["BOOK_RED"], mats["MIRROR_GOLD"], mats["CRYSTAL_ON"]])

    # [Hero 2] Hairpin Lotus Crown + Black Topknot + Jade Hairpin + Flowing Moon-White Ribbon Tassels (束发紫金莲冠 + 玉簪 + 双垂丝带)
    dm = _new_dm()
    # Sculpted Ink-Black Hair Cap & High Topknot (玄墨发髻)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(0), _xf(-1, 0, 7), 13.6, 12, 14)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(-1, 0, 17), 7.8, 12.0, 12, 1, True)
    # Mirror-Gold Lotus Hair Crown with Torus Coronet & Petals (镂空紫金莲花冠)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(-1, 0, 18), rev_opts, 10.2, 2.0, 16, 8)
    for deg in range(0, 360, 60):
        rad = math.radians(deg)
        unreal.GeometryScript_Primitives.append_cone(
            dm, _opts(1), _xf(-1 + math.cos(rad) * 9.0, math.sin(rad) * 9.0, 20), 3.6, 0.8, 14.0, 6, 1, True
        )
    # Horizontal Glowing Jade Hairpin (横贯翡翠玉簪)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(2), _xf(-1, -24, 24, roll=90.0), 2.1, 48.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(-1, -25, 24), 4.0, 8, 8)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(-1, 25, 24), 4.0, 8, 8)
    # Flowing Moon-White Silk Crown Ribbons trailing down back
    for dy in (-6.5, 6.5):
        unreal.GeometryScript_Primitives.append_box(dm, _opts(3), _xf(-15, dy, -12, pitch=20.0), 2.2, 4.8, 42.0)
    meshes["ARMOR_HERO_HELM"] = _save_dm(
        asset_sub, dm, f"{MESH_PKG}/SM_HeroHelm", [mats["INK_BLACK"], mats["MIRROR_GOLD"], mats["JADE_WOOD"], mats["MOON_WHITE"]]
    )

    # [Hero 3] Authentic Tang Ming-Guang Cuirass: Twin Mirror Chest Discs + Basin Collar + 3-Tier Scale Pauldrons + Xianxia S-Ribbons + Moon-White/Ink-Blue Cloak!
    dm = _new_dm()
    # Inner Ink-Blue Cross-Collar Hanfu + Outer Cold-Forged Plate Torso (交领内衬 + 胴甲)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(3), _xf(1, 0, 0), 24.5, 34.5, 34.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(3, 0, 2), 23.0, 32.0, 28.0)
    # Torus Basin Neck Collar (环颈明光盆领)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, 20), rev_opts, 13.5, 3.2, 16, 8)
    # TWIN POLISHED CIRCULAR MING-GUANG MIRROR DISCS (史料明光甲核心标志: 左右双圆抛光镜面护心镜!)
    for my in (-8.8, 8.8):
        unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(14.5, my, 7, pitch=90.0), 7.8, 3.2, 16, 1, True)
        unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(15.6, my, 7, pitch=90.0), rev_opts, 7.6, 1.3, 16, 8)
    # Central Glowing Bagua Talisman Buckle connecting twin mirrors
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(16.0, 0, 7), 4.2, 10, 10)
    # 3-TIER LAYERED SCALE PAULDRONS (三层阶梯弧形鱼鳞披膊 + 兽面肩吞)
    for sy in (-21.0, 21.0):
        sgn = 1.0 if sy > 0 else -1.0
        unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(1), _xf(0, sy, 15), 9.5, 10, 12)
        for tier_i, (dz, dy_ex, roll_ang) in enumerate([(12.0, 4.0, 24.0), (5.0, 8.5, 32.0), (-2.0, 12.5, 38.0)]):
            unreal.GeometryScript_Primitives.append_box(
                dm, _opts(0 if tier_i != 0 else 1),
                _xf(0, sy + sgn * dy_ex, dz, roll=sgn * roll_ang), 20.0 - tier_i * 2.0, 11.0, 4.8,
            )
    # XIANXIA FLOATING S-CURVE SILK RIBBONS arching gracefully behind shoulders (御风仙侠飘带!)
    for side in (-1.0, 1.0):
        for seg_i in range(6):
            t = seg_i / 5.0
            rx = -18.0 - math.sin(t * math.pi) * 16.0
            ry = side * (14.0 + math.sin(t * math.pi * 0.9) * 32.0)
            rz = 24.0 - t * 68.0
            unreal.GeometryScript_Primitives.append_box(
                dm, _opts(4), _xf(rx, ry, rz, pitch=18.0, roll=side * (30.0 - t * 48.0)), 2.2, 8.5, 16.0
            )
    # Layered Moon-White & Ink-Blue Flowing Sword Cape with Mirror-Gold Hem
    unreal.GeometryScript_Primitives.append_box(dm, _opts(3), _xf(-16.5, 0, -28, pitch=14.0), 3.6, 42.0, 82.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(4), _xf(-18.2, 0, -24, pitch=14.0), 2.4, 24.0, 74.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(-18.5, 0, -68, pitch=14.0), 4.6, 44.0, 5.5)
    meshes["ARMOR_HERO_CUIRASS"] = _save_dm(
        asset_sub, dm, f"{MESH_PKG}/SM_HeroCuirass",
        [mats["HERO_PLATE"], mats["MIRROR_GOLD"], mats["CRYSTAL_ON"], mats["INK_BLUE"], mats["MOON_WHITE"]],
    )

    # [Hero 4] High-Waisted Jade Diexie Belt + 4-Panel Split Ming-Guang Battle Skirt & Hanfu Lower Robe (蹀躞玉带 + 四瓣明光排裙 + 汉服长裾, pelvis socket!)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, 8), rev_opts, 16.5, 3.6, 18, 8)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(2), _xf(17.5, 0, 8), 3.5, 9.0, 7.5)
    # Front & Back Long Flowing Hanfu Silk Apron Panels + Gold Border Trim
    unreal.GeometryScript_Primitives.append_box(dm, _opts(3), _xf(14.0, 0, -28, pitch=-8.0), 3.2, 22.0, 62.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(14.8, 0, -58, pitch=-8.0), 3.8, 23.0, 4.5)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(3), _xf(-14.0, 0, -30, pitch=10.0), 3.4, 30.0, 66.0)
    # Left & Right Split Layered Lamellar Tassets (左右分瓣明光排裙, follows thighs cleanly!)
    for sy in (-16.5, 16.5):
        sgn = 1.0 if sy > 0 else -1.0
        for row_i in range(3):
            unreal.GeometryScript_Primitives.append_box(
                dm, _opts(0 if row_i < 2 else 1),
                _xf(0, sy + sgn * (row_i * 2.5), -8.0 - row_i * 14.0, roll=sgn * 14.0),
                24.0, 4.5, 13.0,
            )
    # Hanging Jade Waist Pendant (腰间翡翠玉佩)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(2), _xf(16.0, 11.0, -4, pitch=90.0), rev_opts, 4.2, 1.3, 12, 8)
    meshes["ARMOR_HERO_SKIRT"] = _save_dm(
        asset_sub, dm, f"{MESH_PKG}/SM_HeroSkirt",
        [mats["HERO_PLATE"], mats["MIRROR_GOLD"], mats["JADE_WOOD"], mats["MOON_WHITE"]],
    )

    # [Hero 5] Tight Arrow-Sleeve Bracers & Armored Greaves (束袖箭袖护臂 + 鎏金战靴护胫, lowerarm & calf sockets!)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, -10), 6.2, 22.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, 11), rev_opts, 6.4, 1.4, 14, 8)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, -9), rev_opts, 6.4, 1.4, 14, 8)
    meshes["ARMOR_HERO_BRACER"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_HeroBracer", [mats["INK_BLUE"], mats["MIRROR_GOLD"]])

    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, -16), 8.2, 34.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(1), _xf(6.5, 0, 14), 5.6, 10, 10)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, -14), rev_opts, 8.6, 1.8, 14, 8)
    meshes["ARMOR_HERO_GREAVE"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_HeroGreave", [mats["HERO_PLATE"], mats["MIRROR_GOLD"]])

    # [Hero 6] Octagonal Bronze Bagua Mirror Shield (八角八卦玄镜盾, hand_l socket)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 0, pitch=90.0), 33.0, 6.5, 8, 1, True)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(3.5, 0, 0, pitch=90.0), rev_opts, 32.0, 3.2, 8, 8)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(4.5, 0, 0, pitch=90.0), rev_opts, 18.0, 1.8, 8, 8)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(7.0, 0, 0), 10.5, 10, 12)
    meshes["WPN_HERO_SHIELD"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_HeroShield", [mats["INK_BLUE"], mats["MIRROR_GOLD"], mats["GLOW_AMBER"]])

    # [Enemy 0 — 蒲松龄《聊斋志异》画皮恶鬼 / 青面陆判官 / 千年树妖姥姥]
    # 《画皮》“面翠色，齿如锯” + 《陆判》“青面赤须、乌纱判官帽”
    dm = _new_dm()
    # Emerald-green ghost skull + jagged white saw-teeth + glowing eerie eyes
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(0), _xf(0, 0, 7), 14.5, 12, 14)
    # Judge Lu Winged Black Official Hat (乌纱双翅判官帽)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(3), _xf(0, 0, 18), 14.2, 14.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(3), _xf(-2, 0, 22), 5.0, 48.0, 6.5)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, 19), rev_opts, 14.5, 1.8, 14, 8)
    # Jagged Saw-Teeth Fangs (齿如锯) & Crimson Beard (赤须)
    for dy in (-6.5, -2.2, 2.2, 6.5):
        unreal.GeometryScript_Primitives.append_cone(dm, _opts(4), _xf(14.5, dy, 1.5, pitch=180.0), 1.8, 0.3, 5.5, 6, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(2), _xf(13.5, 0, -2, pitch=170.0), 7.5, 1.2, 20.0, 8, 1, True)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(13.8, -5.5, 9), 3.2, 8, 8)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(13.8, 5.5, 9), 3.2, 8, 8)
    meshes["ARMOR_CULTIST_HOOD"] = _save_dm(
        asset_sub, dm, f"{MESH_PKG}/SM_CultistHood",
        [mats["GHOST_GREEN"], mats["MIRROR_GOLD"], mats["GLOW_MOLTEN"], mats["INK_BLACK"], mats["PAPER_PALE"]],
    )

    # 《画皮》Painted-Skin Scroll draped over shoulders + Floating Ghost-Flame Book of Life & Death Wheel (画皮残卷 + 幽冥鬼火生死簿光轮)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(1, 0, 2), 25.0, 44.0, 30.0)
    # Draped Pale Painted-Skin Scroll across back/shoulders (披挂惨白画皮卷)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(4), _xf(-15.5, 0, -10, pitch=14.0), 3.0, 36.0, 62.0)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(-17.0, -20.0, 20, roll=90.0), 2.4, 40.0, 8, 1, True)
    # Dual-Ring Ghost-Flame Halo Wheel (幽冥鬼火光轮)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(2), _xf(-24.0, 0, 22, pitch=90.0), rev_opts, 35.0, 2.6, 8, 8)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(-24.0, 0, 22, pitch=90.0), rev_opts, 22.0, 2.0, 8, 8)
    # Floating Yellow Talisman Strips around wheel
    for deg in (0, 90, 180, 270):
        rad = math.radians(deg)
        unreal.GeometryScript_Primitives.append_box(
            dm, _opts(3), _xf(-24.0, math.cos(rad) * 35.0, 22.0 + math.sin(rad) * 35.0), 2.0, 6.0, 16.0
        )
    meshes["ARMOR_CULTIST_MANTLE"] = _save_dm(
        asset_sub, dm, f"{MESH_PKG}/SM_CultistMantle",
        [mats["GHOST_GREEN"], mats["MIRROR_GOLD"], mats["GHOST_FLAME"], mats["TALISMAN_YELLOW"], mats["PAPER_PALE"]],
    )

    # Judge Lu / Painted Skin Wide-Sleeve Green-Black Ghost Robe Skirt (大袖阴司长袍下摆 + 垂挂镇魂黄符)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, 8), rev_opts, 17.0, 3.2, 16, 8)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(0), _xf(0, 0, -68), 33.0, 17.5, 76.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(2), _xf(20.5, 0, -26, pitch=-12.0), 3.0, 14.0, 62.0)
    meshes["ARMOR_CULTIST_ROBE"] = _save_dm(
        asset_sub, dm, f"{MESH_PKG}/SM_CultistRobe", [mats["GHOST_GREEN"], mats["MIRROR_GOLD"], mats["TALISMAN_YELLOW"]]
    )

    # 《画皮》Painted-Skin Giant Cinnabar Brush / 《陆判》Judge's Vermilion Brush (巨型朱砂画皮彩笔 / 判官笔!)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, -56), 3.4, 164.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(0, 0, 102), 8.2, 14.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, 108), rev_opts, 8.6, 2.0, 14, 8)
    # Tapered Glowing Cinnabar-Red Ink Brush Tip (蘸血朱砂大笔锋)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(2), _xf(0, 0, 114), 8.8, 0.8, 34.0, 12, 1, True)
    meshes["WPN_CULTIST_STAFF"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_CultistStaff", [mats["INK_BLACK"], mats["MIRROR_GOLD"], mats["GLOW_MOLTEN"]])

    # [Enemy 1 — 蒲松龄《聊斋志异》尸变黄符僵尸 / 阴司纸人卒 / 夜叉卒 / 水鬼王六郎]
    # Qing Official Hat with Crimson Plume + Paper-Pale Face + HANGING YELLOW JIANGSHI TALISMAN (清代顶戴官帽 + 惨白鬼面 + 额前发光镇尸黄符!)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(3), _xf(0, 0, 6), 13.6, 12, 12)
    # Qing Mandarin Official Hat (圆檐红缨顶戴官帽)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 17), 21.0, 4.5, 16, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(0), _xf(0, 0, 21), 15.0, 6.0, 14.0, 14, 1, True)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(1), _xf(0, 0, 36), 4.6, 10, 10)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(4), _xf(0, 0, 22), 14.5, 5.5, 12.0, 12, 1, True)
    # ICONIC HANGING GLOWING YELLOW JIANGSHI TALISMAN over forehead (额前垂挂发光镇尸黄符!)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(2), _xf(17.5, 0, 11, pitch=8.0), 1.8, 8.5, 26.0)
    meshes["ARMOR_GUARD_HELM"] = _save_dm(
        asset_sub, dm, f"{MESH_PKG}/SM_GuardHelm",
        [mats["INK_BLACK"], mats["MIRROR_GOLD"], mats["TALISMAN_YELLOW"], mats["PAPER_PALE"], mats["CULTIST_ROBE"]],
    )

    # Qing Mandarin Official Court Robe Chest + Golden Rank Square Badge + Prayer Beads (清代玄墨补子朝服 + 朝珠!)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(2, 0, 2), 27.0, 39.0, 36.0)
    # Golden Mandarin Rank Square Badge (胸前鎏金补子方纹)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(16.0, 0, 5), 2.5, 19.0, 19.0)
    # Torus Official Court Necklace Beads (朝珠圆环)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(10.0, 0, 14, pitch=52.0), rev_opts, 14.0, 2.2, 16, 8)
    for sy in (-24.0, 24.0):
        unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(0, sy, 12), 20.0, 12.0, 18.0)
    meshes["ARMOR_GUARD_PLATE"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_GuardPlate", [mats["INK_BLUE"], mats["MIRROR_GOLD"]])

    # Qing Mandarin 4-Split Long Court Robe Skirt (清代四开衩玄青朝服下摆)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, 8), rev_opts, 17.5, 3.4, 16, 8)
    for ang_deg in (0, 90, 180, 270):
        rad = math.radians(ang_deg)
        unreal.GeometryScript_Primitives.append_box(
            dm, _opts(0),
            _xf(math.cos(rad) * 16.5, math.sin(rad) * 16.5, -26.0, yaw=ang_deg),
            4.5, 25.0, 58.0,
        )
    meshes["ARMOR_GUARD_SKIRT"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_GuardSkirt", [mats["INK_BLUE"], mats["MIRROR_GOLD"]])

    # Underworld Soul-Hook Halberd / Funeral Soul Banner (阴司勾魂戟 / 招魂幡杆)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, -52), 3.2, 176.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(0, 18, 98, roll=18.0), 4.5, 30.0, 32.0)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(2), _xf(0, -18, 86), 2.5, 16.0, 48.0)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(1), _xf(0, 0, 118), 6.0, 0.5, 38.0, 4, 1, True)
    meshes["WPN_GUARD_AXE"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_GuardAxe", [mats["ANCIENT_BRONZE"], mats["MIRROR_GOLD"], mats["TALISMAN_YELLOW"]])

    # Exorcism Copper-Coin Gong Shield (阴司镇煞铜钱圆锣盾)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 0, pitch=90.0), 28.0, 6.5, 16, 1, True)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(3.2, 0, 0, pitch=90.0), rev_opts, 27.0, 2.8, 16, 8)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(4.8, 0, 0), 3.0, 11.0, 11.0)
    meshes["WPN_GUARD_SHIELD"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_GuardShield", [mats["ANCIENT_BRONZE"], mats["MIRROR_GOLD"]])

    # [Enemy 2 — 蒲松龄《聊斋志异·聂小倩》终局大 BOSS：黑山老妖!]
    # Black Mountain Demon Soul-Crushing Giant Hammer with Ghost-Flame Core (黑山镇魂玄铁鬼头巨锤)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(0, 0, -58), 5.0, 178.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 108, roll=90.0), 27.0, 70.0, 8, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(2), _xf(0, 0, 108, roll=90.0), 29.5, 18.0, 8, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(1), _xf(0, 0, 136), 9.0, 1.2, 26.0, 6, 1, True)
    meshes["WPN_BOSS_HAMMER"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_BossHammer", [mats["BOSS_ARMOR"], mats["MIRROR_GOLD"], mats["GHOST_FLAME"]])

    # Black Mountain Demon Obsidian Soul-Furnace Armor + FOUR UNDERWORLD SOUL-SUMMONING PENNANTS (黑山老妖玄岩魔铠 + 幽绿万魂炉心 + 背后四面幽冥招魂黑金幡旗!!)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(3, 0, 2), 34.0, 48.0, 40.0)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, 24), rev_opts, 18.0, 4.2, 16, 8)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(21, 0, 6, pitch=90.0), rev_opts, 14.5, 3.0, 8, 8)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(22.5, 0, 6), 11.5, 10, 12)
    # Pale Skull/Bone Shoulder Spikes (双肩白骨鬼角吞肩兽)
    for sy in (-32.0, 32.0):
        unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(4), _xf(0, sy, 16), 16.5, 10, 12)
        unreal.GeometryScript_Primitives.append_cone(dm, _opts(0), _xf(0, sy * 1.22, 28, roll=(36.0 if sy > 0 else -36.0)), 7.5, 1.0, 30.0, 8, 1, True)
    # FOUR ICONIC UNDERWORLD SOUL-SUMMONING BANNERS (四面幽冥招魂黑金幡旗 + 顶挂发光镇魂符!)
    for fy, froll in [(-32.0, -34.0), (-12.0, -14.0), (12.0, 14.0), (32.0, 34.0)]:
        unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(-18.0, fy, 12.0, roll=froll, pitch=-16.0), 2.4, 84.0, 8, 1, True)
        unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(-24.0, fy * 1.45, 60.0, roll=froll, pitch=-16.0), 3.0, 21.0, 40.0)
        unreal.GeometryScript_Primitives.append_box(dm, _opts(3), _xf(-25.8, fy * 1.45, 60.0, roll=froll, pitch=-16.0), 1.8, 7.5, 28.0)
        unreal.GeometryScript_Primitives.append_box(dm, _opts(1), _xf(-24.0, fy * 1.45, 80.0, roll=froll, pitch=-16.0), 4.0, 23.0, 4.0)
    meshes["ARMOR_BOSS_FURNACE"] = _save_dm(
        asset_sub, dm, f"{MESH_PKG}/SM_BossFurnace",
        [mats["BOSS_ARMOR"], mats["MIRROR_GOLD"], mats["GHOST_FLAME"], mats["TALISMAN_YELLOW"], mats["PAPER_PALE"]],
    )

    # Black Mountain Demon Obsidian Six-Panel Battle Skirt + Ghost-Flame Belly Core (黑山玄岩六瓣战裙 + 鬼火腹吞)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, 8), rev_opts, 21.0, 4.5, 16, 8)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(21.5, 0, 8), 8.5, 10, 10)
    for ang_deg in (0, 60, 120, 180, 240, 300):
        rad = math.radians(ang_deg)
        unreal.GeometryScript_Primitives.append_box(
            dm, _opts(0 if ang_deg % 120 == 0 else 3),
            _xf(math.cos(rad) * 20.5, math.sin(rad) * 20.5, -26.0, yaw=ang_deg),
            5.5, 21.0, 56.0,
        )
    meshes["ARMOR_BOSS_SKIRT"] = _save_dm(
        asset_sub, dm, f"{MESH_PKG}/SM_BossSkirt", [mats["BOSS_ARMOR"], mats["MIRROR_GOLD"], mats["GHOST_FLAME"], mats["INK_BLACK"]]
    )

    # Black Mountain Pale Bone Demon Claw Gauntlet (白骨鬼火魔爪)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(0, 0, 0), 16.0, 18.0, 22.0)
    for dy in (-6.0, 0.0, 6.0):
        unreal.GeometryScript_Primitives.append_cone(dm, _opts(2), _xf(10, dy, 12, pitch=75.0), 3.0, 0.5, 24.0, 6, 1, True)
    meshes["WPN_BOSS_CLAW"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_BossClaw", [mats["BOSS_ARMOR"], mats["PAPER_PALE"], mats["GHOST_FLAME"]])

    # Black Mountain Demon Twin-Horned Senluo Crown + Pale Demon Mask + Ghost-Flame Third Eye (黑山森罗双角鬼王冠)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 10), 16.5, 14.0, 8, 1, True)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, 12), rev_opts, 16.8, 2.8, 14, 8)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(0), _xf(0, -16, 22, roll=-36.0), 8.2, 1.0, 46.0, 8, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(0), _xf(0, 16, 22, roll=36.0), 8.2, 1.0, 46.0, 8, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(1), _xf(0, 0, 24), 7.0, 1.5, 26.0, 6, 1, True)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(15.5, 0, 17), 6.2, 8, 8)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(14.8, -5.8, 8), 3.6, 8, 8)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(14.8, 5.8, 8), 3.6, 8, 8)
    meshes["CROWN_BOSS"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_BossCrown", [mats["BOSS_ARMOR"], mats["MIRROR_GOLD"], mats["GHOST_FLAME"]])

    # 15B. Ancient Chinese Crimson Paper Lantern on Carved Timber Pole (兰若寺古风红灯笼)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 0), 18.0, 14.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 14), 5.0, 220.0, 10, 1, True)
    unreal.GeometryScript_Primitives.append_box(dm, _opts(0), _xf(24, 0, 228), 54.0, 7.0, 7.0)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(46, 0, 200), 12.0, 6.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, _opts(2), _xf(46, 0, 174), 24.0, 14, 16)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(46, 0, 146), 12.0, 6.0, 12, 1, True)
    unreal.GeometryScript_Primitives.append_cone(dm, _opts(2), _xf(46, 0, 118), 5.0, 1.0, 28.0, 8, 1, True)
    meshes["LANTERN_CN"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_ChineseLantern", [mats["WALNUT"], mats["MIRROR_GOLD"], mats["GLOW_MOLTEN"]])

    # 15C. Carved Rosewood & Mirror-Gold Octagonal HD-2.5D Character Pedestal (古风紫檀鎏金八角棋座)
    dm = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(0), _xf(0, 0, 0), 76.0, 14.0, 8, 1, True)
    unreal.GeometryScript_Primitives.append_cylinder(dm, _opts(1), _xf(0, 0, 14), 66.0, 5.0, 8, 1, True)
    unreal.GeometryScript_Primitives.append_torus(dm, _opts(1), _xf(0, 0, 15), rev_opts, 72.0, 2.8, 8, 8)
    meshes["SPRITE_PEDESTAL"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_SpritePedestal", [mats["WALNUT"], mats["MIRROR_GOLD"]])

    # Glowing Hero Energy Shield Barrier Ring (rises around Hero when hero_shield > 0!)
    dm = _new_dm()
    for seg in range(12):
        import math
        ang = seg * 30.0
        rad = math.radians(ang)
        unreal.GeometryScript_Primitives.append_box(
            dm, _opts(0), _xf(math.cos(rad) * 86.0, math.sin(rad) * 86.0, 68.0, yaw=ang), 6.0, 34.0, 130.0
        )
    meshes["FX_SHIELD_DOME"] = _save_dm(asset_sub, dm, f"{MESH_PKG}/SM_ShieldDome", [mats["CRYSTAL_ON"]])

    return meshes


def _spawn_sm(actor_sub, mesh, mat, label: str, loc, rot=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0), tags=None):
    actor = actor_sub.spawn_actor_from_class(
        unreal.StaticMeshActor,
        unreal.Vector(*[float(v) for v in loc]),
        unreal.Rotator(roll=float(rot[2]), pitch=float(rot[0]), yaw=float(rot[1])),
    )
    actor.set_actor_label(label)
    actor.set_actor_scale3d(unreal.Vector(*[float(v) for v in scale]))
    smc = actor.static_mesh_component
    smc.set_mobility(unreal.ComponentMobility.MOVABLE)
    smc.set_static_mesh(mesh)
    if mat is not None:
        smc.set_material(0, mat)
    if tags:
        actor.set_editor_property("tags", [unreal.Name(t) for t in tags])
    return actor


KAYKIT_RAW_DIR = Path("D:/Workspace/AegisForge/ue5_rift_echoes/RawAssets/KayKit_Curated")
AUDIO_RAW_DIR = Path("D:/Workspace/AegisForge/ue5_rift_echoes/RawAssets/Audio")
KAYKIT_PKG = "/Game/RiftTable/KayKit"
AUDIO_PKG = "/Game/RiftTable/Audio"


def import_game_sfx() -> dict[str, str]:
    """Import all 9 synthesized 44.1kHz WAV combat SFX into /Game/RiftTable/Audio/."""
    _, asset_sub, _ = _subsystems()
    asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
    imported: dict[str, str] = {}
    if not AUDIO_RAW_DIR.is_dir():
        return imported
    tasks = []
    for wav in sorted(AUDIO_RAW_DIR.glob("*.wav")):
        stem = wav.stem
        t = unreal.AssetImportTask()
        t.filename = str(wav).replace("\\", "/")
        t.destination_path = AUDIO_PKG
        t.destination_name = stem
        t.replace_existing = True
        t.automated = True
        t.save = True
        tasks.append(t)
        imported[stem] = f"{AUDIO_PKG}/{stem}"
    if tasks:
        asset_tools.import_asset_tasks(tasks)
    for stem, pkg in imported.items():
        a = asset_sub.load_asset(pkg)
        if a:
            if stem.startswith("BGM_"):
                try:
                    a.set_editor_property("looping", True)
                except Exception:
                    pass
            asset_sub.save_loaded_asset(a, only_if_is_dirty=False)
    return imported


def import_kaykit_dungeon_models() -> dict[str, unreal.StaticMesh]:
    """Import CC0 KayKit Dungeon Remastered GLB models into /Game/RiftTable/KayKit/."""
    _, asset_sub, _ = _subsystems()
    asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
    if KAYKIT_RAW_DIR.is_dir():
        tasks = []
        for glb in sorted(KAYKIT_RAW_DIR.glob("*.glb")):
            if glb.stat().st_size < 10_000:
                continue
            stem = glb.stem
            # Skip re-importing if already imported
            existing = [
                a for a in asset_sub.list_assets(f"{KAYKIT_PKG}/{stem}", True, False)
                if "/StaticMeshes/" in a
            ] if asset_sub.does_directory_exist(f"{KAYKIT_PKG}/{stem}") else []
            if existing:
                continue
            t = unreal.AssetImportTask()
            t.filename = str(glb).replace("\\", "/")
            t.destination_path = KAYKIT_PKG
            t.destination_name = stem
            t.replace_existing = True
            t.automated = True
            t.save = True
            tasks.append(t)
        if tasks:
            asset_tools.import_asset_tasks(tasks)

    found: dict[str, unreal.StaticMesh] = {}
    if asset_sub.does_directory_exist(KAYKIT_PKG):
        for ap in asset_sub.list_assets(KAYKIT_PKG, True, False):
            if "/StaticMeshes/" not in ap:
                continue
            sm = asset_sub.load_asset(ap)
            if isinstance(sm, unreal.StaticMesh):
                key = ap.split("/StaticMeshes/")[-1].split(".")[0]
                found[key] = sm
    return found


def _spawn_kaykit_prop(
    actor_sub,
    mesh: unreal.StaticMesh,
    label: str,
    loc,
    target_height_cm: float,
    yaw_deg: float = 0.0,
    tags=None,
):
    """Auto-normalize KayKit GLB bounding box to target_height_cm and place flush on Z."""
    bounds = mesh.get_bounding_box()
    raw_h = max(0.01, float(bounds.max.z - bounds.min.z))
    sc = target_height_cm / raw_h
    z_lift = -float(bounds.min.z) * sc
    return _spawn_sm(
        actor_sub,
        mesh,
        None,
        label,
        [float(loc[0]), float(loc[1]), float(loc[2]) + z_lift],
        rot=(0.0, yaw_deg, 0.0),
        scale=(sc, sc, sc),
        tags=tags or ["RiftKayKit"],
    )


def _attach_gear_to_socket(
    actor_sub,
    parent_char: unreal.SkeletalMeshActor,
    mesh: unreal.StaticMesh,
    label: str,
    socket_name: str,
    rel_loc=(0.0, 0.0, 0.0),
    rel_rot=(0.0, 0.0, 0.0),
    rel_scale=(1.0, 1.0, 1.0),
    align_upright: bool = False,
):
    gear = _spawn_sm(actor_sub, mesh, None, label, [0, 0, 0], tags=["RiftGear", label])
    gear.static_mesh_component.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    skc = parent_char.skeletal_mesh_component
    gear.attach_to_component(
        skc,
        unreal.Name(socket_name),
        unreal.AttachmentRule.SNAP_TO_TARGET,
        unreal.AttachmentRule.SNAP_TO_TARGET,
        unreal.AttachmentRule.KEEP_RELATIVE,
        False,
    )
    if align_upright:
        # Compensate UE5 Mannequin bone axes (local +X points up along spine) so Z-up +X-forward armor stands
        # 100% upright (+Z skyward) and faces straight out Mannequin's chest (+Y in component space)!
        bone_xf = skc.get_socket_transform(unreal.Name(socket_name), unreal.RelativeTransformSpace.RTS_COMPONENT)
        bone_inv = bone_xf.rotation.inversed()
        desired_comp_q = unreal.Rotator(
            pitch=float(rel_rot[0]), yaw=90.0 + float(rel_rot[1]), roll=float(rel_rot[2])
        ).quaternion()
        local_q = bone_inv * desired_comp_q
        comp_off = unreal.Vector(float(rel_loc[0]), float(rel_loc[1]), float(rel_loc[2]))
        local_off = bone_inv.rotate_vector(comp_off)
        gear.set_actor_relative_location(local_off, False, False)
        gear.set_actor_relative_rotation(local_q.rotator(), False, False)
    else:
        gear.set_actor_relative_location(unreal.Vector(*[float(v) for v in rel_loc]), False, False)
        gear.set_actor_relative_rotation(
            unreal.Rotator(roll=float(rel_rot[2]), pitch=float(rel_rot[0]), yaw=float(rel_rot[1])), False, False
        )
    gear.set_actor_relative_scale3d(unreal.Vector(*[float(v) for v in rel_scale]))
    return gear


def _spawn_animated_character(
    actor_sub,
    asset_sub,
    skm_path: str,
    idle_anim_path: str,
    mat0,
    mat1,
    label: str,
    loc,
    yaw_deg: float = 0.0,
    scale_uniform: float = 1.32,
    tags=None,
):
    """Spawn a real UE 5.9 SkeletalMeshActor playing looping Idle with custom PBR armor materials."""
    actor = actor_sub.spawn_actor_from_class(
        unreal.SkeletalMeshActor,
        unreal.Vector(*[float(v) for v in loc]),
        unreal.Rotator(roll=0.0, pitch=0.0, yaw=float(yaw_deg)),
    )
    actor.set_actor_label(label)
    actor.set_actor_scale3d(unreal.Vector(scale_uniform, scale_uniform, scale_uniform))
    skc = actor.skeletal_mesh_component
    skc.set_mobility(unreal.ComponentMobility.MOVABLE)
    skm = asset_sub.load_asset(skm_path)
    if skm:
        skc.set_skeletal_mesh_asset(skm)
    if mat0 and skc.get_num_materials() > 0:
        skc.set_material(0, mat0)
    if mat1 and skc.get_num_materials() > 1:
        skc.set_material(1, mat1)
    idle_anim = asset_sub.load_asset(idle_anim_path)
    if idle_anim:
        skc.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
        skc.override_animation_data(idle_anim, True, True, 0.0, 1.0)
    if tags:
        actor.set_editor_property("tags", [unreal.Name(t) for t in tags])
    return actor


def build_rift_table_level(save_level: bool = True) -> dict[str, object]:
    """Build & save /Game/RiftTable/Maps/L_RiftTable_Main with CC0 KayKit Dungeon 3D models & Animated UE 5.9 Characters."""
    actor_sub, asset_sub, level_sub = _subsystems()

    imported_tex = import_tabletop_textures()
    imported_sfx = import_game_sfx()
    kaykit = import_kaykit_dungeon_models()
    card_master = ensure_master_textured_material()
    sprite_master = ensure_master_sprite25d_material()
    vfx_master = ensure_master_vfx_additive_material()
    pbr_master = ensure_master_pbr_material()
    mats = build_pbr_materials(pbr_master)

    # Create all 4 Nano Banana AIGC Additive VFX MaterialInstances!
    vfx_mis: dict[str, unreal.MaterialInstanceConstant] = {}
    for vid, boost in [
        ("VFX_BaguaShield", 1.55),
        ("VFX_SlashMetal", 2.25),
        ("VFX_SlashFire", 2.20),
        ("VFX_SlashWoodWater", 2.10),
    ]:
        if asset_sub.does_asset_exist(f"{TEX_PKG}/T_{vid}"):
            vfx_mis[vid] = ensure_vfx_additive_mi(vfx_master, f"MI_{vid}", f"{TEX_PKG}/T_{vid}", boost)

    # Create all 6 HD-2.5D Liaozhai Zhiyi Gongbi Character Sprite MaterialInstances!
    sprite_mis: dict[str, unreal.MaterialInstanceConstant] = {}
    for sid in [
        "CHAR_Hero", "CHAR_PaintedSkin", "CHAR_Jiangshi",
        "CHAR_JudgeLu", "CHAR_TreeDemon", "CHAR_BlackMountainBoss",
    ]:
        if asset_sub.does_asset_exist(f"{TEX_PKG}/T_{sid}"):
            sprite_mis[sid] = ensure_sprite25d_mi(sprite_master, f"MI_{sid}", f"{TEX_PKG}/T_{sid}", 0.64)

    # Textured card, Nano Banana Liaozhai Bagua Playmat & Lanruo Temple Panoramic Backdrop MaterialInstances!
    playmat_tex_path = (
        f"{TEX_PKG}/T_Liaozhai_Playmat"
        if asset_sub.does_asset_exist(f"{TEX_PKG}/T_Liaozhai_Playmat")
        else f"{TEX_PKG}/T_TablePlaymat"
    )
    mi_playmat = ensure_textured_mi(card_master, "MI_TablePlaymat", playmat_tex_path, 0.24, 0.48)
    mi_liaozhai_bg = (
        ensure_textured_mi(card_master, "MI_LiaozhaiBackdrop", f"{TEX_PKG}/T_Liaozhai_Backdrop", 0.92, 0.96)
        if asset_sub.does_asset_exist(f"{TEX_PKG}/T_Liaozhai_Backdrop")
        else None
    )
    mi_card_back = ensure_textured_mi(card_master, "MI_CardBack", f"{TEX_PKG}/T_CardBack", 0.28, 0.32)
    catalog = json.loads(CARD_CATALOG_PATH.read_text(encoding="utf-8"))
    for card in catalog:
        cid = card["card_id"]
        ensure_textured_mi(card_master, f"MI_{cid}", f"{TEX_PKG}/T_{cid}", 0.44, 0.28)

    meshes = build_tabletop_meshes(mats)
    plane_mesh = asset_sub.load_asset("/Engine/BasicShapes/Plane")

    level_sub.new_level(MAP_PATH)

    # Purge ALL default lights/sky/floor actors from new_level() so we NEVER get double DirectionalLight overexposure!
    for existing in list(actor_sub.get_all_level_actors()):
        cls_name = existing.get_class().get_name()
        if cls_name not in {"WorldSettings", "Brush", "DefaultPhysicsVolume", "GameplayDebuggerCategoryReplicator"}:
            try:
                actor_sub.destroy_actor(existing)
            except Exception:
                pass

    # 1. Carved Rosewood Altar Table + Nano Banana Wu Xing Bagua Playmat + Full-Bleed Lanruo Temple Gongbi Ink Backdrop!
    _spawn_sm(actor_sub, meshes["TABLE_FRAME"], None, "TABLE_WalnutFrame", [0, 0, 0], tags=["RiftTable"])
    _spawn_sm(
        actor_sub, plane_mesh, mi_playmat, "TABLE_Playmat", [0, 0, 1.0],
        rot=(0.0, 0.0, 0.0), scale=(13.8, 9.5, 1.0), tags=["RiftTable", "Playmat"],
    )
    if mi_liaozhai_bg is not None:
        # 16:9 panoramic Nano Banana Lanruo Temple Gongbi ink-wash backdrop facing camera at (0, 960, 820) with roll=+76°
        _spawn_sm(
            actor_sub, plane_mesh, mi_liaozhai_bg, "BG_LiaozhaiLanruoTemple", [0, -1180, 440],
            rot=(0.0, 0.0, 76.0), scale=(33.6, 18.9, 1.0), tags=["RiftEnv", "LiaozhaiBackdrop"],
        )
    else:
        _spawn_sm(actor_sub, meshes["BACKDROP_WALL"], None, "ENV_TavernStoneWall", [0, -860, -80], tags=["RiftEnv"])

    # Flanking Ancient Chinese Crimson Paper Lanterns (replaces Western medieval shields/barrels!)
    _spawn_sm(actor_sub, meshes["LANTERN_CN"], None, "PROP_Lantern_NW", [-630, -455, 0], rot=(0.0, -35.0, 0.0), tags=["RiftProp"])
    _spawn_sm(actor_sub, meshes["LANTERN_CN"], None, "PROP_Lantern_NE", [630, -455, 0], rot=(0.0, -145.0, 0.0), tags=["RiftProp"])

    # 3D Glowing Spell Projectile Orb + Expanding Impact Shockwave Ring!
    sphere_mesh = asset_sub.load_asset("/Engine/BasicShapes/Sphere")
    _spawn_sm(
        actor_sub, sphere_mesh, mats["GLOW_AMBER"], "FX_ProjectileOrb", [0, 0, -500],
        scale=(0.68, 0.68, 0.68), tags=["RiftFX"],
    )
    dm_ring = _new_dm()
    unreal.GeometryScript_Primitives.append_cylinder(dm_ring, _opts(0), _xf(0, 0, 0), 58.0, 10.0, 24, 1, True)
    ring_mesh = _save_dm(asset_sub, dm_ring, f"{MESH_PKG}/SM_ShockwaveRing", [mats["GLOW_AMBER"]])
    _spawn_sm(
        actor_sub, ring_mesh, mats["GLOW_AMBER"], "FX_ShockwaveRing", [0, 0, -500],
        scale=(0.5, 0.5, 0.5), tags=["RiftFX"],
    )

    # 2. Twin Brass Braziers neatly tucked in far back corners (never block enemy plaques!)
    niagara_fire = asset_sub.load_asset("/NiagaraToolsets/Templates/NS_Fire")
    for b_label, b_pos in [("PROP_Brazier_NW", [-615, -420, 0]), ("PROP_Brazier_NE", [615, -420, 0])]:
        _spawn_sm(actor_sub, meshes["BRAZIER"], None, b_label, b_pos, scale=(0.82, 0.82, 0.82), tags=["RiftProp"])
        if niagara_fire:
            nf = actor_sub.spawn_actor_from_class(
                unreal.NiagaraActor,
                unreal.Vector(float(b_pos[0]), float(b_pos[1]), 104.0),
                unreal.Rotator(0.0, 0.0, 0.0),
            )
            if nf:
                nf.set_actor_label(f"FX_{b_label}_Fire")
                nf.niagara_component.set_asset(niagara_fire)
                nf.set_actor_scale3d(unreal.Vector(0.68, 0.68, 0.68))

    # NOTE: Removed legacy prototype white mana crystals, glowing floating Wu Xing spheres,
    # Western candles/potions/spellbooks, chunky bell/anvil/deck blocks so the Liaozhai Bagua altar stays 100% clean!

    # 5. HD-2.5D GONGBI INK-WASH LIAOZHAI CHARACTER STANDEES ON CARVED 3D ROSEWOOD PEDESTALS!
    if "CHAR_Hero" in sprite_mis and "CHAR_PaintedSkin" in sprite_mis:
        # Hero HD-2.5D Standee (335cm tall upright facing camera cleanly at Roll=76°, standing on octagonal pedestal!)
        _spawn_sm(actor_sub, meshes["SPRITE_PEDESTAL"], None, "PED_HERO", [-320, 10, 0.5], tags=["RiftHeroPedestal"])
        _spawn_sm(
            actor_sub, plane_mesh, sprite_mis["CHAR_Hero"], "HERO_PAWN", [-320, 10, 182.0],
            rot=(0.0, 0.0, 76.0), scale=(3.40, 3.40, 1.0), tags=["RiftHero", "HD25D"],
        )
        # Floating Spirit Longquan Sword hovering beside Hero's shoulder (visibly evolves & glows on Forge Master [U]/[T]!)
        _spawn_sm(
            actor_sub, meshes["WPN_HERO_SWORD"], None, "GEAR_HeroSword", [-210, -45, 195.0],
            rot=(18.0, 0.0, -24.0), scale=(1.22, 1.22, 1.22), tags=["RiftGear", "GEAR_HeroSword"],
        )

        # Enemy Slot 0 (Painted Skin / Judge Lu / Tree Demon — framed cleanly below top bar!)
        _spawn_sm(actor_sub, meshes["SPRITE_PEDESTAL"], None, "PED_ENEMY_0", [190, -85, 0.5], tags=["RiftEnemyPedestal"])
        _spawn_sm(
            actor_sub, plane_mesh, sprite_mis["CHAR_PaintedSkin"], "ENEMY_SLOT_0", [190, -85, 178.0],
            rot=(0.0, 0.0, 76.0), scale=(3.35, 3.35, 1.0), tags=["RiftEnemy", "ENEMY_SLOT_0", "HD25D"],
        )

        # Enemy Slot 1 (Jiangshi / Paper Officer / Judge Lu — framed cleanly inside right viewport!)
        _spawn_sm(actor_sub, meshes["SPRITE_PEDESTAL"], None, "PED_ENEMY_1", [380, 95, 0.5], tags=["RiftEnemyPedestal"])
        _spawn_sm(
            actor_sub, plane_mesh, sprite_mis.get("CHAR_Jiangshi", sprite_mis["CHAR_PaintedSkin"]),
            "ENEMY_SLOT_1", [380, 95, 172.0],
            rot=(0.0, 0.0, 76.0), scale=(3.20, 3.20, 1.0), tags=["RiftEnemy", "ENEMY_SLOT_1", "HD25D"],
        )

        # Enemy Slot 2 (Towering 430cm Black Mountain Old Demon Boss!)
        _spawn_sm(actor_sub, meshes["SPRITE_PEDESTAL"], None, "PED_ENEMY_2", [215, -75, -520.0], scale=(1.35, 1.35, 1.35), tags=["RiftEnemyPedestal"])
        _spawn_sm(
            actor_sub, plane_mesh, sprite_mis.get("CHAR_BlackMountainBoss", sprite_mis["CHAR_PaintedSkin"]),
            "ENEMY_SLOT_2", [215, -75, -520.0],
            rot=(0.0, 0.0, 76.0), scale=(4.35, 4.35, 1.0), tags=["RiftEnemy", "ENEMY_SLOT_2", "HD25D"],
        )

        # 3D Luminous Nano Banana Bagua Taiji Shield Plane (rises & pulses in front of Hero when hero_shield > 0!)
        shield_actor = _spawn_sm(
            actor_sub,
            plane_mesh if "VFX_BaguaShield" in vfx_mis else meshes["FX_SHIELD_DOME"],
            vfx_mis.get("VFX_BaguaShield", mats["CRYSTAL_ON"]),
            "FX_HeroShieldDome",
            [-320, 48, -500],
            rot=(0.0, 0.0, 76.0),
            scale=(3.95, 3.95, 1.0),
            tags=["RiftFX", "BaguaShieldVFX"],
        )
        shield_actor.static_mesh_component.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)

        # 3D Luminous Nano Banana Combat Impact VFX Plane (bursts over struck enemy with Metal/Fire/WoodWater shader!)
        burst_actor = _spawn_sm(
            actor_sub,
            plane_mesh,
            vfx_mis.get("VFX_SlashMetal", mats["GLOW_AMBER"]),
            "FX_VFXBurstPlane",
            [0, 0, -500],
            rot=(0.0, 0.0, 76.0),
            scale=(3.8, 3.8, 1.0),
            tags=["RiftFX", "CombatBurstVFX"],
        )
        burst_actor.static_mesh_component.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    else:
        _spawn_sm(actor_sub, meshes["HERO"], None, "HERO_PAWN", [-310, 15, 0], rot=(0, 0, 0), tags=["RiftHero"])
        for elabel, emesh, epos in [
            ("ENEMY_SLOT_0", meshes["ENEMY_CULTIST"], [235, -185, 0]),
            ("ENEMY_SLOT_1", meshes["ENEMY_HOUND"], [340, 135, 0]),
            ("ENEMY_SLOT_2", meshes["ENEMY_BOSS"], [270, -80, -500]),
        ]:
            _spawn_sm(actor_sub, emesh, None, elabel, epos, rot=(0, 0, 0), tags=["RiftEnemy", elabel])

    # 6. 7 Physical 3D Hand Cards + 4 Reward/PactForge Cards
    first_mi = asset_sub.load_asset(f"{MAT_PKG}/MI_CARD_EmberSlash") or mi_card_back
    for i in range(7):
        _spawn_sm(
            actor_sub, plane_mesh, first_mi, f"CARD_HAND_{i}",
            [-360 + i * 120, 325, -420], rot=(0.0, 0.0, 48.0), scale=(1.14, 1.68, 1.0),
            tags=["RiftCard", f"HandSlot_{i}"],
        )
    for i in range(4):
        _spawn_sm(
            actor_sub, plane_mesh, mi_card_back, f"CARD_REWARD_{i}",
            [-270 + i * 180, 180, -480], rot=(0.0, 0.0, 48.0), scale=(1.42, 2.10, 1.0),
            tags=["RiftReward", f"RewardSlot_{i}"],
        )

    # 7. Liaozhai Zhiyi Moonlit Lanruo Temple Lighting (Cool Moonlit Indigo + Crimson Lanterns + Eerie Teal Ghost-Fire Rim!)
    key = actor_sub.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 900), unreal.Rotator(0, -52, 42))
    key.set_actor_label("LIGHT_CandleKey")
    key.light_component.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
    key.light_component.set_intensity(1.25)
    key.light_component.set_light_color(unreal.LinearColor(0.76, 0.86, 1.0, 1.0))

    sky = actor_sub.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 960), unreal.Rotator(0, 0, 0))
    sky.set_actor_label("LIGHT_CoolRimSky")
    sky.light_component.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
    sky.light_component.set_intensity(0.36)
    sky.light_component.set_light_color(unreal.LinearColor(0.24, 0.42, 0.56, 1.0))

    fog = actor_sub.spawn_actor_from_class(unreal.ExponentialHeightFog, unreal.Vector(0, 0, -140), unreal.Rotator(0, 0, 0))
    fog.set_actor_label("FOG_TableTwilight")
    fog.component.set_fog_density(0.004)
    fog.component.set_fog_inscattering_color(unreal.LinearColor(0.03, 0.06, 0.09, 1.0))

    for pl_label, pl_pos, pl_col, pl_int, pl_rad in [
        ("LIGHT_Brazier_NW", [-545, -345, 220], [1.0, 0.34, 0.14, 1.0], 15.0, 680.0),
        ("LIGHT_Brazier_NE", [545, -345, 220], [0.22, 0.94, 0.72, 1.0], 13.0, 680.0),
        ("LIGHT_CandlePool_L", [-580, 260, 140], [1.0, 0.62, 0.24, 1.0], 8.5, 480.0),
        ("LIGHT_CandlePool_R", [580, 260, 140], [0.34, 0.92, 0.78, 1.0], 8.5, 480.0),
        ("LIGHT_CenterTable", [0, -20, 380], [0.88, 0.86, 0.78, 1.0], 7.5, 640.0),
        ("FX_ImpactLight", [0, 0, -500], [1.0, 0.50, 0.12, 1.0], 0.0, 560.0),
    ]:
        pt = actor_sub.spawn_actor_from_class(unreal.PointLight, unreal.Vector(*pl_pos), unreal.Rotator(0, 0, 0))
        pt.set_actor_label(pl_label)
        plc = pt.point_light_component
        plc.set_use_inverse_squared_falloff(False)
        plc.set_light_falloff_exponent(2.0)
        plc.set_attenuation_radius(pl_rad)
        plc.set_intensity(pl_int)
        plc.set_light_color(unreal.LinearColor(*pl_col))
        plc.set_cast_shadows(False)

    # ACES Filmic Bloom + Vignette PostProcessVolume (balanced exposure, soft glow, no blown-out whites!)
    ppv = actor_sub.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    if ppv:
        ppv.set_actor_label("PPV_CopperKettleFilmic")
        ppv.set_editor_property("unbound", True)
        settings = ppv.get_editor_property("settings")
        for prop, val in [
            ("override_bloom_intensity", True),
            ("bloom_intensity", 0.30),
            ("override_bloom_threshold", True),
            ("bloom_threshold", 1.35),
            ("override_vignette_intensity", True),
            ("vignette_intensity", 0.42),
            ("override_auto_exposure_bias", True),
            ("auto_exposure_bias", -0.15),
        ]:
            try:
                settings.set_editor_property(prop, val)
            except Exception:
                pass
        ppv.set_editor_property("settings", settings)

    # Full-Viewport Tabletop Camera (NO black letterbox bars! Frames arena cleanly above the card hand!)
    cam = actor_sub.spawn_actor_from_class(
        unreal.CameraActor,
        unreal.Vector(0.0, 960.0, 820.0),
        unreal.Rotator(roll=0.0, pitch=-38.0, yaw=-90.0),
    )
    cam.set_actor_label("CAM_Tabletop_Main")
    cam.camera_component.set_field_of_view(50.0)
    cam.camera_component.set_editor_property("constrain_aspect_ratio", False)

    from aegis_tools.rift_table_game import wire_world_gamemode
    gm_wired = wire_world_gamemode()

    try:
        ue_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
        ue_sub.set_level_viewport_camera_info(cam.get_actor_location(), cam.get_actor_rotation())
    except Exception:
        pass

    saved = level_sub.save_current_level() if save_level else False
    return {
        "map_path": MAP_PATH,
        "textures_imported": len(imported_tex),
        "sfx_imported": len(imported_sfx),
        "kaykit_models": sorted(kaykit.keys()),
        "pbr_materials": len(mats),
        "gamemode_wired": gm_wired,
        "level_saved": saved,
    }
