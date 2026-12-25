"""UE 5.9 Headless Importer & 3D Alley Level Builder for Phase 6 《夜巡司：百鬼档案》.

Imports:
  - /Game/NightWatch/Textures/T_NW_HeroSheet (4x2 Nano Banana Hero Sprite Sheet)
  - /Game/NightWatch/Textures/T_NW_ShadowYakshaSheet (4x1 Nano Banana ShadowYaksha Sprite Sheet)
  - /Game/NightWatch/Textures/T_NW_AlleyGround (1024 POT Cobblestone Ground) + MI_NW_AlleyGround
  - /Game/NightWatch/Audio/SFX_NW_* (8 WAV SoundWaves)
And populates `/Game/NightWatch/Maps/L_NightWatch_Alley` with 3D stone alley floor, boundary walls,
4 stone pillars aligned with ALLEY_PILLARS, NW_SealGate barrier, and NW_HeroLanternLight PointLight.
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


def _create_ground_material(tex_path: str, mat_dest: str, mat_name: str) -> str:
    full_path = f"{mat_dest}/{mat_name}"
    base_mat = unreal.load_asset("/Game/RiftTable/Materials/M_BackdropBase")
    if base_mat is None:
        base_mat = unreal.load_asset("/Engine/BasicShapes/BasicShapeMaterial")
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


def main() -> None:
    imported_textures = [
        _import_asset(RAW_ART / "T_NW_HeroSheet.png", "/Game/NightWatch/Textures", "T_NW_HeroSheet"),
        _import_asset(RAW_ART / "T_NW_ShadowYakshaSheet.png", "/Game/NightWatch/Textures", "T_NW_ShadowYakshaSheet"),
        _import_asset(RAW_ART / "T_NW_AlleyGround.png", "/Game/NightWatch/Textures", "T_NW_AlleyGround"),
    ]
    ground_mi_path = _create_ground_material("/Game/NightWatch/Textures/T_NW_AlleyGround", "/Game/NightWatch/Materials", "MI_NW_AlleyGround")
    ground_mi = unreal.load_asset(ground_mi_path)

    imported_audio = []
    for wav in sorted(RAW_AUDIO.glob("SFX_NW_*.wav")):
        imported_audio.append(_import_asset(wav, "/Game/NightWatch/Audio", wav.stem))

    # Rebuild 3D Alley Spatial Level L_NightWatch_Alley
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    les.new_level(MAP_PATH)
    asub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

    # 3D Cobblestone Alley Floor + Boundary Walls
    _spawn_box(asub, "NW_AlleyFloor", (0.0, 0.0, -50.0), (24.0, 14.0, 1.0), ground_mi)
    _spawn_box(asub, "NW_WallNorth", (0.0, -720.0, 110.0), (24.5, 0.8, 3.2))
    _spawn_box(asub, "NW_WallSouth", (0.0, 720.0, 110.0), (24.5, 0.8, 3.2))
    _spawn_box(asub, "NW_WallWest", (-1200.0, 0.0, 110.0), (0.8, 14.5, 3.2))
    _spawn_box(asub, "NW_WallEast", (1200.0, 0.0, 110.0), (0.8, 14.5, 3.2))

    # 4 Solid Stone Pillars matching ALLEY_PILLARS (scaled x2.2 to UE cm)
    for idx, (px, py) in enumerate([(-170.0, -110.0), (-170.0, 110.0), (75.0, -125.0), (75.0, 125.0)], start=1):
        _spawn_box(asub, f"NW_StonePillar_{idx}", (px * 2.2, py * 2.2, 110.0), (1.5, 1.5, 3.0))

    # East Altar Seal Gate (hidden dynamically at runtime when 3 clues collected!)
    _spawn_box(asub, "NW_SealGate", (240.0 * 2.2, 0.0, 110.0), (0.35, 13.5, 2.8))

    # Dynamic Hero Spirit Lantern PointLight + Alley Lantern Ambience
    hero_light = asub.spawn_actor_from_class(unreal.PointLight, unreal.Vector(-900.0, 0.0, 160.0))
    hero_light.set_actor_label("NW_HeroLanternLight")
    for idx, (lx, ly) in enumerate([(-500.0, -350.0), (200.0, 350.0), (850.0, 0.0)], start=1):
        pl = asub.spawn_actor_from_class(unreal.PointLight, unreal.Vector(lx, ly, 260.0))
        pl.set_actor_label(f"NW_AlleyLantern_{idx}")

    # Overhead Camera + PlayerStart
    cam = asub.spawn_actor_from_class(unreal.CameraActor, unreal.Vector(0.0, 0.0, 1750.0), unreal.Rotator(-90.0, 0.0, 0.0))
    cam.set_actor_label("CAM_NightWatch_TopDown")
    ps = asub.spawn_actor_from_class(unreal.PlayerStart, unreal.Vector(-900.0, 0.0, 60.0))
    ps.set_actor_label("NW_PlayerStart")

    les.save_current_level()
    unreal.log("[PHASE6_IMPORT] " + json.dumps({
        "textures": imported_textures,
        "ground_mi": ground_mi_path,
        "audio_count": len(imported_audio),
        "map_saved": MAP_PATH,
    }, ensure_ascii=False))


main()
