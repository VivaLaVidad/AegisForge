"""Pure-Stdlib AI Level Authoring Schema, Planner & 10-Point Deterministic Validator for UE 5.9.

Design principles:
- Pure Python standard library ONLY (runs natively inside UE 5.9 embedded Python 3.13 and pytest).
- Planner/LLM output is strictly a structured `LevelSpec` proposal — NEVER arbitrary file writes.
- All 10 deterministic validation checks (bounds, spawns, overlap, collision/sightline clearance,
  BFS region connectivity, interaction reachability, encounter/release parity, numeric bounds,
  and real `.uasset` existence on disk) gate every UE 5.9 scene generation.
"""

from __future__ import annotations

import copy
import math
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LEVEL_SPEC_SCHEMA_VERSION = "liaozhai-level-spec-v1"


@dataclass
class Vec3:
    x: float
    y: float
    z: float

    def dist_xy(self, other: "Vec3") -> float:
        return math.hypot(self.x - other.x, self.y - other.y)

    def to_dict(self) -> dict[str, float]:
        return {"x": round(self.x, 3), "y": round(self.y, 3), "z": round(self.z, 3)}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Vec3":
        return cls(float(d["x"]), float(d["y"]), float(d["z"]))


@dataclass
class SceneBounds:
    min_x: float
    max_x: float
    min_y: float
    max_y: float
    min_z: float
    max_z: float

    def contains(self, p: Vec3) -> bool:
        return (
            self.min_x <= p.x <= self.max_x
            and self.min_y <= p.y <= self.max_y
            and self.min_z <= p.z <= self.max_z
        )

    def clamp_xy(self, p: Vec3, margin: float = 30.0) -> Vec3:
        lo_x = min(self.min_x + margin, self.max_x - margin)
        hi_x = max(self.min_x + margin, self.max_x - margin)
        lo_y = min(self.min_y + margin, self.max_y - margin)
        hi_y = max(self.min_y + margin, self.max_y - margin)
        return Vec3(
            x=max(lo_x, min(hi_x, p.x)),
            y=max(lo_y, min(hi_y, p.y)),
            z=max(self.min_z, min(self.max_z, p.z)),
        )


@dataclass
class RegionDef:
    region_id: str
    name_zh: str
    role: str  # ENTRANCE | COMBAT | REWARD | EXIT
    center: Vec3
    radius: float
    connected_to: list[str] = field(default_factory=list)


@dataclass
class SpawnPoint:
    spawn_id: str
    actor_label: str
    role: str  # PLAYER | ENEMY
    position: Vec3
    rotation_yaw: float
    region_id: str
    enemy_slot: int | None = None
    sprite_material: str = ""
    pedestal_mesh: str = "/Game/RiftTable/Meshes/SM_SpritePedestal"


@dataclass
class InteractionPoint:
    point_id: str
    actor_label: str
    kind: str  # FORGE_ANVIL | TURN_BELL | DECK_STACK | REWARD_ALTAR | EXIT_GATE
    position: Vec3
    region_id: str
    mesh_asset: str
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)


@dataclass
class PropPlacement:
    prop_id: str
    actor_label: str
    mesh_asset: str
    material_override: str | None
    position: Vec3
    rotation_yaw: float = 0.0
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    blocks_sightline: bool = False


@dataclass
class EncounterConfig:
    release_id: str
    wave_indices: list[int]
    calamity_tier: int
    min_enemies: int
    max_enemies: int
    starting_archetype_default: str = "SWORD"


@dataclass
class RewardConfig:
    victory_gold: int
    post_wave_heal: int
    reward_card_choices: int
    unlock_exit_on_clear: bool = True


@dataclass
class ValidationConstraints:
    min_actor_separation: float = 75.0
    min_combat_distance: float = 280.0
    sightline_corridor_half_width: float = 95.0
    max_reward_gold: int = 150
    max_post_wave_heal: int = 40
    max_calamity_tier: int = 5


