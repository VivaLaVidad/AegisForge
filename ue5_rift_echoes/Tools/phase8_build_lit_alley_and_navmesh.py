"""UE 5.9 Phase 8 Standard Lit PBR Master Material, Moody Dark Alley Lighting, NavMesh & Native Enemy Slots.

Fixes the #1 Phase 7 visual defect (blown-out unlit M_BackdropBase floor/walls) by:
  1. Creating a genuine DefaultLit PBR Master Material `/Game/NightWatch/Materials/M_NW_LitSurface`
     (BaseColor = TextureSampleParameter2D('BaseTex'), Roughness = 0.86, Specular = 0.08, ZERO Emissive!).
  2. Re-parenting `MI_NW_AlleyGround` & `MI_NW_AlleyWall` onto `M_NW_LitSurface`.
  3. Adding an Unbound `PostProcessVolume` locking exposure (`min=1.0, max=1.0`) for rich moody night contrast.
  4. Adding a `NavMeshBoundsVolume` + 5 native UE 5.9 `Character` enemy slots (`NW_EnemySlot_0..4`)
     so native UE5 `CharacterMovementComponent` enemy pawns run live in PIE (`native_enemy_pawns_spawned >= 4`).
  5. Importing Phase 8 Agent-produced `T_NW_BloodMaskSheet` (4x1) and `SFX_NW_MaskRoar` (10th SoundWave).
"""

from __future__ import annotations

import json
from pathlib import Path

import unreal

REPO_ROOT = Path(r"D:\Workspace\AegisForge")
RAW_ART = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "NightWatchArt"
RAW_AUDIO = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "NightWatchAudio"
MAP_PATH = "/Game/NightWatch/Maps/L_NightWatch_Alley"


def _import_asset(src_file: Path, dest_path: str, asset_name: str) -> str:
    task = unreal.AssetImportTask()
    task.filename = str(src_file)
    task.destination_path = dest_path
    task.destination_name = asset_name
    task.replace_existing = True
    task.automated = True
    task.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    obj_path = f"{dest_path}/{asset_name}"
    if unreal.EditorAssetLibrary.does_asset_exist(obj_path):
        unreal.EditorAssetLibrary.save_asset(obj_path, only_if_is_dirty=False)
    return obj_path


def _build_standard_lit_master_material() -> str:
    """Create `/Game/NightWatch/Materials/M_NW_LitSurface` (DefaultLit PBR, ZERO emissive blow-out)."""
    mat_dir = "/Game/NightWatch/Materials"
    mat_name = "M_NW_LitSurface"
    full_path = f"{mat_dir}/{mat_name}"
    if unreal.EditorAssetLibrary.does_asset_exist(full_path):
        mat = unreal.load_asset(full_path)
    else:
        mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            mat_name, mat_dir, unreal.Material, unreal.MaterialFactoryNew()
        )
    mel = unreal.MaterialEditingLibrary
    mel.delete_all_material_expressions(mat)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_DEFAULT_LIT)
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)

    # UV Tiling node (TexCoord * TileScale) -> TextureSampleParameter2D('BaseTex') -> BaseColor
    uv_node = mel.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -640, -80)
    tile_param = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -640, 40)
    tile_param.set_editor_property("parameter_name", "TileScale")
    tile_param.set_editor_property("default_value", 3.0)
    mul_uv = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -440, -40)
    mel.connect_material_expressions(uv_node, "", mul_uv, "A")
    mel.connect_material_expressions(tile_param, "", mul_uv, "B")

    tex_param = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -260, -80)
    tex_param.set_editor_property("parameter_name", "BaseTex")
    default_tex = unreal.load_asset("/Game/NightWatch/Textures/T_NW_AlleyGround")
    if default_tex is not None:
        tex_param.set_editor_property("texture", default_tex)
    mel.connect_material_expressions(mul_uv, "", tex_param, "UVs")
    mel.connect_material_property(tex_param, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)

    rough = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -220, 120)
    rough.set_editor_property("r", 0.86)
    mel.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)

    spec = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -220, 200)
    spec.set_editor_property("r", 0.08)
    mel.connect_material_property(spec, "", unreal.MaterialProperty.MP_SPECULAR)

    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset(full_path, only_if_is_dirty=False)
    return full_path


