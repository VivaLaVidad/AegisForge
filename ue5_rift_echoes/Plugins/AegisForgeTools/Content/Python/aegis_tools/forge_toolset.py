"""UE 5.9 Native ToolsetRegistry plugin for AegisForge V3.0 (Rift Echoes).

Handcrafted Copper-Kettle & Painted Brass 5x7 Miniature Diorama (Report #3):
- Multi-part GeometryScripting silhouettes: beveled walnut diorama plinth, 4 brass corner
  lantern posts, inlaid bluestone checkerboard tiles, Copper Electro Pillar with twin coils,
  Frost Ceramic Amphora, Walnut & Forged-Iron Quench Anvil, 9-Spike Trap, Ember Brazier Pit,
  Hero Commander (lantern staff), Clockwork Shu (tower shield + back wind-up key),
  Greedy Raven (hooded cloak + twin daggers), Cultist Caster, Quadruped Clockwork Hounds,
  and Room 2 Boss (Forge Cultist Overseer with furnace crown & warhammer).
- 3-Layer Warm-Key / Cool-Fill Lighting + Twilight ExponentialHeightFog + 3 Viewport Cameras
  (CAM_Isometric_Diorama, CAM_Forge_CloseUp, CAM_Boss_Dramatic) staying < 1.8 GB VRAM.
- Single-RPC batched `sync_board_snapshot` + `switch_camera_preset` for live combat, enemy
  telegraph red tiles, elemental burst rings, and golden forged relic pedestals.
"""

from __future__ import annotations

import json
import os

import toolset_registry
import unreal

GRID_COLS = 7
GRID_ROWS = 5
TILE_SIZE_CM = 200.0


def grid_to_world_cm(col: int, row: int, z_cm: float = 0.0) -> list[float]:
    """Map 5x7 discrete tactical grid (col 0..6, row 0..4) to centered UE world cm."""
    x = (float(col) - (GRID_COLS - 1) / 2.0) * TILE_SIZE_CM
    y = (float(row) - (GRID_ROWS - 1) / 2.0) * TILE_SIZE_CM
    return [round(x, 1), round(y, 1), round(z_cm, 1)]


CHAMBER_PROPS_5X7 = [
    {
        "prop_id": "PROP_ElectroPillar_NW",
        "label": "PROP_ElectroPillar_NW",
        "kind": "ELECTRO_PILLAR",
        "grid_xy": [1, 1],
        "color": [0.84, 0.64, 0.28, 1.0],  # Hammered Brass
        "roughness": 0.24,
        "tags": ["AegisProp", "PROP_ElectroPillar_NW", "Element.Electro", "SmartObject.Claimable"],
    },
    {
        "prop_id": "PROP_FrostJar_NE",
        "label": "PROP_FrostJar_NE",
        "kind": "FROST_JAR",
        "grid_xy": [5, 1],
        "color": [0.30, 0.66, 0.80, 1.0],  # Glazed Frost Ceramic
        "roughness": 0.42,
        "tags": ["AegisProp", "PROP_FrostJar_NE", "Element.Frost", "SemanticAnchor.Destructible"],
    },
    {
        "prop_id": "PROP_QuenchAnvil_Center",
        "label": "PROP_QuenchAnvil_Center",
        "kind": "QUENCH_ANVIL",
        "grid_xy": [3, 2],
        "color": [0.42, 0.27, 0.17, 1.0],  # Walnut & Forged Iron
        "roughness": 0.56,
        "tags": ["AegisProp", "PROP_QuenchAnvil_Center", "Effect.Cleanse", "SmartObject.Claimable"],
    },
    {
        "prop_id": "PROP_SpikePlate_N",
        "label": "PROP_SpikePlate_N",
        "kind": "SPIKE_PLATE",
        "grid_xy": [3, 0],
        "color": [0.38, 0.43, 0.49, 1.0],  # Bluestone & Iron Spikes
        "roughness": 0.62,
        "tags": ["AegisProp", "PROP_SpikePlate_N", "Effect.SpikeTrap", "SemanticAnchor.Hazard"],
    },
    {
        "prop_id": "PROP_FirePit_SW",
        "label": "PROP_FirePit_SW",
        "kind": "FIRE_PIT",
        "grid_xy": [2, 3],
        "color": [0.98, 0.42, 0.10, 1.0],  # Glowing Ember Brazier Pit
        "roughness": 0.28,
        "tags": ["AegisProp", "PROP_FirePit_SW", "Element.Fire", "SemanticAnchor.Hazard"],
    },
]

RIGGED_UNITS_5X7 = [
    {
        "label": "UNIT_Commander_Player",
        "kind": "HERO",
        "grid_xy": [1, 3],
        "yaw": 0.0,
        "color": [0.90, 0.80, 0.58, 1.0],  # Ivory Parchment & Burnished Brass
        "roughness": 0.46,
        "tags": ["AegisUnit", "Team.Player", "UNIT_Commander_Player"],
    },
    {
        "label": "NPC_Partner_ClockworkShu",
        "kind": "COMPANION_SHU",
        "grid_xy": [2, 2],
        "yaw": 0.0,
        "color": [0.88, 0.64, 0.24, 1.0],  # Burnished Brass Automaton
        "roughness": 0.25,
        "tags": ["AegisUnit", "Team.Ally", "NPC_Partner_ClockworkShu"],
    },
    {
        "label": "NPC_Partner_GreedyRaven",
        "kind": "COMPANION_RAVEN",
        "grid_xy": [1, 2],
        "yaw": 0.0,
        "color": [0.18, 0.52, 0.54, 1.0],  # Teal Slate Rogue
        "roughness": 0.54,
        "tags": ["AegisUnit", "Team.Ally", "NPC_Partner_GreedyRaven"],
    },
    {
        "label": "ENM_Cultist_Caster_01",
        "kind": "ENEMY_CULTIST",
        "grid_xy": [3, 3],
        "yaw": 180.0,
        "color": [0.74, 0.18, 0.16, 1.0],  # Crimson Ritualist
        "roughness": 0.58,
        "tags": ["AegisUnit", "Team.Enemy", "ENM_Cultist_Caster_01"],
    },
    {
        "label": "ENM_ClockworkHound_01",
        "kind": "ENEMY_HOUND",
        "grid_xy": [5, 2],
        "yaw": 180.0,
        "color": [0.56, 0.24, 0.20, 1.0],  # Rusted Iron Hound
        "roughness": 0.45,
        "tags": ["AegisUnit", "Team.Enemy", "ENM_ClockworkHound_01"],
    },
    {
        "label": "ENM_ClockworkHound_02",
        "kind": "ENEMY_HOUND",
        "grid_xy": [4, 1],
        "yaw": 180.0,
        "color": [0.56, 0.24, 0.20, 1.0],  # Rusted Iron Hound
        "roughness": 0.45,
        "tags": ["AegisUnit", "Team.Enemy", "ENM_ClockworkHound_02"],
    },
]