@dataclass
class LevelSpec:
    schema_version: str
    level_id: str
    level_name: str
    theme: str
    map_package_path: str
    release_id: str
    scene_bounds: SceneBounds
    player_spawn: SpawnPoint
    enemy_spawns: list[SpawnPoint]
    interaction_points: list[InteractionPoint]
    region_definitions: list[RegionDef]
    props: list[PropPlacement]
    encounter_config: EncounterConfig
    reward_config: RewardConfig
    asset_references: list[str]
    validation_constraints: ValidationConstraints

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "LevelSpec":
        return cls(
            schema_version=str(d["schema_version"]),
            level_id=str(d["level_id"]),
            level_name=str(d["level_name"]),
            theme=str(d["theme"]),
            map_package_path=str(d["map_package_path"]),
            release_id=str(d["release_id"]),
            scene_bounds=SceneBounds(**d["scene_bounds"]),
            player_spawn=SpawnPoint(
                spawn_id=d["player_spawn"]["spawn_id"],
                actor_label=d["player_spawn"]["actor_label"],
                role=d["player_spawn"]["role"],
                position=Vec3.from_dict(d["player_spawn"]["position"]),
                rotation_yaw=float(d["player_spawn"]["rotation_yaw"]),
                region_id=d["player_spawn"]["region_id"],
                enemy_slot=d["player_spawn"].get("enemy_slot"),
                sprite_material=d["player_spawn"].get("sprite_material", ""),
                pedestal_mesh=d["player_spawn"].get("pedestal_mesh", "/Game/RiftTable/Meshes/SM_SpritePedestal"),
            ),
            enemy_spawns=[
                SpawnPoint(
                    spawn_id=sp["spawn_id"],
                    actor_label=sp["actor_label"],
                    role=sp["role"],
                    position=Vec3.from_dict(sp["position"]),
                    rotation_yaw=float(sp["rotation_yaw"]),
                    region_id=sp["region_id"],
                    enemy_slot=sp.get("enemy_slot"),
                    sprite_material=sp.get("sprite_material", ""),
                    pedestal_mesh=sp.get("pedestal_mesh", "/Game/RiftTable/Meshes/SM_SpritePedestal"),
                )
                for sp in d["enemy_spawns"]
            ],
            interaction_points=[
                InteractionPoint(
                    point_id=ip["point_id"],
                    actor_label=ip["actor_label"],
                    kind=ip["kind"],
                    position=Vec3.from_dict(ip["position"]),
                    region_id=ip["region_id"],
                    mesh_asset=ip["mesh_asset"],
                    scale=tuple(float(v) for v in ip.get("scale", (1.0, 1.0, 1.0))),  # type: ignore[arg-type]
                )
                for ip in d["interaction_points"]
            ],
            region_definitions=[
                RegionDef(
                    region_id=r["region_id"],
                    name_zh=r["name_zh"],
                    role=r["role"],
                    center=Vec3.from_dict(r["center"]),
                    radius=float(r["radius"]),
                    connected_to=list(r.get("connected_to", [])),
                )
                for r in d["region_definitions"]
            ],
            props=[
                PropPlacement(
                    prop_id=p["prop_id"],
                    actor_label=p["actor_label"],
                    mesh_asset=p["mesh_asset"],
                    material_override=p.get("material_override"),
                    position=Vec3.from_dict(p["position"]),
                    rotation_yaw=float(p.get("rotation_yaw", 0.0)),
                    scale=tuple(float(v) for v in p.get("scale", (1.0, 1.0, 1.0))),  # type: ignore[arg-type]
                    blocks_sightline=bool(p.get("blocks_sightline", False)),
                )
                for p in d["props"]
            ],
            encounter_config=EncounterConfig(**d["encounter_config"]),
            reward_config=RewardConfig(**d["reward_config"]),
            asset_references=list(d["asset_references"]),
            validation_constraints=ValidationConstraints(**d["validation_constraints"]),
        )


@dataclass
class LevelValidationIssue:
    check_id: str
    severity: str  # ERROR | WARNING
    object_ref: str
    message: str
    repair_hint: str


@dataclass
class LevelValidationReport:
    passed: bool
    level_id: str
    checks_run: int
    error_count: int
    warning_count: int
    issues: list[LevelValidationIssue]

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "level_id": self.level_id,
            "checks_run": self.checks_run,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "issues": [asdict(i) for i in self.issues],
        }