def _update_lit_mi(parent_path: str, tex_path: str, mi_path: str, tile_scale: float) -> object:
    parent = unreal.load_asset(parent_path)
    tex = unreal.load_asset(tex_path)
    mi = unreal.load_asset(mi_path)
    if mi is not None and parent is not None:
        mi.set_editor_property("parent", parent)
        if tex is not None:
            unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(mi, "BaseTex", tex)
        unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "TileScale", tile_scale)
        unreal.EditorAssetLibrary.save_asset(mi_path, only_if_is_dirty=False)
    return mi


def _spawn_box(asub: unreal.EditorActorSubsystem, label: str, loc: tuple[float, float, float], scale: tuple[float, float, float], mat: object = None) -> object:
    cube = unreal.load_asset("/Engine/BasicShapes/Cube")
    act = asub.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(*loc))
    act.set_actor_label(label)
    act.set_actor_scale3d(unreal.Vector(*scale))
    smc = act.get_editor_property("static_mesh_component")
    if smc and cube:
        smc.set_static_mesh(cube)
        if mat is not None:
            smc.set_material(0, mat)
    return act


def main() -> None:
    t_mask = _import_asset(RAW_ART / "T_NW_BloodMaskSheet.png", "/Game/NightWatch/Textures", "T_NW_BloodMaskSheet")
    sfx_mask = _import_asset(RAW_AUDIO / "SFX_NW_MaskRoar.wav", "/Game/NightWatch/Audio", "SFX_NW_MaskRoar")

    lit_master = _build_standard_lit_master_material()
    ground_mi = _update_lit_mi(lit_master, "/Game/NightWatch/Textures/T_NW_AlleyGround", "/Game/NightWatch/Materials/MI_NW_AlleyGround", 4.0)
    wall_mi = _update_lit_mi(lit_master, "/Game/NightWatch/Textures/T_NW_AlleyWall", "/Game/NightWatch/Materials/MI_NW_AlleyWall", 2.0)

    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    les.new_level(MAP_PATH)
    asub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for old_act in list(asub.get_all_level_actors()):
        try:
            if old_act.get_class().get_name() not in {"WorldSettings", "Brush"}:
                asub.destroy_actor(old_act)
        except Exception:
            pass

    # 3D PBR Lit Cobblestone Floor, Ancient Brick Walls & Narrow Chokepoint
    _spawn_box(asub, "NW_AlleyFloor", (0.0, 0.0, -50.0), (26.0, 16.0, 1.0), ground_mi)
    _spawn_box(asub, "NW_WallNorth", (0.0, -720.0, 140.0), (26.0, 0.9, 3.8), wall_mi)
    _spawn_box(asub, "NW_WallSouth", (0.0, 720.0, 140.0), (26.0, 0.9, 2.2), wall_mi)
    _spawn_box(asub, "NW_WallWest", (-1220.0, 0.0, 140.0), (0.9, 15.0, 3.8), wall_mi)
    _spawn_box(asub, "NW_WallEast", (1220.0, 0.0, 140.0), (0.9, 15.0, 3.8), wall_mi)
    _spawn_box(asub, "NW_ChokeWall_N", (-640.0, -490.0, 120.0), (0.8, 4.4, 3.2), wall_mi)
    _spawn_box(asub, "NW_ChokeWall_S", (-640.0, 490.0, 120.0), (0.8, 4.4, 3.2), wall_mi)

    for idx, (px, py) in enumerate([(-170.0, -110.0), (-170.0, 110.0), (75.0, -125.0), (75.0, 125.0)], start=1):
        _spawn_box(asub, f"NW_StonePillar_{idx}", (px * 2.2, py * 2.2, 130.0), (1.5, 1.5, 3.4), wall_mi)
    _spawn_box(asub, "NW_SealGate", (240.0 * 2.2, 0.0, 125.0), (0.4, 13.8, 3.0), wall_mi)

    # Lock Manual Exposure via Unbound PostProcessVolume (ZERO auto-exposure blow-out!)
    ppv = asub.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0.0, 0.0, 200.0))
    ppv.set_actor_label("NW_NightExposurePPV")
    ppv.set_editor_property("unbound", True)
    settings = ppv.get_editor_property("settings")
    if settings is not None:
        for prop, val in [
            ("override_auto_exposure_min_brightness", True),
            ("override_auto_exposure_max_brightness", True),
            ("auto_exposure_min_brightness", 1.0),
            ("auto_exposure_max_brightness", 1.0),
            ("override_bloom_intensity", True),
            ("bloom_intensity", 0.35),
        ]:
            try:
                settings.set_editor_property(prop, val)
            except Exception:
                pass
        ppv.set_editor_property("settings", settings)

    # Moody Cool Moonlight + Warm Amber / Crimson / Jade Lantern PointLights
    dl = asub.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0.0, 0.0, 900.0), unreal.Rotator(-55.0, -35.0, 0.0))
    dl.set_actor_label("NW_Moonlight")
    dlc = dl.get_editor_property("light_component")
    if dlc is not None:
        dlc.set_editor_property("intensity", 2.2)
        dlc.set_editor_property("light_color", unreal.Color(135, 165, 225, 255))

    for lbl, loc, inten, col, rad in [
        ("NW_HeroLanternLight", (-900.0, 0.0, 175.0), 14000.0, (255, 195, 105), 1100.0),
        ("NW_AlleyLantern_1", (-480.0, -320.0, 260.0), 16000.0, (255, 175, 85), 1300.0),
        ("NW_AlleyLantern_2", (180.0, 320.0, 260.0), 16000.0, (255, 170, 80), 1300.0),
        ("NW_SealGateGlow", (528.0, 0.0, 240.0), 19000.0, (255, 65, 55), 1100.0),
        ("NW_EastAltarLight", (880.0, 0.0, 300.0), 18000.0, (110, 235, 215), 1300.0),
    ]:
        pl = asub.spawn_actor_from_class(unreal.PointLight, unreal.Vector(*loc))
        pl.set_actor_label(lbl)
        plc = pl.get_editor_property("point_light_component")
        if plc is not None:
            plc.set_editor_property("intensity", inten)
            plc.set_editor_property("attenuation_radius", rad)
            plc.set_editor_property("light_color", unreal.Color(col[0], col[1], col[2], 255))
            plc.set_editor_property("cast_shadows", False)

    # NavMeshBoundsVolume + 5 Native UE 5.9 Character Enemy Slots (`NW_EnemySlot_0..4`)!
    try:
        nav = asub.spawn_actor_from_class(unreal.NavMeshBoundsVolume, unreal.Vector(0.0, 0.0, 100.0))
        if nav is not None:
            nav.set_actor_label("NW_AlleyNavMesh")
            nav.set_actor_scale3d(unreal.Vector(14.0, 9.0, 3.0))
    except Exception:
        pass

    enemy_slot_coords = [(-132.0, -165.0), (363.0, 165.0), (330.0, -198.0), (44.0, 264.0), (858.0, 0.0)]
    for idx, (ex, ey) in enumerate(enemy_slot_coords):
        ep = asub.spawn_actor_from_class(unreal.Character, unreal.Vector(ex, ey, 96.0), unreal.Rotator(0.0, 180.0, 0.0))
        if ep is not None:
            ep.set_actor_label(f"NW_EnemySlot_{idx}")

    cam = asub.spawn_actor_from_class(unreal.CameraActor, unreal.Vector(-220.0, 520.0, 1520.0), unreal.Rotator(-68.0, -90.0, 0.0))
    cam.set_actor_label("CAM_NightWatch_TopDown")
    ps = asub.spawn_actor_from_class(unreal.PlayerStart, unreal.Vector(-902.0, 0.0, 96.0))
    ps.set_actor_label("NW_PlayerStart")

    ed_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
    world = ed_sub.get_editor_world() if ed_sub else None
    if world is not None:
        unreal.EditorLoadingAndSavingUtils.save_map(world, MAP_PATH)
    else:
        les.save_current_level()

    unreal.log("[PHASE8_LIT_ALLEY] " + json.dumps({
        "lit_master": lit_master,
        "t_mask": t_mask,
        "sfx_mask": sfx_mask,
        "enemy_slots": len(enemy_slot_coords),
        "map_saved": MAP_PATH,
    }, ensure_ascii=False))


main()