UNIT_KIND_SPECS = {
    "HERO": ("HERO", [0.90, 0.80, 0.58, 1.0], 0.46),
    "COMPANION_SHU": ("COMPANION_SHU", [0.88, 0.64, 0.24, 1.0], 0.25),
    "COMPANION_RAVEN": ("COMPANION_RAVEN", [0.18, 0.52, 0.54, 1.0], 0.54),
    "ENEMY_CULTIST": ("ENEMY_CULTIST", [0.74, 0.18, 0.16, 1.0], 0.58),
    "ENEMY_HOUND": ("ENEMY_HOUND", [0.56, 0.24, 0.20, 1.0], 0.45),
    "ENEMY_BOSS": ("ENEMY_BOSS", [0.86, 0.22, 0.10, 1.0], 0.30),
    "GOLD_STASH": ("GOLD_STASH", [0.98, 0.80, 0.22, 1.0], 0.18),
}


def _get_subsystems():
    return (
        unreal.get_editor_subsystem(unreal.EditorActorSubsystem),
        unreal.get_editor_subsystem(unreal.EditorAssetSubsystem),
        unreal.get_editor_subsystem(unreal.LevelEditorSubsystem),
    )


def _save_dynamic_mesh_as_static(
    asset_sub: unreal.EditorAssetSubsystem,
    dm: unreal.DynamicMesh,
    asset_path: str,
) -> unreal.StaticMesh:
    if asset_sub.does_asset_exist(asset_path):
        existing = asset_sub.load_asset(asset_path)
        copy_opts = unreal.GeometryScriptCopyMeshToAssetOptions()
        write_lod = unreal.GeometryScriptMeshWriteLOD()
        unreal.GeometryScript_AssetUtils.copy_mesh_to_static_mesh(
            dm, existing, copy_opts, write_lod
        )
        sm = existing
    else:
        create_opts = unreal.GeometryScriptCreateNewStaticMeshAssetOptions()
        create_opts.enable_recompute_normals = True
        create_opts.enable_recompute_tangents = True
        create_opts.enable_collision = True
        create_opts.enable_nanite = False
        sm, outcome = unreal.GeometryScript_NewAssetUtils.create_new_static_mesh_asset_from_mesh(
            dm, asset_path, create_opts
        )
        if outcome != unreal.GeometryScriptOutcomePins.SUCCESS or sm is None:
            raise RuntimeError(f"GeometryScript failed for {asset_path}")
    asset_sub.save_loaded_asset(sm, only_if_is_dirty=False)
    return sm


def _xf(
    x: float = 0.0,
    y: float = 0.0,
    z: float = 0.0,
    pitch: float = 0.0,
    yaw: float = 0.0,
    roll: float = 0.0,
) -> unreal.Transform:
    return unreal.Transform(
        location=unreal.Vector(x, y, z),
        rotation=unreal.Rotator(roll=roll, pitch=pitch, yaw=yaw),
        scale=unreal.Vector(1.0, 1.0, 1.0),
    )