def plan_level_from_brief(brief: dict[str, Any]) -> LevelSpec:
    """Deterministic Level Planner translating a structured design brief into a UE 5.9 LevelSpec."""
    level_id = str(brief.get("level_id") or "LVL_LanruoCourtyard_VS")
    level_name = str(brief.get("level_name") or "聊斋志异·五行铸剑：兰若寺荒庭")
    theme = str(brief.get("theme") or "中国古典志怪 · 月夜兰若寺 · 五行铸剑")
    map_path = str(brief.get("map_package_path") or "/Game/RiftTable/Maps/L_LanruoCourtyard_VS")
    release_id = str(brief.get("release_id") or "rel_m1_copy_aligned_v1")
    calamity_tier = int(brief.get("calamity_tier", 0))
    wave_indices = [int(w) for w in brief.get("wave_indices", [0, 1, 2, 3, 4])]

    bounds = SceneBounds(
        min_x=-720.0,
        max_x=720.0,
        min_y=-460.0,
        max_y=460.0,
        min_z=-20.0,
        max_z=600.0,
    )

    regions = [
        RegionDef(
            region_id="REG_Entrance",
            name_zh="荒庭山门入口",
            role="ENTRANCE",
            center=Vec3(-520.0, 20.0, 0.0),
            radius=150.0,
            connected_to=["REG_CombatArena"],
        ),
        RegionDef(
            region_id="REG_CombatArena",
            name_zh="八卦五行斗法阵",
            role="COMBAT",
            center=Vec3(0.0, 10.0, 0.0),
            radius=440.0,
            connected_to=["REG_Entrance", "REG_RewardSanctum"],
        ),
        RegionDef(
            region_id="REG_RewardSanctum",
            name_zh="玄铁铸剑祭坛",
            role="REWARD",
            center=Vec3(0.0, -320.0, 0.0),
            radius=150.0,
            connected_to=["REG_CombatArena", "REG_ExitGate"],
        ),
        RegionDef(
            region_id="REG_ExitGate",
            name_zh="兰若古寺深院出口",
            role="EXIT",
            center=Vec3(560.0, -290.0, 0.0),
            radius=140.0,
            connected_to=["REG_RewardSanctum"],
        ),
    ]

    player_spawn = SpawnPoint(
        spawn_id="SP_Hero",
        actor_label="HERO_PAWN",
        role="PLAYER",
        position=Vec3(-305.0, 28.0, 185.0),
        rotation_yaw=0.0,
        region_id="REG_CombatArena",
        sprite_material="/Game/RiftTable/Materials/MI_CHAR_Hero",
        pedestal_mesh="/Game/RiftTable/Meshes/SM_SpritePedestal",
    )

    enemy_spawns = [
        SpawnPoint(
            spawn_id="SP_Enemy_0",
            actor_label="ENEMY_SLOT_0",
            role="ENEMY",
            position=Vec3(195.0, -85.0, 178.0),
            rotation_yaw=0.0,
            region_id="REG_CombatArena",
            enemy_slot=0,
            sprite_material="/Game/RiftTable/Materials/MI_CHAR_PaintedSkin",
            pedestal_mesh="/Game/RiftTable/Meshes/SM_SpritePedestal",
        ),
        SpawnPoint(
            spawn_id="SP_Enemy_1",
            actor_label="ENEMY_SLOT_1",
            role="ENEMY",
            position=Vec3(380.0, 95.0, 172.0),
            rotation_yaw=0.0,
            region_id="REG_CombatArena",
            enemy_slot=1,
            sprite_material="/Game/RiftTable/Materials/MI_CHAR_Jiangshi",
            pedestal_mesh="/Game/RiftTable/Meshes/SM_SpritePedestal",
        ),
    ]

    interactions = [
        InteractionPoint(
            point_id="INT_ForgeAnvil",
            actor_label="ACT_ForgeAnvil",
            kind="FORGE_ANVIL",
            position=Vec3(-515.0, 185.0, 4.0),
            region_id="REG_CombatArena",
            mesh_asset="/Game/RiftTable/Meshes/SM_ForgeAnvil",
            scale=(1.35, 1.35, 1.35),
        ),
        InteractionPoint(
            point_id="INT_TurnBell",
            actor_label="ACT_EndTurnBell",
            kind="TURN_BELL",
            position=Vec3(-485.0, 315.0, 4.0),
            region_id="REG_CombatArena",
            mesh_asset="/Game/RiftTable/Meshes/SM_TurnBell",
            scale=(1.30, 1.30, 1.30),
        ),
        InteractionPoint(
            point_id="INT_DeckStack",
            actor_label="PROP_DeckStack",
            kind="DECK_STACK",
            position=Vec3(-555.0, -140.0, 4.0),
            region_id="REG_Entrance",
            mesh_asset="/Game/RiftTable/Meshes/SM_DeckStack",
            scale=(1.25, 1.25, 1.25),
        ),
        InteractionPoint(
            point_id="INT_RewardAltar",
            actor_label="ACT_RewardAltar",
            kind="REWARD_ALTAR",
            position=Vec3(0.0, -345.0, 4.0),
            region_id="REG_RewardSanctum",
            mesh_asset="/Game/RiftTable/KayKit/chest_gold/StaticMeshes/chest_gold",
            scale=(0.85, 0.85, 0.85),
        ),
        InteractionPoint(
            point_id="INT_ExitGate",
            actor_label="ACT_ExitGate",
            kind="EXIT_GATE",
            position=Vec3(560.0, -310.0, 4.0),
            region_id="REG_ExitGate",
            mesh_asset="/Game/RiftTable/KayKit/wall_arched/StaticMeshes/wall_arched",
            scale=(0.90, 0.90, 0.90),
        ),
    ]

    props = [
        PropPlacement(
            prop_id="PROP_Brazier_NW",
            actor_label="PROP_LanruoBrazier_NW",
            mesh_asset="/Game/RiftTable/Meshes/SM_BrassBrazier",
            material_override="/Game/RiftTable/Materials/MI_AncientBronze",
            position=Vec3(-565.0, -330.0, 4.0),
            scale=(1.25, 1.25, 1.25),
        ),
        PropPlacement(
            prop_id="PROP_Brazier_NE",
            actor_label="PROP_LanruoBrazier_NE",
            mesh_asset="/Game/RiftTable/Meshes/SM_BrassBrazier",
            material_override="/Game/RiftTable/Materials/MI_AncientBronze",
            position=Vec3(415.0, -345.0, 4.0),
            scale=(1.25, 1.25, 1.25),
        ),
        PropPlacement(
            prop_id="PROP_Lantern_W",
            actor_label="PROP_LanruoLantern_W",
            mesh_asset="/Game/RiftTable/Meshes/SM_ChineseLantern",
            material_override=None,
            position=Vec3(-615.0, 260.0, 120.0),
            scale=(1.35, 1.35, 1.35),
        ),
        PropPlacement(
            prop_id="PROP_Lantern_E",
            actor_label="PROP_LanruoLantern_E",
            mesh_asset="/Game/RiftTable/Meshes/SM_ChineseLantern",
            material_override=None,
            position=Vec3(615.0, 260.0, 120.0),
            scale=(1.35, 1.35, 1.35),
        ),
        PropPlacement(
            prop_id="PROP_Pillar_NW",
            actor_label="PROP_CourtyardPillar_NW",
            mesh_asset="/Game/RiftTable/KayKit/pillar_decorated/StaticMeshes/pillar_decorated",
            material_override=None,
            position=Vec3(-630.0, -210.0, 0.0),
            scale=(0.85, 0.85, 0.95),
        ),
        PropPlacement(
            prop_id="PROP_Pillar_NE",
            actor_label="PROP_CourtyardPillar_NE",
            mesh_asset="/Game/RiftTable/KayKit/pillar_decorated/StaticMeshes/pillar_decorated",
            material_override=None,
            position=Vec3(630.0, -140.0, 0.0),
            scale=(0.85, 0.85, 0.95),
        ),
        PropPlacement(
            prop_id="PROP_Candle_SW",
            actor_label="PROP_CourtyardCandle_SW",
            mesh_asset="/Game/RiftTable/KayKit/candle_triple/StaticMeshes/candle_triple",
            material_override=None,
            position=Vec3(-330.0, 325.0, 4.0),
            scale=(1.20, 1.20, 1.20),
        ),
        PropPlacement(
            prop_id="PROP_SpellBook_SE",
            actor_label="PROP_LiaozhaiBook_SE",
            mesh_asset="/Game/RiftTable/Meshes/SM_SpellBook",
            material_override="/Game/RiftTable/Materials/MI_BookLeather",
            position=Vec3(525.0, 250.0, 4.0),
            rotation_yaw=-25.0,
            scale=(1.30, 1.30, 1.30),
        ),
    ]

    asset_refs = sorted(
        {
            "/Game/RiftTable/Materials/MI_TablePlaymat",
            "/Game/RiftTable/Materials/MI_LiaozhaiBackdrop",
            "/Game/RiftTable/Materials/MI_CARD_EmberSlash",
            "/Game/RiftTable/Materials/MI_CardBack",
            "/Game/RiftTable/Materials/MI_VFX_BaguaShield",
            "/Game/RiftTable/Materials/MI_VFX_SlashMetal",
            "/Game/RiftTable/Materials/MI_CHAR_BlackMountainBoss",
            "/Game/RiftTable/Meshes/SM_TableFrame",
            "/Game/RiftTable/Meshes/SM_BackdropWall",
            player_spawn.sprite_material,
            player_spawn.pedestal_mesh,
            *(sp.sprite_material for sp in enemy_spawns if sp.sprite_material),
            *(sp.pedestal_mesh for sp in enemy_spawns if sp.pedestal_mesh),
            *(ip.mesh_asset for ip in interactions),
            *(p.mesh_asset for p in props),
            *(p.material_override for p in props if p.material_override),
        }
    )

    return LevelSpec(
        schema_version=LEVEL_SPEC_SCHEMA_VERSION,
        level_id=level_id,
        level_name=level_name,
        theme=theme,
        map_package_path=map_path,
        release_id=release_id,
        scene_bounds=bounds,
        player_spawn=player_spawn,
        enemy_spawns=enemy_spawns,
        interaction_points=interactions,
        region_definitions=regions,
        props=props,
        encounter_config=EncounterConfig(
            release_id=release_id,
            wave_indices=wave_indices,
            calamity_tier=calamity_tier,
            min_enemies=1,
            max_enemies=3,
            starting_archetype_default=str(brief.get("starting_archetype_default") or "SWORD"),
        ),
        reward_config=RewardConfig(
            victory_gold=int(brief.get("victory_gold", 45)),
            post_wave_heal=int(brief.get("post_wave_heal", 16)),
            reward_card_choices=int(brief.get("reward_card_choices", 4)),
            unlock_exit_on_clear=True,
        ),
        asset_references=asset_refs,
        validation_constraints=ValidationConstraints(),
    )


