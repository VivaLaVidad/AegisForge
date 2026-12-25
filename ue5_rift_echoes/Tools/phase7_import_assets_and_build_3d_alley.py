"""UE 5.9 Headless Importer & Atmospheric 3D NightWatch Alley Builder (Phase 7).

Imports:
  - /Game/NightWatch/Textures/T_NW_PaperPuppetSheet (4x1 Nano Banana Sprite Sheet)
  - /Game/NightWatch/Textures/T_NW_AlleyWall + /Game/NightWatch/Materials/MI_NW_AlleyWall
  - /Game/NightWatch/Audio/SFX_NW_CurseSeal (SoundWave)
And builds a true 3D lit haunted night alley in `/Game/NightWatch/Maps/L_NightWatch_Alley`
rendered directly by UE 5.9 D3D12 (cobblestone floor, ancient brick walls, narrow chokepoints,
4 stone pillars, East Seal Gate, warm amber lantern PointLights, Directional Moonlight, SkyLight,
and angled 3D camera).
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


def _create_mi(tex_path: str, mat_dest: str, mat_name: str, parent_path: str = "/Game/RiftTable/Materials/M_BackdropBase") -> str:
    full_path = f"{mat_dest}/{mat_name}"
    base_mat = unreal.load_asset(parent_path) or unreal.load_asset("/Engine/BasicShapes/BasicShapeMaterial")
    tex = unreal.load_asset(tex_path)
    if unreal.EditorAssetLibrary.does_asset_exist(full_path):
        mi = unreal.load_asset(full_path)
    else:
        mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            mat_name, mat_dest, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew()
        )
    if mi is not None and base_mat is not None:
        mi.set_editor_property("parent", base_mat)
        if tex is not None:
            try:
                unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(mi, "BaseTex", tex)
            except Exception:
                pass
        unreal.EditorAssetLibrary.save_asset(full_path, only_if_is_dirty=False)
    return full_path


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


def _spawn_light(asub: unreal.EditorActorSubsystem, label: str, loc: tuple[float, float, float], intensity: float, color: tuple[float, float, float], radius: float = 1200.0) -> object:
    pl = asub.spawn_actor_from_class(unreal.PointLight, unreal.Vector(*loc))
    pl.set_actor_label(label)
    lc = pl.get_editor_property("point_light_component")
    if lc is not None:
        lc.set_editor_property("intensity", intensity)
        lc.set_editor_property("attenuation_radius", radius)
        lc.set_editor_property("light_color", unreal.Color(int(color[0] * 255), int(color[1] * 255), int(color[2] * 255), 255))
    return pl


def main() -> None:
    t_puppet = _import_asset(RAW_ART / "T_NW_PaperPuppetSheet.png", "/Game/NightWatch/Textures", "T_NW_PaperPuppetSheet")
    t_wall = _import_asset(RAW_ART / "T_NW_AlleyWall.png", "/Game/NightWatch/Textures", "T_NW_AlleyWall")
    mi_wall_path = _create_mi(t_wall, "/Game/NightWatch/Materials", "MI_NW_AlleyWall")
    sfx_curse = _import_asset(RAW_AUDIO / "SFX_NW_CurseSeal.wav", "/Game/NightWatch/Audio", "SFX_NW_CurseSeal")

    ground_mi = unreal.load_asset("/Game/NightWatch/Materials/MI_NW_AlleyGround")
    wall_mi = unreal.load_asset(mi_wall_path)

    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    les.new_level(MAP_PATH)
    asub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    # Remove any template/leftover actors so L_NightWatch_Alley is 100% pure NightWatch 3D Alley!
    for old_act in list(asub.get_all_level_actors()):
        try:
            cls_name = old_act.get_class().get_name()
            if cls_name not in {"WorldSettings", "Brush"}:
                asub.destroy_actor(old_act)
        except Exception:
            pass

    # 3D Cobblestone Alley Floor & Ancient Brick Perimeter Walls
    _spawn_box(asub, "NW_AlleyFloor", (0.0, 0.0, -50.0), (26.0, 16.0, 1.0), ground_mi)
    _spawn_box(asub, "NW_WallNorth", (0.0, -720.0, 140.0), (26.0, 0.9, 3.8), wall_mi)
    _spawn_box(asub, "NW_WallSouth", (0.0, 720.0, 140.0), (26.0, 0.9, 2.2), wall_mi)
    _spawn_box(asub, "NW_WallWest", (-1220.0, 0.0, 140.0), (0.9, 15.0, 3.8), wall_mi)
    _spawn_box(asub, "NW_WallEast", (1220.0, 0.0, 140.0), (0.9, 15.0, 3.8), wall_mi)

    # Narrow Alley Chokepoint Wing Walls (creates West Courtyard -> Central Hall spatial flow!)
    _spawn_box(asub, "NW_ChokeWall_N", (-640.0, -490.0, 120.0), (0.8, 4.4, 3.2), wall_mi)
    _spawn_box(asub, "NW_ChokeWall_S", (-640.0, 490.0, 120.0), (0.8, 4.4, 3.2), wall_mi)

    # 4 Solid 3D Stone Pillars aligned with ALLEY_PILLARS
    for idx, (px, py) in enumerate([(-170.0, -110.0), (-170.0, 110.0), (75.0, -125.0), (75.0, 125.0)], start=1):
        _spawn_box(asub, f"NW_StonePillar_{idx}", (px * 2.2, py * 2.2, 130.0), (1.5, 1.5, 3.4), wall_mi)

    # East Altar Seal Gate (solid collision & visible until 3 clues collected!)
    _spawn_box(asub, "NW_SealGate", (240.0 * 2.2, 0.0, 125.0), (0.4, 13.8, 3.0), wall_mi)

    # Moody Dark Folklore Night Lighting (single Directional Moonlight + non-shadow warm amber lanterns)
    dl = asub.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0.0, 0.0, 900.0), unreal.Rotator(-55.0, -35.0, 0.0))
    dl.set_actor_label("NW_Moonlight")
    dlc = dl.get_editor_property("light_component")
    if dlc is not None:
        dlc.set_editor_property("intensity", 0.9)
        dlc.set_editor_property("light_color", unreal.Color(115, 145, 205, 255))

    for lbl, loc, inten, col, rad in [
        ("NW_HeroLanternLight", (-900.0, 0.0, 175.0), 1800.0, (1.0, 0.78, 0.42), 950.0),
        ("NW_AlleyLantern_1", (-480.0, -320.0, 260.0), 2200.0, (1.0, 0.72, 0.32), 1150.0),
        ("NW_AlleyLantern_2", (180.0, 320.0, 260.0), 2200.0, (1.0, 0.70, 0.30), 1150.0),
        ("NW_SealGateGlow", (528.0, 0.0, 240.0), 2800.0, (1.0, 0.24, 0.20), 1000.0),
        ("NW_EastAltarLight", (880.0, 0.0, 300.0), 2400.0, (0.45, 0.92, 0.85), 1150.0),
    ]:
        pl = _spawn_light(asub, lbl, loc, inten, col, rad)
        plc = pl.get_editor_property("point_light_component")
        if plc is not None:
            plc.set_editor_property("cast_shadows", False)

    # Angled 3D Top-Down Camera + PlayerStart in West Courtyard
    cam = asub.spawn_actor_from_class(unreal.CameraActor, unreal.Vector(-240.0, 520.0, 1520.0), unreal.Rotator(-68.0, -90.0, 0.0))
    cam.set_actor_label("CAM_NightWatch_TopDown")
    ps = asub.spawn_actor_from_class(unreal.PlayerStart, unreal.Vector(-902.0, 0.0, 96.0))
    ps.set_actor_label("NW_PlayerStart")

    ed_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
    world = ed_sub.get_editor_world() if ed_sub else None
    if world is not None:
        unreal.EditorLoadingAndSavingUtils.save_map(world, MAP_PATH)
    else:
        les.save_current_level()
    unreal.log("[PHASE7_IMPORT] " + json.dumps({
        "t_puppet": t_puppet,
        "mi_wall": mi_wall_path,
        "sfx_curse": sfx_curse,
        "map_saved": MAP_PATH,
    }, ensure_ascii=False))


main()