def _build_sculpted_mesh(
    asset_sub: unreal.EditorAssetSubsystem,
    kind: str,
    asset_path: str,
) -> unreal.StaticMesh:
    """Create handcrafted multi-part tabletop miniature diorama meshes via UE 5.9 GeometryScripting."""
    dm = unreal.DynamicMesh()
    opts = unreal.GeometryScriptPrimitiveOptions()

    if kind == "FLOOR_TILE":
        # Chamfered masonry slab (lower mortar base + raised beveled stone cap)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, -24), 192.0, 192.0, 26.0)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, -6), 178.0, 178.0, 12.0)
    elif kind == "DIORAMA_PLINTH":
        # Tiered museum walnut tabletop base framing the whole 5x7 chamber
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, -82), 1660.0, 1260.0, 96.0)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, -34), 1560.0, 1160.0, 32.0)
    elif kind == "BORDER_WALL_X":
        # Stepped stonework parapet + top timber cornice
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 68), 1500.0, 64.0, 136.0)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 146), 1530.0, 82.0, 24.0)
    elif kind == "BORDER_WALL_Y":
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 68), 64.0, 1080.0, 136.0)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 146), 82.0, 1110.0, 24.0)
    elif kind == "CORNER_LANTERN":
        # Brass wrought-iron post + cross arm + hanging amber lantern cage
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 20), 68.0, 68.0, 40.0)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 40), 14.0, 240.0, 8, 1, True)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 286), 54.0, 54.0, 14.0)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 293), 24.0, 42.0, 6, 1, True)
        unreal.GeometryScript_Primitives.append_cone(dm, opts, _xf(0, 0, 335), 34.0, 4.0, 28.0, 6, 1, True)
    elif kind == "ELECTRO_PILLAR":
        # Octagonal copper tesla coil + dual conductor rings + crown orb + 4 base buttresses
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 18), 118.0, 118.0, 36.0)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 36), 34.0, 168.0, 8, 1, True)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 104), 56.0, 14.0, 12, 1, True)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 138), 52.0, 14.0, 12, 1, True)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 172), 44.0, 12.0, 12, 1, True)
        unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, opts, _xf(0, 0, 222), 30.0, 10, 12)
    elif kind == "FROST_JAR":
        # Glazed frost amphora + stone plinth + side handles + ice crystal cap
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 0), 58.0, 18.0, 12, 1, True)
        unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, opts, _xf(0, 0, 66), 54.0, 10, 12)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 104), 26.0, 34.0, 12, 1, True)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 134), 38.0, 12.0, 12, 1, True)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(-52, 0, 74), 16.0, 16.0, 44.0)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(52, 0, 74), 16.0, 16.0, 44.0)
    elif kind == "QUENCH_ANVIL":
        # Walnut stump + forged iron anvil waist + horn beak + hammer resting on top
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 0), 58.0, 56.0, 10, 1, True)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 72), 74.0, 52.0, 36.0)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 104), 132.0, 64.0, 28.0)
        unreal.GeometryScript_Primitives.append_cone(
            dm, opts, _xf(66, 0, 104, pitch=-90.0), 22.0, 3.0, 48.0, 8, 1, True
        )
    elif kind == "SPIKE_PLATE":
        # Recessed iron plate + 9 sharp staggered spikes
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 8), 174.0, 174.0, 16.0)
        for sx in (-48.0, 0.0, 48.0):
            for sy in (-48.0, 0.0, 48.0):
                unreal.GeometryScript_Primitives.append_cone(
                    dm, opts, _xf(sx, sy, 16), 11.0, 1.5, 46.0, 6, 1, True
                )
    elif kind == "FIRE_PIT":
        # Octagonal stone brazier hearth + iron grate bars + raised coal mound
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 0), 82.0, 28.0, 8, 1, True)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 24), 64.0, 18.0, 8, 1, True)
        unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, opts, _xf(0, 0, 36), 44.0, 6, 8)
    elif kind == "HERO":
        # Commander miniature: plinth + flared cloak + shoulder pauldrons + crested helm + lantern staff
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 0), 46.0, 14.0, 16, 1, True)
        unreal.GeometryScript_Primitives.append_cone(dm, opts, _xf(0, 0, 14), 34.0, 22.0, 86.0, 12, 1, True)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 88), 26.0, 68.0, 24.0)
        unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, opts, _xf(0, 0, 124), 21.0, 10, 12)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 148), 28.0, 10.0, 18.0)
        # Raised lantern staff on right side (+Y)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(16, 40, 14), 5.0, 152.0, 8, 1, True)
        unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, opts, _xf(16, 40, 174), 14.0, 8, 10)
    elif kind == "COMPANION_SHU":
        # Clockwork Shu: wide brass boiler torso + riveted front tower shield + back wind-up key!
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 0), 50.0, 14.0, 16, 1, True)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 14), 38.0, 96.0, 12, 1, True)
        unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, opts, _xf(0, 0, 126), 24.0, 10, 12)
        # Heavy riveted tower shield in front (+X)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(42, 0, 68), 16.0, 76.0, 106.0)
        # Brass wind-up key sticking out of back (-X)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(-46, 0, 74), 28.0, 10.0, 10.0)
        unreal.GeometryScript_Primitives.append_cylinder(
            dm, opts, _xf(-62, -14, 74, pitch=90.0), 14.0, 8.0, 10, 1, True
        )
        unreal.GeometryScript_Primitives.append_cylinder(
            dm, opts, _xf(-62, 14, 74, pitch=90.0), 14.0, 8.0, 10, 1, True
        )
    elif kind == "COMPANION_RAVEN":
        # Greedy Raven: lean hooded teal rogue + twin forward daggers + hip coin sack
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 0), 42.0, 14.0, 16, 1, True)
        unreal.GeometryScript_Primitives.append_cone(dm, opts, _xf(0, 0, 14), 32.0, 16.0, 82.0, 10, 1, True)
        unreal.GeometryScript_Primitives.append_cone(dm, opts, _xf(-4, 0, 96), 24.0, 6.0, 44.0, 8, 1, True)
        # Twin angled daggers (+X)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(32, -26, 66, yaw=18.0), 42.0, 6.0, 8.0)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(32, 26, 66, yaw=-18.0), 42.0, 6.0, 8.0)
        # Coin pouch at hip
        unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, opts, _xf(-16, 26, 48), 14.0, 8, 8)
    elif kind == "ENEMY_CULTIST":
        # Crimson Cultist Caster: tall jagged robe + ritual staff + floating halo
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 0), 44.0, 14.0, 12, 1, True)
        unreal.GeometryScript_Primitives.append_cone(dm, opts, _xf(0, 0, 14), 34.0, 18.0, 102.0, 8, 1, True)
        unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, opts, _xf(0, 0, 130), 20.0, 8, 10)
        unreal.GeometryScript_Primitives.append_cone(dm, opts, _xf(0, 0, 144), 22.0, 3.0, 32.0, 6, 1, True)
        # Sacrificial brazier staff
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(24, 34, 14), 5.0, 162.0, 8, 1, True)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(24, 34, 178), 26.0, 26.0, 20.0)
    elif kind == "ENEMY_HOUND":
        # Quadruped mechanical hound: low chassis + 4 legs + snapping jaw + spiked tail
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 0), 42.0, 10.0, 12, 1, True)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 46), 74.0, 32.0, 28.0)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(42, 0, 62), 30.0, 24.0, 24.0)
        for lx in (-24.0, 24.0):
            for ly in (-16.0, 16.0):
                unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(lx, ly, 22), 12.0, 12.0, 32.0)
        unreal.GeometryScript_Primitives.append_cone(
            dm, opts, _xf(-46, 0, 62, pitch=55.0), 8.0, 2.0, 34.0, 6, 1, True
        )
    elif kind == "ENEMY_BOSS":
        # Room 2 Boss: Forge Cultist Overseer (oversized armored torso + twin horns + massive warhammer)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 0), 66.0, 18.0, 16, 1, True)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 18), 46.0, 126.0, 10, 1, True)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 126), 54.0, 118.0, 34.0)
        unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, opts, _xf(0, 0, 168), 30.0, 10, 12)
        # Twin furnace horns
        unreal.GeometryScript_Primitives.append_cone(dm, opts, _xf(0, -28, 192, roll=-24.0), 12.0, 2.0, 48.0, 6, 1, True)
        unreal.GeometryScript_Primitives.append_cone(dm, opts, _xf(0, 28, 192, roll=24.0), 12.0, 2.0, 48.0, 6, 1, True)
        # Massive forge warhammer
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(34, 54, 18), 8.0, 186.0, 8, 1, True)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(34, 54, 198), 46.0, 88.0, 44.0)
    elif kind == "GOLD_STASH":
        # Gleaming coin sack + scattered gold ingots
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 0), 30.0, 10.0, 10, 1, True)
        unreal.GeometryScript_Primitives.append_sphere_lat_long(dm, opts, _xf(0, 0, 22), 20.0, 8, 8)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(18, -14, 10), 20.0, 10.0, 8.0)
    elif kind == "RELIC_PEDESTAL":
        # Forged Relic golden pedestal + floating faceted crystal prism
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 0), 50.0, 24.0, 8, 1, True)
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 24), 26.0, 78.0, 8, 1, True)
        unreal.GeometryScript_Primitives.append_cone(dm, opts, _xf(0, 0, 134), 26.0, 2.0, 38.0, 6, 1, True)
        unreal.GeometryScript_Primitives.append_cone(
            dm, opts, _xf(0, 0, 134, pitch=180.0), 26.0, 2.0, 38.0, 6, 1, True
        )
    elif kind == "TELEGRAPH_TILE":
        # Crisp hollow danger border frame hovering 4cm above tile
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, -82, 4), 178.0, 14.0, 6.0)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 82, 4), 178.0, 14.0, 6.0)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(-82, 0, 4), 14.0, 150.0, 6.0)
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(82, 0, 4), 14.0, 150.0, 6.0)
    elif kind == "BURST_RING":
        # Elemental reaction impact ring on the floor
        unreal.GeometryScript_Primitives.append_cylinder(dm, opts, _xf(0, 0, 6), 94.0, 8.0, 16, 1, True)
    else:
        unreal.GeometryScript_Primitives.append_box(dm, opts, _xf(0, 0, 50), 100.0, 100.0, 100.0)

    return _save_dynamic_mesh_as_static(asset_sub, dm, asset_path)