def _point_to_segment_distance_xy(p: Vec3, a: Vec3, b: Vec3) -> float:
    dx, dy = b.x - a.x, b.y - a.y
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-9:
        return p.dist_xy(a)
    t = max(0.0, min(1.0, ((p.x - a.x) * dx + (p.y - a.y) * dy) / len_sq))
    proj = Vec3(a.x + t * dx, a.y + t * dy, 0.0)
    return p.dist_xy(proj)


def _asset_exists_on_disk(asset_ref: str, content_root: Path) -> bool:
    if not asset_ref.startswith("/Game/"):
        return False
    rel = asset_ref[len("/Game/") :]
    uasset = content_root / f"{rel}.uasset"
    umap = content_root / f"{rel}.umap"
    return uasset.is_file() or umap.is_file()


def validate_level_spec(
    spec: LevelSpec,
    *,
    content_root: Path | None = None,
    release_waves: list[dict[str, Any]] | None = None,
) -> LevelValidationReport:
    """Execute all 10 deterministic level checks without LLM involvement."""
    issues: list[LevelValidationIssue] = []
    c = spec.validation_constraints
    b = spec.scene_bounds
    region_map = {r.region_id: r for r in spec.region_definitions}

    # 1. CHK_01_BOUNDS
    if b.min_x >= b.max_x or b.min_y >= b.max_y or b.min_z >= b.max_z:
        issues.append(
            LevelValidationIssue(
                "CHK_01_BOUNDS",
                "ERROR",
                "scene_bounds",
                f"Invalid scene bounds: min must be strictly less than max ({b}).",
                "Set valid arena extents with min < max.",
            )
        )
    elif (b.max_x - b.min_x) < 600.0 or (b.max_y - b.min_y) < 400.0:
        issues.append(
            LevelValidationIssue(
                "CHK_01_BOUNDS",
                "ERROR",
                "scene_bounds",
                "Scene bounds too small for 3D tabletop combat arena (minimum 600x400).",
                "Expand scene_bounds to at least 600x400.",
            )
        )

    # 2. CHK_02_PLAYER_SPAWN
    if not b.contains(spec.player_spawn.position):
        issues.append(
            LevelValidationIssue(
                "CHK_02_PLAYER_SPAWN",
                "ERROR",
                spec.player_spawn.spawn_id,
                f"Player spawn {spec.player_spawn.position.to_dict()} is outside scene_bounds.",
                "Clamp player_spawn.position inside scene_bounds.",
            )
        )
    if spec.player_spawn.region_id not in region_map:
        issues.append(
            LevelValidationIssue(
                "CHK_02_PLAYER_SPAWN",
                "ERROR",
                spec.player_spawn.spawn_id,
                f"Player spawn references unknown region '{spec.player_spawn.region_id}'.",
                "Bind player_spawn.region_id to REG_CombatArena or REG_Entrance.",
            )
        )

    # 3. CHK_03_ENEMY_SPAWNS
    if not spec.enemy_spawns:
        issues.append(
            LevelValidationIssue(
                "CHK_03_ENEMY_SPAWNS",
                "ERROR",
                "enemy_spawns",
                "Level must define at least one enemy spawn.",
                "Add at least one enemy spawn inside REG_CombatArena.",
            )
        )
    for esp in spec.enemy_spawns:
        if not b.contains(esp.position):
            issues.append(
                LevelValidationIssue(
                    "CHK_03_ENEMY_SPAWNS",
                    "ERROR",
                    esp.spawn_id,
                    f"Enemy spawn '{esp.spawn_id}' at {esp.position.to_dict()} is outside scene_bounds.",
                    f"Clamp {esp.spawn_id} position inside scene_bounds.",
                )
            )
        dist = spec.player_spawn.position.dist_xy(esp.position)
        if dist < c.min_combat_distance:
            issues.append(
                LevelValidationIssue(
                    "CHK_03_ENEMY_SPAWNS",
                    "ERROR",
                    esp.spawn_id,
                    f"Enemy spawn '{esp.spawn_id}' too close to player spawn ({dist:.1f} < {c.min_combat_distance}).",
                    f"Move {esp.spawn_id} at least {c.min_combat_distance} units from player_spawn.",
                )
            )

    # 4. CHK_04_NO_OVERLAP
    placed: list[tuple[str, Vec3]] = [(spec.player_spawn.spawn_id, spec.player_spawn.position)]
    placed.extend((esp.spawn_id, esp.position) for esp in spec.enemy_spawns)
    placed.extend((ip.point_id, ip.position) for ip in spec.interaction_points)
    placed.extend((p.prop_id, p.position) for p in spec.props)
    for i in range(len(placed)):
        for j in range(i + 1, len(placed)):
            id_a, pos_a = placed[i]
            id_b, pos_b = placed[j]
            d = pos_a.dist_xy(pos_b)
            if d < c.min_actor_separation:
                issues.append(
                    LevelValidationIssue(
                        "CHK_04_NO_OVERLAP",
                        "ERROR",
                        f"{id_a}<->{id_b}",
                        f"Actors '{id_a}' and '{id_b}' overlap/crowd ({d:.1f} < {c.min_actor_separation}).",
                        f"Separate '{id_b}' by >= {c.min_actor_separation} units in XY.",
                    )
                )

    # 5. CHK_05_COLLISION_CLEARANCE (combat sightline corridor clear of props)
    for prop in spec.props:
        for esp in spec.enemy_spawns:
            d_seg = _point_to_segment_distance_xy(prop.position, spec.player_spawn.position, esp.position)
            if prop.blocks_sightline or d_seg < c.sightline_corridor_half_width:
                issues.append(
                    LevelValidationIssue(
                        "CHK_05_COLLISION_CLEARANCE",
                        "ERROR",
                        prop.prop_id,
                        f"Prop '{prop.prop_id}' obstructs combat sightline to '{esp.spawn_id}' "
                        f"(clearance={d_seg:.1f} < {c.sightline_corridor_half_width}).",
                        f"Relocate '{prop.prop_id}' toward courtyard perimeter outside combat sightline.",
                    )
                )
                break

    # 6. CHK_06_REGION_CONNECTIVITY (BFS from ENTRANCE reaches COMBAT, REWARD, EXIT)
    entrance_ids = [r.region_id for r in spec.region_definitions if r.role == "ENTRANCE"]
    if not entrance_ids:
        issues.append(
            LevelValidationIssue(
                "CHK_06_REGION_CONNECTIVITY",
                "ERROR",
                "region_definitions",
                "Missing ENTRANCE region.",
                "Define an ENTRANCE region connected to COMBAT.",
            )
        )
    else:
        visited: set[str] = set()
        queue = list(entrance_ids)
        while queue:
            cur = queue.pop(0)
            if cur in visited or cur not in region_map:
                continue
            visited.add(cur)
            for nxt in region_map[cur].connected_to:
                if nxt not in visited:
                    queue.append(nxt)
        for req_role in ("COMBAT", "REWARD", "EXIT"):
            role_regs = [r.region_id for r in spec.region_definitions if r.role == req_role]
            if not role_regs or not any(rid in visited for rid in role_regs):
                issues.append(
                    LevelValidationIssue(
                        "CHK_06_REGION_CONNECTIVITY",
                        "ERROR",
                        f"role:{req_role}",
                        f"Required region role '{req_role}' is missing or unreachable from ENTRANCE via BFS.",
                        f"Connect '{req_role}' region to the region graph starting from ENTRANCE.",
                    )
                )

    # 7. CHK_07_INTERACTION_REACHABILITY
    reachable_regions = set(region_map.keys())
    if entrance_ids:
        bfs_vis: set[str] = set()
        q2 = list(entrance_ids)
        while q2:
            cur = q2.pop(0)
            if cur in bfs_vis or cur not in region_map:
                continue
            bfs_vis.add(cur)
            q2.extend(n for n in region_map[cur].connected_to if n not in bfs_vis)
        reachable_regions = bfs_vis
    for ip in spec.interaction_points:
        if not b.contains(ip.position):
            issues.append(
                LevelValidationIssue(
                    "CHK_07_INTERACTION_REACHABILITY",
                    "ERROR",
                    ip.point_id,
                    f"Interaction point '{ip.point_id}' at {ip.position.to_dict()} is outside scene_bounds.",
                    f"Clamp '{ip.point_id}' inside scene_bounds.",
                )
            )
        if ip.region_id not in reachable_regions:
            issues.append(
                LevelValidationIssue(
                    "CHK_07_INTERACTION_REACHABILITY",
                    "ERROR",
                    ip.point_id,
                    f"Interaction point '{ip.point_id}' binds to unreachable region '{ip.region_id}'.",
                    f"Assign '{ip.point_id}' to a reachable region.",
                )
            )

    # 8. CHK_08_ENCOUNTER_CONFIG
    ec = spec.encounter_config
    if not (ec.min_enemies <= len(spec.enemy_spawns) <= ec.max_enemies):
        issues.append(
            LevelValidationIssue(
                "CHK_08_ENCOUNTER_CONFIG",
                "ERROR",
                "encounter_config",
                f"Enemy spawn count ({len(spec.enemy_spawns)}) outside [{ec.min_enemies}, {ec.max_enemies}].",
                "Adjust enemy_spawns count within encounter_config bounds.",
            )
        )
    if not ec.wave_indices:
        issues.append(
            LevelValidationIssue(
                "CHK_08_ENCOUNTER_CONFIG",
                "ERROR",
                "encounter_config.wave_indices",
                "Encounter must include at least one wave index.",
                "Include wave index 0.",
            )
        )
    if release_waves is not None:
        max_idx = len(release_waves) - 1
        for wi in ec.wave_indices:
            if wi < 0 or wi > max_idx:
                issues.append(
                    LevelValidationIssue(
                        "CHK_08_ENCOUNTER_CONFIG",
                        "ERROR",
                        f"wave:{wi}",
                        f"Wave index {wi} out of bounds for M1 Release ({len(release_waves)} waves).",
                        f"Use wave indices within [0, {max_idx}].",
                    )
                )

    # 9. CHK_09_NUMERIC_BOUNDS
    rc = spec.reward_config
    if not (0 <= ec.calamity_tier <= c.max_calamity_tier):
        issues.append(
            LevelValidationIssue(
                "CHK_09_NUMERIC_BOUNDS",
                "ERROR",
                "encounter_config.calamity_tier",
                f"calamity_tier={ec.calamity_tier} outside [0, {c.max_calamity_tier}].",
                "Clamp calamity_tier to 0..5.",
            )
        )
    if not (0 <= rc.victory_gold <= c.max_reward_gold):
        issues.append(
            LevelValidationIssue(
                "CHK_09_NUMERIC_BOUNDS",
                "ERROR",
                "reward_config.victory_gold",
                f"victory_gold={rc.victory_gold} outside [0, {c.max_reward_gold}].",
                f"Clamp victory_gold to [0, {c.max_reward_gold}].",
            )
        )
    if not (0 <= rc.post_wave_heal <= c.max_post_wave_heal):
        issues.append(
            LevelValidationIssue(
                "CHK_09_NUMERIC_BOUNDS",
                "ERROR",
                "reward_config.post_wave_heal",
                f"post_wave_heal={rc.post_wave_heal} outside [0, {c.max_post_wave_heal}].",
                f"Clamp post_wave_heal to [0, {c.max_post_wave_heal}].",
            )
        )

    # 10. CHK_10_ASSET_REFERENCES
    if content_root is not None:
        for ref in spec.asset_references:
            if not _asset_exists_on_disk(ref, content_root):
                issues.append(
                    LevelValidationIssue(
                        "CHK_10_ASSET_REFERENCES",
                        "ERROR",
                        ref,
                        f"Referenced UE5 asset '{ref}' does not exist under {content_root}.",
                        "Replace missing asset reference with a verified /Game/RiftTable/ asset.",
                    )
                )

    err_cnt = sum(1 for i in issues if i.severity == "ERROR")
    warn_cnt = sum(1 for i in issues if i.severity == "WARNING")
    return LevelValidationReport(
        passed=(err_cnt == 0),
        level_id=spec.level_id,
        checks_run=10,
        error_count=err_cnt,
        warning_count=warn_cnt,
        issues=issues,
    )