def _ensure_material_instance(
    asset_sub: unreal.EditorAssetSubsystem,
    package_path: str,
    asset_name: str,
    color_rgba: list[float],
    roughness: float,
) -> unreal.MaterialInstanceConstant:
    full_path = f"{package_path}/{asset_name}"
    if asset_sub.does_asset_exist(full_path):
        mi = asset_sub.load_asset(full_path)
    else:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        factory = unreal.MaterialInstanceConstantFactoryNew()
        mi = asset_tools.create_asset(
            asset_name, package_path, unreal.MaterialInstanceConstant, factory
        )
        if mi is None:
            raise RuntimeError(f"Failed to create MaterialInstanceConstant: {full_path}")
    parent = asset_sub.load_asset("/Engine/BasicShapes/BasicShapeMaterial")
    if parent:
        unreal.MaterialEditingLibrary.set_material_instance_parent(mi, parent)
    unreal.MaterialEditingLibrary.set_material_instance_vector_parameter_value(
        mi, "Color", unreal.LinearColor(*[float(c) for c in color_rgba])
    )
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(
        mi, "Roughness", float(roughness)
    )
    unreal.MaterialEditingLibrary.update_material_instance(mi)
    asset_sub.save_loaded_asset(mi, only_if_is_dirty=False)
    return mi


def _destroy_by_label(actor_sub: unreal.EditorActorSubsystem, label: str) -> None:
    for existing in list(actor_sub.get_all_level_actors()):
        if existing.get_actor_label() == label:
            actor_sub.destroy_actor(existing)


def _destroy_by_prefix(actor_sub: unreal.EditorActorSubsystem, prefix: str) -> int:
    count = 0
    for existing in list(actor_sub.get_all_level_actors()):
        if existing.get_actor_label().startswith(prefix):
            actor_sub.destroy_actor(existing)
            count += 1
    return count


def _spawn_tagged_mesh_actor(
    actor_sub: unreal.EditorActorSubsystem,
    mesh: unreal.StaticMesh,
    material: unreal.MaterialInterface,
    label: str,
    location_cm: list[float],
    tags: list[str],
    yaw_deg: float = 0.0,
) -> unreal.StaticMeshActor:
    _destroy_by_label(actor_sub, label)
    loc = unreal.Vector(float(location_cm[0]), float(location_cm[1]), float(location_cm[2]))
    rot = unreal.Rotator(roll=0.0, pitch=0.0, yaw=float(yaw_deg))
    actor = actor_sub.spawn_actor_from_class(unreal.StaticMeshActor, loc, rot)
    if actor is None:
        raise RuntimeError(f"Failed to spawn StaticMeshActor {label}")
    actor.set_actor_label(label)
    smc = actor.static_mesh_component
    smc.set_static_mesh(mesh)
    smc.set_material(0, material)
    current_tags = list(actor.get_editor_property("tags"))
    for tag in tags:
        name_tag = unreal.Name(tag)
        if name_tag not in current_tags:
            current_tags.append(name_tag)
    actor.set_editor_property("tags", current_tags)
    return actor


def _setup_warm_diorama_lighting_and_camera(actor_sub: unreal.EditorActorSubsystem) -> list[str]:
    """Configure Report #3 3-layer warm-gold key + cool-slate skylight + lantern pools + fog + 3 cameras."""
    created: list[str] = []

    # 1. Warm Gold Directional Key Light (3800K, -52 deg pitch, 42 deg yaw, crisp CSM)
    _destroy_by_label(actor_sub, "LIGHT_WarmGold_Key")
    key_actor = actor_sub.spawn_actor_from_class(
        unreal.DirectionalLight,
        unreal.Vector(0.0, 0.0, 900.0),
        unreal.Rotator(roll=0.0, pitch=-52.0, yaw=42.0),
    )
    if key_actor:
        key_actor.set_actor_label("LIGHT_WarmGold_Key")
        lc = key_actor.light_component
        lc.set_intensity(4.4)
        lc.set_light_color(unreal.LinearColor(1.0, 0.84, 0.60, 1.0))
        created.append("LIGHT_WarmGold_Key")

    # 2. Cool Slate-Blue SkyLight (anti-gray fill)
    _destroy_by_label(actor_sub, "LIGHT_CoolSlate_Sky")
    sky_actor = actor_sub.spawn_actor_from_class(
        unreal.SkyLight,
        unreal.Vector(0.0, 0.0, 950.0),
        unreal.Rotator(roll=0.0, pitch=0.0, yaw=0.0),
    )
    if sky_actor:
        sky_actor.set_actor_label("LIGHT_CoolSlate_Sky")
        sc = sky_actor.light_component
        sc.set_intensity(0.72)
        sc.set_light_color(unreal.LinearColor(0.42, 0.56, 0.70, 1.0))
        created.append("LIGHT_CoolSlate_Sky")

    # 3. Twilight Atmospheric Depth Fog (subtle, low-cost, frames diorama against dark studio void)
    _destroy_by_label(actor_sub, "FOG_Twilight_Backdrop")
    fog = actor_sub.spawn_actor_from_class(
        unreal.ExponentialHeightFog,
        unreal.Vector(0.0, 0.0, -120.0),
        unreal.Rotator(roll=0.0, pitch=0.0, yaw=0.0),
    )
    if fog:
        fog.set_actor_label("FOG_Twilight_Backdrop")
        fc = fog.component
        fc.set_fog_density(0.008)
        fc.set_fog_inscattering_color(unreal.LinearColor(0.08, 0.10, 0.14, 1.0))
        created.append("FOG_Twilight_Backdrop")

    # 4. Warm Amber Brazier + Corner Lantern Pools (soft non-inverse-squared falloff, no extra shadows)
    point_specs = [
        ("LIGHT_Ember_FirePit", grid_to_world_cm(2, 3, 130.0), [1.0, 0.48, 0.14, 1.0], 26.0, 620.0),
        ("LIGHT_Brass_ElectroNW", grid_to_world_cm(1, 1, 250.0), [0.42, 0.78, 1.0, 1.0], 18.0, 520.0),
        ("LIGHT_Frost_JarNE", grid_to_world_cm(5, 1, 160.0), [0.32, 0.84, 0.98, 1.0], 16.0, 480.0),
        ("LIGHT_Forge_Center", grid_to_world_cm(3, 2, 230.0), [1.0, 0.68, 0.28, 1.0], 20.0, 580.0),
        ("LIGHT_Lantern_NW", [-740.0, -520.0, 320.0], [1.0, 0.72, 0.34, 1.0], 12.0, 460.0),
        ("LIGHT_Lantern_NE", [740.0, -520.0, 320.0], [1.0, 0.72, 0.34, 1.0], 12.0, 460.0),
        ("LIGHT_Lantern_SW", [-740.0, 520.0, 320.0], [1.0, 0.72, 0.34, 1.0], 12.0, 460.0),
        ("LIGHT_Lantern_SE", [740.0, 520.0, 320.0], [1.0, 0.72, 0.34, 1.0], 12.0, 460.0),
    ]
    for label, loc, col, intensity, radius in point_specs:
        _destroy_by_label(actor_sub, label)
        pt = actor_sub.spawn_actor_from_class(
            unreal.PointLight,
            unreal.Vector(*loc),
            unreal.Rotator(roll=0.0, pitch=0.0, yaw=0.0),
        )
        if pt:
            pt.set_actor_label(label)
            plc = pt.point_light_component
            plc.set_use_inverse_squared_falloff(False)
            plc.set_light_falloff_exponent(2.0)
            plc.set_attenuation_radius(radius)
            plc.set_intensity(intensity)
            plc.set_light_color(unreal.LinearColor(*col))
            plc.set_cast_shadows(False)
            created.append(label)

    # 5. Three Named Tactical & Cinematic Cameras
    camera_specs = [
        ("CAM_Isometric_Diorama", [0.0, 1220.0, 1340.0], [-48.0, -90.0, 0.0], 34.0),
        ("CAM_Forge_CloseUp", [0.0, 520.0, 440.0], [-34.0, -90.0, 0.0], 38.0),
        ("CAM_Boss_Dramatic", [-860.0, 560.0, 520.0], [-28.0, -32.0, 0.0], 40.0),
    ]
    for label, loc, rot_pyr, fov in camera_specs:
        _destroy_by_label(actor_sub, label)
        cam = actor_sub.spawn_actor_from_class(
            unreal.CameraActor,
            unreal.Vector(*loc),
            unreal.Rotator(roll=rot_pyr[2], pitch=rot_pyr[0], yaw=rot_pyr[1]),
        )
        if cam:
            cam.set_actor_label(label)
            cam.camera_component.set_field_of_view(fov)
            created.append(label)

    return created