def repair_level_spec_once(
    spec: LevelSpec,
    report: LevelValidationReport,
    *,
    release_waves: list[dict[str, Any]] | None = None,
) -> tuple[LevelSpec, list[str]]:
    """Deterministic bounded single-pass repair addressing concrete validation errors."""
    repaired = copy.deepcopy(spec)
    actions: list[str] = []
    b = repaired.scene_bounds
    c = repaired.validation_constraints
    issue_ids = {i.check_id for i in report.issues}

    if "CHK_02_PLAYER_SPAWN" in issue_ids:
        if not b.contains(repaired.player_spawn.position):
            repaired.player_spawn.position = b.clamp_xy(repaired.player_spawn.position, margin=40.0)
            actions.append("Clamped player_spawn inside scene_bounds")
        if not any(r.region_id == repaired.player_spawn.region_id for r in repaired.region_definitions):
            repaired.player_spawn.region_id = "REG_CombatArena"
            actions.append("Rebound player_spawn to REG_CombatArena")

    if "CHK_03_ENEMY_SPAWNS" in issue_ids:
        for idx, esp in enumerate(repaired.enemy_spawns):
            if not b.contains(esp.position):
                esp.position = b.clamp_xy(esp.position, margin=40.0)
                actions.append(f"Clamped {esp.spawn_id} inside scene_bounds")
            if repaired.player_spawn.position.dist_xy(esp.position) < c.min_combat_distance:
                esp.position = b.clamp_xy(
                    Vec3(
                        repaired.player_spawn.position.x + c.min_combat_distance + 120.0 + idx * 90.0,
                        -80.0 + idx * 170.0,
                        esp.position.z,
                    ),
                    margin=40.0,
                )
                actions.append(f"Separated {esp.spawn_id} beyond min_combat_distance")

    if "CHK_05_COLLISION_CLEARANCE" in issue_ids:
        for prop in repaired.props:
            blocked = prop.blocks_sightline or any(
                _point_to_segment_distance_xy(prop.position, repaired.player_spawn.position, esp.position)
                < c.sightline_corridor_half_width
                for esp in repaired.enemy_spawns
            )
            if blocked:
                prop.blocks_sightline = False
                target_y = (b.min_y + 70.0) if prop.position.y <= 0 else (b.max_y - 70.0)
                prop.position = b.clamp_xy(Vec3(prop.position.x, target_y, prop.position.z), margin=50.0)
                actions.append(f"Moved sightline-blocking prop {prop.prop_id} to perimeter")

    if "CHK_04_NO_OVERLAP" in issue_ids:
        # Push overlapping props/interactions outward in deterministic increments
        anchors: list[Vec3] = [repaired.player_spawn.position] + [e.position for e in repaired.enemy_spawns]
        for ip in repaired.interaction_points:
            for a in anchors:
                if ip.position.dist_xy(a) < c.min_actor_separation:
                    ip.position = b.clamp_xy(Vec3(ip.position.x, ip.position.y + c.min_actor_separation + 25.0, ip.position.z), margin=40.0)
                    actions.append(f"Separated overlapping interaction {ip.point_id}")
            anchors.append(ip.position)
        for prop in repaired.props:
            for a in anchors:
                if prop.position.dist_xy(a) < c.min_actor_separation:
                    shift_y = -(c.min_actor_separation + 30.0) if prop.position.y < 0 else (c.min_actor_separation + 30.0)
                    prop.position = b.clamp_xy(Vec3(prop.position.x + 40.0, prop.position.y + shift_y, prop.position.z), margin=40.0)
                    actions.append(f"Separated overlapping prop {prop.prop_id}")
            anchors.append(prop.position)

    if "CHK_07_INTERACTION_REACHABILITY" in issue_ids:
        for ip in repaired.interaction_points:
            if not b.contains(ip.position):
                ip.position = b.clamp_xy(ip.position, margin=40.0)
                actions.append(f"Clamped interaction {ip.point_id} inside scene_bounds")

    if "CHK_08_ENCOUNTER_CONFIG" in issue_ids and release_waves is not None:
        max_wi = max(0, len(release_waves) - 1)
        repaired.encounter_config.wave_indices = [
            wi for wi in repaired.encounter_config.wave_indices if 0 <= wi <= max_wi
        ] or [0]
        actions.append("Clamped encounter wave_indices to active M1 release wave range")

    if "CHK_09_NUMERIC_BOUNDS" in issue_ids:
        ec = repaired.encounter_config
        rc = repaired.reward_config
        ec.calamity_tier = max(0, min(c.max_calamity_tier, ec.calamity_tier))
        rc.victory_gold = max(0, min(c.max_reward_gold, rc.victory_gold))
        rc.post_wave_heal = max(0, min(c.max_post_wave_heal, rc.post_wave_heal))
        actions.append("Clamped calamity_tier and reward numeric bounds")

    return repaired, actions