@unreal.uclass()
class AegisForgeToolset(unreal.ToolsetDefinition):
    """Bounded AegisForge V3.0 UE 5.9 tools for handcrafted Copper-Kettle 5x7 diorama & live combat sync."""

    @toolset_registry.tool_call(mode=unreal.ToolAccessMode.WRITE)
    @staticmethod
    def build_5x7_chamber_whitebox(
        chamber_id: str = "CHM_CopperForge_01",
        save_level: bool = False,
        target_map_path: str = "",
    ) -> str:
        """Idempotently build the full 5x7 handcrafted Copper-Kettle 3D diorama chamber."""
        actor_sub, asset_sub, level_sub = _get_subsystems()
        if target_map_path:
            level_sub.new_level(target_map_path)

        spawned_props: list[dict[str, object]] = []
        spawned_units: list[dict[str, object]] = []

        with unreal.ScopedEditorTransaction(f"AegisForge Build 5x7 Diorama {chamber_id}"):
            # 0. Museum Walnut Diorama Plinth Base
            plinth_mesh = _build_sculpted_mesh(
                asset_sub, "DIORAMA_PLINTH", "/Game/AegisForge/Meshes/SM_DioramaPlinth"
            )
            walnut_mat = _ensure_material_instance(
                asset_sub, "/Game/AegisForge/Materials", "MI_WalnutTrim", [0.24, 0.15, 0.09, 1.0], 0.68
            )
            brass_mat = _ensure_material_instance(
                asset_sub, "/Game/AegisForge/Materials", "MI_AgedBrass", [0.85, 0.64, 0.28, 1.0], 0.24
            )
            _spawn_tagged_mesh_actor(
                actor_sub, plinth_mesh, walnut_mat, "DIORAMA_WalnutBase", [0.0, 0.0, 0.0], ["AegisDiorama"]
            )

            # 1. Inlaid 5x7 checkerboard Bluestone & Warm Slate floor tiles
            tile_mesh = _build_sculpted_mesh(
                asset_sub, "FLOOR_TILE", "/Game/AegisForge/Meshes/SM_DioramaTile_5x7"
            )
            tile_light = _ensure_material_instance(
                asset_sub, "/Game/AegisForge/Materials", "MI_Bluestone_Light", [0.36, 0.42, 0.48, 1.0], 0.80
            )
            tile_dark = _ensure_material_instance(
                asset_sub, "/Game/AegisForge/Materials", "MI_Bluestone_Dark", [0.26, 0.31, 0.37, 1.0], 0.86
            )
            for row in range(GRID_ROWS):
                for col in range(GRID_COLS):
                    mat = tile_light if (row + col) % 2 == 0 else tile_dark
                    _spawn_tagged_mesh_actor(
                        actor_sub,
                        tile_mesh,
                        mat,
                        f"TILE_{col}_{row}",
                        grid_to_world_cm(col, row, 0.0),
                        ["AegisTile", f"Grid.{col}.{row}", chamber_id],
                    )

            # 2. Stepped Parapet Walls + 4 Brass Corner Lantern Posts
            wall_x = _build_sculpted_mesh(asset_sub, "BORDER_WALL_X", "/Game/AegisForge/Meshes/SM_Wall_X")
            wall_y = _build_sculpted_mesh(asset_sub, "BORDER_WALL_Y", "/Game/AegisForge/Meshes/SM_Wall_Y")
            lantern_mesh = _build_sculpted_mesh(
                asset_sub, "CORNER_LANTERN", "/Game/AegisForge/Meshes/SM_CornerLantern"
            )
            _spawn_tagged_mesh_actor(actor_sub, wall_x, walnut_mat, "WALL_North", [0.0, -540.0, 0.0], ["AegisWall"])
            _spawn_tagged_mesh_actor(actor_sub, wall_y, walnut_mat, "WALL_West", [-740.0, 0.0, 0.0], ["AegisWall"])
            _spawn_tagged_mesh_actor(actor_sub, wall_y, walnut_mat, "WALL_East", [740.0, 0.0, 0.0], ["AegisWall"])
            for l_label, l_pos in [
                ("LANTERN_NW", [-740.0, -520.0, 0.0]),
                ("LANTERN_NE", [740.0, -520.0, 0.0]),
                ("LANTERN_SW", [-740.0, 520.0, 0.0]),
                ("LANTERN_SE", [740.0, 520.0, 0.0]),
            ]:
                _spawn_tagged_mesh_actor(
                    actor_sub, lantern_mesh, brass_mat, l_label, l_pos, ["AegisDiorama", "AegisLantern"]
                )

            # 3. Sculpted Semantic Props
            for spec in CHAMBER_PROPS_5X7:
                prop_id = str(spec["prop_id"])
                kind = str(spec["kind"])
                gx, gy = int(spec["grid_xy"][0]), int(spec["grid_xy"][1])
                sm = _build_sculpted_mesh(asset_sub, kind, f"/Game/AegisForge/Meshes/SM_{prop_id}")
                mi = _ensure_material_instance(
                    asset_sub,
                    "/Game/AegisForge/Materials",
                    f"MI_{prop_id}",
                    list(spec["color"]),
                    float(spec["roughness"]),
                )
                actor = _spawn_tagged_mesh_actor(
                    actor_sub,
                    sm,
                    mi,
                    str(spec["label"]),
                    grid_to_world_cm(gx, gy, 0.0),
                    list(spec["tags"]) + [chamber_id],
                )
                spawned_props.append(
                    {
                        "label": actor.get_actor_label(),
                        "prop_id": prop_id,
                        "grid_xy": [gx, gy],
                        "tags": [str(t) for t in actor.get_editor_property("tags")],
                    }
                )

            # 4. Sculpted Character Miniatures (Hero + Shu + Raven + Cultist + 2 Hounds)
            for unit in RIGGED_UNITS_5X7:
                label = str(unit["label"])
                kind = str(unit["kind"])
                gx, gy = int(unit["grid_xy"][0]), int(unit["grid_xy"][1])
                yaw = float(unit.get("yaw", 0.0))
                sm = _build_sculpted_mesh(asset_sub, kind, f"/Game/AegisForge/Meshes/SM_{kind}")
                mi = _ensure_material_instance(
                    asset_sub,
                    "/Game/AegisForge/Materials",
                    f"MI_{label}",
                    list(unit["color"]),
                    float(unit["roughness"]),
                )
                actor = _spawn_tagged_mesh_actor(
                    actor_sub,
                    sm,
                    mi,
                    label,
                    grid_to_world_cm(gx, gy, 0.0),
                    list(unit["tags"]) + [chamber_id],
                    yaw_deg=yaw,
                )
                spawned_units.append({"label": actor.get_actor_label(), "grid_xy": [gx, gy]})

            # Clear stale runtime markers
            _destroy_by_prefix(actor_sub, "TELEGRAPH_")
            _destroy_by_prefix(actor_sub, "FX_BURST_")
            _destroy_by_label(actor_sub, "LOOT_GoldStash")
            _destroy_by_label(actor_sub, "ENM_Forge_Overseer_Boss")

            # 5. Warm-Gold Key + Cool-Slate Sky + Fog + Corner Lanterns + 3 Cameras
            lights_and_cam = _setup_warm_diorama_lighting_and_camera(actor_sub)

        # Snap editor viewport to CAM_Isometric_Diorama if running interactively
        try:
            AegisForgeToolset.switch_camera_preset("CAM_Isometric_Diorama")
        except Exception:
            pass

        saved = level_sub.save_current_level() if (save_level or target_map_path) else False
        return json.dumps(
            {
                "chamber_id": chamber_id,
                "map_path": target_map_path or "active_level",
                "grid": [GRID_ROWS, GRID_COLS],
                "spawned_count": len(spawned_props),
                "spawned_props": spawned_props,
                "spawned_units": spawned_units,
                "lights_and_camera": lights_and_cam,
                "level_saved": saved,
            },
            ensure_ascii=False,
        )

    @toolset_registry.tool_call(mode=unreal.ToolAccessMode.READ)
    @staticmethod
    def export_chamber_semantic_graph(chamber_id: str = "CHM_CopperForge_01") -> str:
        """Aggregate all AegisProp and AegisUnit actors in one single GameThread RPC call."""
        actor_sub, _, _ = _get_subsystems()
        props: list[dict[str, object]] = []
        units: list[dict[str, object]] = []
        for actor in actor_sub.get_all_level_actors():
            tags = [str(t) for t in actor.get_editor_property("tags")]
            if "AegisProp" in tags:
                loc = actor.get_actor_location()
                props.append(
                    {
                        "label": actor.get_actor_label(),
                        "pos_m": [round(loc.x / 100.0, 2), round(loc.y / 100.0, 2), round(loc.z / 100.0, 2)],
                        "tags": tags,
                    }
                )
            elif "AegisUnit" in tags:
                loc = actor.get_actor_location()
                units.append(
                    {
                        "label": actor.get_actor_label(),
                        "pos_m": [round(loc.x / 100.0, 2), round(loc.y / 100.0, 2), round(loc.z / 100.0, 2)],
                        "tags": tags,
                    }
                )
        return json.dumps(
            {
                "chamber_id": chamber_id,
                "prop_count": len(props),
                "unit_count": len(units),
                "props": props,
                "units": units,
            },
            ensure_ascii=False,
        )

    @toolset_registry.tool_call(mode=unreal.ToolAccessMode.WRITE)
    @staticmethod
    def move_unit_to_grid(actor_label: str, col: int, row: int) -> str:
        """Move a unit actor live on the 5x7 UE 5.9 diorama grid inside an undoable transaction."""
        actor_sub, _, _ = _get_subsystems()
        target = next(
            (a for a in actor_sub.get_all_level_actors() if a.get_actor_label() == actor_label),
            None,
        )
        if target is None:
            raise ValueError(f"Actor not found in active level: {actor_label}")
        dest = grid_to_world_cm(int(col), int(row), 0.0)
        with unreal.ScopedEditorTransaction(f"AegisForge Move {actor_label} -> ({col},{row})"):
            target.set_actor_location(unreal.Vector(*dest), False, False)
        return json.dumps(
            {"actor_label": actor_label, "grid_xy": [int(col), int(row)], "world_cm": dest},
            ensure_ascii=False,
        )

    @toolset_registry.tool_call(mode=unreal.ToolAccessMode.WRITE)
    @staticmethod
    def sync_board_snapshot(snapshot_json: str) -> str:
        """Single-RPC live sync of all units (move/spawn/hide dead), danger telegraphs, gold stash, and elemental burst FX."""
        data = json.loads(snapshot_json) if isinstance(snapshot_json, str) else dict(snapshot_json)
        actor_sub, asset_sub, _ = _get_subsystems()
        all_actors = {a.get_actor_label(): a for a in actor_sub.get_all_level_actors()}
        moved = 0
        spawned = 0

        with unreal.ScopedEditorTransaction("AegisForge Live Board Sync"):
            # 1. Sync units (move living, spawn missing like Room 2 Boss, bury dead below plinth)
            for u in data.get("units", []):
                label = str(u["label"])
                alive = bool(u.get("alive", True))
                col = int(u["col"])
                row = int(u["row"])
                yaw = float(u.get("yaw", 0.0))
                kind = str(u.get("kind", "ENEMY_CULTIST"))

                actor = all_actors.get(label)
                if actor is None and alive:
                    mesh_kind, color, rough = UNIT_KIND_SPECS.get(
                        kind, ("ENEMY_CULTIST", [0.74, 0.18, 0.16, 1.0], 0.55)
                    )
                    sm = _build_sculpted_mesh(asset_sub, mesh_kind, f"/Game/AegisForge/Meshes/SM_{mesh_kind}")
                    mi = _ensure_material_instance(
                        asset_sub, "/Game/AegisForge/Materials", f"MI_{label}", color, rough
                    )
                    actor = _spawn_tagged_mesh_actor(
                        actor_sub,
                        sm,
                        mi,
                        label,
                        grid_to_world_cm(col, row, 0.0),
                        ["AegisUnit", label],
                        yaw_deg=yaw,
                    )
                    all_actors[label] = actor
                    spawned += 1
                elif actor is not None:
                    z_cm = 0.0 if alive else -260.0
                    dest = grid_to_world_cm(col, row, z_cm)
                    actor.set_actor_location(unreal.Vector(*dest), False, False)
                    actor.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=0.0, yaw=yaw), False)
                    moved += 1

            # 2. Sync optional Gold Stash lure on the board
            gold = data.get("gold_stash")
            _destroy_by_label(actor_sub, "LOOT_GoldStash")
            if isinstance(gold, dict) and gold.get("active", False):
                sm_g = _build_sculpted_mesh(asset_sub, "GOLD_STASH", "/Game/AegisForge/Meshes/SM_GOLD_STASH")
                mi_g = _ensure_material_instance(
                    asset_sub, "/Game/AegisForge/Materials", "MI_GoldStash", [0.98, 0.80, 0.22, 1.0], 0.18
                )
                _spawn_tagged_mesh_actor(
                    actor_sub,
                    sm_g,
                    mi_g,
                    "LOOT_GoldStash",
                    grid_to_world_cm(int(gold["col"]), int(gold["row"]), 0.0),
                    ["AegisLoot", "LOOT_GoldStash"],
                )

            # 3. Sync Enemy Intent Danger Telegraphs (red tile frames)
            _destroy_by_prefix(actor_sub, "TELEGRAPH_")
            telegraphs = data.get("telegraphs", [])
            if telegraphs:
                sm_t = _build_sculpted_mesh(asset_sub, "TELEGRAPH_TILE", "/Game/AegisForge/Meshes/SM_TelegraphTile")
                mi_t = _ensure_material_instance(
                    asset_sub, "/Game/AegisForge/Materials", "MI_DangerTelegraph", [0.96, 0.16, 0.12, 1.0], 0.20
                )
                for idx, tg in enumerate(telegraphs):
                    _spawn_tagged_mesh_actor(
                        actor_sub,
                        sm_t,
                        mi_t,
                        f"TELEGRAPH_{idx}_{tg['col']}_{tg['row']}",
                        grid_to_world_cm(int(tg["col"]), int(tg["row"]), 0.0),
                        ["AegisTelegraph"],
                    )

            # 4. Sync Transient Elemental Burst Rings (Fire / Electro / Frost / Gold)
            _destroy_by_prefix(actor_sub, "FX_BURST_")
            fx_list = data.get("fx_bursts", [])
            if fx_list:
                sm_fx = _build_sculpted_mesh(asset_sub, "BURST_RING", "/Game/AegisForge/Meshes/SM_BurstRing")
                palette = {
                    "FIRE": ("MI_FX_Fire", [1.0, 0.38, 0.08, 1.0]),
                    "ELECTRO": ("MI_FX_Electro", [0.35, 0.82, 1.0, 1.0]),
                    "FROST": ("MI_FX_Frost", [0.46, 0.90, 1.0, 1.0]),
                    "GOLD": ("MI_FX_Gold", [1.0, 0.82, 0.24, 1.0]),
                }
                for idx, fx in enumerate(fx_list):
                    elem = str(fx.get("element", "FIRE")).upper()
                    mi_name, rgba = palette.get(elem, palette["FIRE"])
                    mi_fx = _ensure_material_instance(
                        asset_sub, "/Game/AegisForge/Materials", mi_name, rgba, 0.15
                    )
                    _spawn_tagged_mesh_actor(
                        actor_sub,
                        sm_fx,
                        mi_fx,
                        f"FX_BURST_{idx}_{elem}",
                        grid_to_world_cm(int(fx["col"]), int(fx["row"]), 0.0),
                        ["AegisFX", elem],
                    )

        return json.dumps(
            {
                "moved": moved,
                "spawned": spawned,
                "telegraph_count": len(telegraphs),
                "fx_count": len(fx_list),
            },
            ensure_ascii=False,
        )

    @toolset_registry.tool_call(mode=unreal.ToolAccessMode.WRITE)
    @staticmethod
    def switch_camera_preset(camera_label: str = "CAM_Isometric_Diorama") -> str:
        """Snap the active UE 5.9 Level Editor viewport to a named diorama camera."""
        actor_sub, _, _ = _get_subsystems()
        cam = next(
            (a for a in actor_sub.get_all_level_actors() if a.get_actor_label() == camera_label),
            None,
        )
        if cam is None:
            raise ValueError(f"Camera actor not found: {camera_label}")
        ue_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
        loc = cam.get_actor_location()
        rot = cam.get_actor_rotation()
        ue_sub.set_level_viewport_camera_info(loc, rot)
        return json.dumps(
            {
                "camera_label": camera_label,
                "location": [round(loc.x, 1), round(loc.y, 1), round(loc.z, 1)],
                "rotation": [round(rot.pitch, 1), round(rot.yaw, 1), round(rot.roll, 1)],
            },
            ensure_ascii=False,
        )

    @toolset_registry.tool_call(mode=unreal.ToolAccessMode.WRITE)
    @staticmethod
    def spawn_forged_relic_pedestal(relic_name: str, share_code: str, col: int = 3, row: int = 3) -> str:
        """Spawn a gleaming Forged Brass Relic Pedestal live in the UE 5.9 viewport when Pact Forge compiles a relic."""
        actor_sub, asset_sub, _ = _get_subsystems()
        safe_code = "".join(ch for ch in share_code if ch.isalnum() or ch == "_")
        label = f"RELIC_FORGED_{safe_code}"
        with unreal.ScopedEditorTransaction(f"AegisForge Spawn Relic {share_code}"):
            sm = _build_sculpted_mesh(
                asset_sub, "RELIC_PEDESTAL", "/Game/AegisForge/Meshes/SM_ForgedRelicPedestal"
            )
            mi = _ensure_material_instance(
                asset_sub,
                "/Game/AegisForge/Materials",
                "MI_ForgedRelicGold",
                [0.98, 0.78, 0.24, 1.0],
                0.18,
            )
            actor = _spawn_tagged_mesh_actor(
                actor_sub,
                sm,
                mi,
                label,
                grid_to_world_cm(int(col), int(row), 0.0),
                ["AegisForgedRelic", share_code, relic_name],
            )
        return json.dumps(
            {"label": actor.get_actor_label(), "relic_name": relic_name, "share_code": share_code},
            ensure_ascii=False,
        )

    @toolset_registry.tool_call(mode=unreal.ToolAccessMode.WRITE)
    @staticmethod
    def hot_reload_datatable_json(
        asset_path: str,
        json_file_path: str,
        merge_existing: bool = True,
        save_after: bool = True,
    ) -> str:
        """Hot-reload a UDataTable from disk JSON using Export-Merge-Fill to preserve Blueprint Struct GUID keys."""
        _, asset_sub, _ = _get_subsystems()
        if not os.path.isfile(json_file_path):
            raise FileNotFoundError(f"JSON file not found: {json_file_path}")
        dt = asset_sub.load_asset(asset_path)
        if not isinstance(dt, unreal.DataTable):
            raise ValueError(f"Asset is not a UDataTable: {asset_path}")

        pre_snapshot = unreal.DataTableFunctionLibrary.export_data_table_to_json_string(dt) or "[]"
        with open(json_file_path, "r", encoding="utf-8") as fh:
            incoming_rows = json.load(fh)

        with unreal.ScopedEditorTransaction(f"AegisForge HotReload {asset_path}"):
            if merge_existing:
                existing_rows = json.loads(pre_snapshot) if pre_snapshot.strip() else []
                by_name = {r.get("Name"): r for r in existing_rows if isinstance(r, dict)}
                for row in incoming_rows:
                    if isinstance(row, dict) and "Name" in row:
                        by_name[row["Name"]] = {**by_name.get(row["Name"], {}), **row}
                merged_payload = json.dumps(list(by_name.values()), ensure_ascii=False)
                ok = unreal.DataTableFunctionLibrary.fill_data_table_from_json_string(
                    dt, merged_payload
                )
            else:
                ok = unreal.DataTableFunctionLibrary.fill_data_table_from_json_file(
                    dt, json_file_path
                )
            if not ok:
                raise RuntimeError(f"Failed to fill DataTable {asset_path}")

        saved = asset_sub.save_loaded_asset(dt, only_if_is_dirty=False) if save_after else False
        return json.dumps(
            {
                "asset_path": asset_path,
                "pre_snapshot_len": len(pre_snapshot),
                "incoming_count": len(incoming_rows),
                "reloaded": True,
                "saved": saved,
            },
            ensure_ascii=False,
        )


@unreal.uclass()
class AegisRemoteAutomationBridge(unreal.Object):
    """Whitelisted CDO bridge callable from UE 5.9 Remote Control (:30010)."""

    @unreal.ufunction(static=True, params=[str, int, int], ret=str)
    def move_unit_to_grid(actor_label: str, col: int, row: int) -> str:
        return AegisForgeToolset.move_unit_to_grid(actor_label, col, row)

    @unreal.ufunction(static=True, params=[str], ret=str)
    def sync_board_snapshot(snapshot_json: str) -> str:
        return AegisForgeToolset.sync_board_snapshot(snapshot_json)

    @unreal.ufunction(static=True, params=[str], ret=str)
    def switch_camera_preset(camera_label: str) -> str:
        return AegisForgeToolset.switch_camera_preset(camera_label)

    @unreal.ufunction(static=True, params=[str, str, int, int], ret=str)
    def spawn_forged_relic(relic_name: str, share_code: str, col: int, row: int) -> str:
        return AegisForgeToolset.spawn_forged_relic_pedestal(relic_name, share_code, col, row)

    @unreal.ufunction(static=True, params=[str, str], ret=bool)
    def reload_and_save_table(asset_path: str, json_path: str) -> bool:
        try:
            AegisForgeToolset.hot_reload_datatable_json(asset_path, json_path, True, True)
            return True
        except Exception as exc:
            unreal.log_error(f"[AegisRemoteAutomationBridge] reload failed: {exc}")
            return False

    @unreal.ufunction(static=True, params=[str], ret=str)
    def export_chamber_json(chamber_id: str) -> str:
        return AegisForgeToolset.export_chamber_semantic_graph(chamber_id)