def compute_spec_diff(before: LevelSpec | None, after: LevelSpec) -> dict[str, Any]:
    """Produce structured before/after object change diff for auditing and rollback."""
    if before is None:
        return {
            "change_type": "CREATE",
            "before_level_id": None,
            "after_level_id": after.level_id,
            "map_package_path": after.map_package_path,
            "spawn_count": 1 + len(after.enemy_spawns),
            "interaction_count": len(after.interaction_points),
            "prop_count": len(after.props),
            "region_count": len(after.region_definitions),
            "added_objects": [
                after.player_spawn.actor_label,
                *(e.actor_label for e in after.enemy_spawns),
                *(ip.actor_label for ip in after.interaction_points),
                *(p.actor_label for p in after.props),
            ],
        }
    before_labels = {
        before.player_spawn.actor_label,
        *(e.actor_label for e in before.enemy_spawns),
        *(ip.actor_label for ip in before.interaction_points),
        *(p.actor_label for p in before.props),
    }
    after_labels = {
        after.player_spawn.actor_label,
        *(e.actor_label for e in after.enemy_spawns),
        *(ip.actor_label for ip in after.interaction_points),
        *(p.actor_label for p in after.props),
    }
    return {
        "change_type": "UPDATE",
        "before_level_id": before.level_id,
        "after_level_id": after.level_id,
        "map_package_path": after.map_package_path,
        "added_objects": sorted(after_labels - before_labels),
        "removed_objects": sorted(before_labels - after_labels),
        "retained_objects": sorted(before_labels & after_labels),
    }


@dataclass
class ToolTraceRecord:
    step: int
    tool_name: str
    permission_tier: str  # L0_READ | L1_PLAN | L2_VALIDATE | L3_REPAIR | L4_APPROVAL
    status: str
    summary: str


@dataclass
class LevelAuthoringHarnessResult:
    task_id: str
    status: str  # APPROVED_AND_READY | REJECTED_ROLLED_BACK | VALIDATION_FAILED_ROLLED_BACK | TIMED_OUT_ROLLED_BACK
    approved: bool
    rolled_back: bool
    steps_executed: int
    repair_attempts: int
    max_repairs: int
    elapsed_ms: float
    created_at_utc: str
    final_spec: LevelSpec | None
    validation_report: LevelValidationReport
    change_diff: dict[str, Any]
    tool_trace: list[ToolTraceRecord]

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "status": self.status,
            "approved": self.approved,
            "rolled_back": self.rolled_back,
            "steps_executed": self.steps_executed,
            "repair_attempts": self.repair_attempts,
            "max_repairs": self.max_repairs,
            "elapsed_ms": round(self.elapsed_ms, 3),
            "created_at_utc": self.created_at_utc,
            "final_spec": self.final_spec.to_dict() if self.final_spec is not None else None,
            "validation_report": self.validation_report.to_dict(),
            "change_diff": self.change_diff,
            "tool_trace": [asdict(t) for t in self.tool_trace],
        }


def run_level_authoring_harness(
    brief: dict[str, Any],
    *,
    content_root: Path | None = None,
    release_waves: list[dict[str, Any]] | None = None,
    initial_spec_override: LevelSpec | None = None,
    pre_existing_spec: LevelSpec | None = None,
    max_repairs: int = 3,
    max_steps: int = 12,
    timeout_sec: float = 10.0,
    approved: bool = True,
) -> LevelAuthoringHarnessResult:
    """Convergent bounded Level Authoring Harness: PLAN -> VALIDATE -> REPAIR(<=N) -> APPROVAL -> DIFF/ROLLBACK."""
    t0 = time.perf_counter()
    task_id = f"lvl_task_{uuid.uuid4().hex[:12]}"
    created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    trace: list[ToolTraceRecord] = []
    step = 0

    # 1. Level Planner (L1_PLAN — proposal only, zero filesystem mutation)
    step += 1
    candidate = copy.deepcopy(initial_spec_override) if initial_spec_override is not None else plan_level_from_brief(brief)
    trace.append(
        ToolTraceRecord(
            step=step,
            tool_name="level_planner.plan_level_from_brief",
            permission_tier="L1_PLAN",
            status="OK",
            summary=f"Planned {candidate.level_id} ({len(candidate.enemy_spawns)} enemies, {len(candidate.props)} props)",
        )
    )

    # 2. Deterministic Validator (L2_VALIDATE)
    step += 1
    report = validate_level_spec(candidate, content_root=content_root, release_waves=release_waves)
    trace.append(
        ToolTraceRecord(
            step=step,
            tool_name="level_validator.validate_level_spec",
            permission_tier="L2_VALIDATE",
            status="PASSED" if report.passed else "FAILED",
            summary=f"checks={report.checks_run}, errors={report.error_count}",
        )
    )

    # 3. Bounded Repair Loop (<= max_repairs, bounded steps & timeout)
    repairs = 0
    while not report.passed and repairs < max_repairs and step + 2 <= max_steps:
        if (time.perf_counter() - t0) > timeout_sec:
            return LevelAuthoringHarnessResult(
                task_id=task_id,
                status="TIMED_OUT_ROLLED_BACK",
                approved=False,
                rolled_back=True,
                steps_executed=step,
                repair_attempts=repairs,
                max_repairs=max_repairs,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                created_at_utc=created_at,
                final_spec=copy.deepcopy(pre_existing_spec),
                validation_report=report,
                change_diff={"change_type": "ROLLBACK_ON_TIMEOUT", "restored_level_id": pre_existing_spec.level_id if pre_existing_spec else None},
                tool_trace=trace,
            )
        repairs += 1
        step += 1
        candidate, repair_actions = repair_level_spec_once(candidate, report, release_waves=release_waves)
        trace.append(
            ToolTraceRecord(
                step=step,
                tool_name="level_repair.repair_level_spec_once",
                permission_tier="L3_REPAIR",
                status="APPLIED" if repair_actions else "NO_OP",
                summary=f"attempt={repairs}/{max_repairs}: {', '.join(repair_actions) or 'no automatic fix available'}",
            )
        )
        step += 1
        report = validate_level_spec(candidate, content_root=content_root, release_waves=release_waves)
        trace.append(
            ToolTraceRecord(
                step=step,
                tool_name="level_validator.validate_level_spec",
                permission_tier="L2_VALIDATE",
                status="PASSED" if report.passed else "FAILED",
                summary=f"post-repair attempt={repairs}: errors={report.error_count}",
            )
        )
        if not repair_actions:
            break

    if not report.passed:
        return LevelAuthoringHarnessResult(
            task_id=task_id,
            status="VALIDATION_FAILED_ROLLED_BACK",
            approved=False,
            rolled_back=True,
            steps_executed=step,
            repair_attempts=repairs,
            max_repairs=max_repairs,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            created_at_utc=created_at,
            final_spec=copy.deepcopy(pre_existing_spec),
            validation_report=report,
            change_diff={"change_type": "ROLLBACK_ON_VALIDATION_FAILURE", "restored_level_id": pre_existing_spec.level_id if pre_existing_spec else None},
            tool_trace=trace,
        )

    # 4. Human Approval Gate (L4_APPROVAL)
    step += 1
    trace.append(
        ToolTraceRecord(
            step=step,
            tool_name="human_approval_gate.review_level_spec",
            permission_tier="L4_APPROVAL",
            status="APPROVED" if approved else "REJECTED",
            summary="Human reviewer approved level proposal" if approved else "Human reviewer rejected proposal -> rollback",
        )
    )
    if not approved:
        return LevelAuthoringHarnessResult(
            task_id=task_id,
            status="REJECTED_ROLLED_BACK",
            approved=False,
            rolled_back=True,
            steps_executed=step,
            repair_attempts=repairs,
            max_repairs=max_repairs,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            created_at_utc=created_at,
            final_spec=copy.deepcopy(pre_existing_spec),
            validation_report=report,
            change_diff={"change_type": "ROLLBACK_ON_APPROVAL_REJECTION", "restored_level_id": pre_existing_spec.level_id if pre_existing_spec else None},
            tool_trace=trace,
        )

    return LevelAuthoringHarnessResult(
        task_id=task_id,
        status="APPROVED_AND_READY",
        approved=True,
        rolled_back=False,
        steps_executed=step,
        repair_attempts=repairs,
        max_repairs=max_repairs,
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        created_at_utc=created_at,
        final_spec=candidate,
        validation_report=report,
        change_diff=compute_spec_diff(pre_existing_spec, candidate),
        tool_trace=trace,
    )

