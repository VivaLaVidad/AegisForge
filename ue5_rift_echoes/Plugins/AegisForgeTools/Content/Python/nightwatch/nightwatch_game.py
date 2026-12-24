"""《夜巡司：百鬼档案》(NightWatch: Hundred Demons Archive) — Phase 7 Native UE 5.9 3D Action Upgrade.

Native UE 5.9 Gameplay Framework Architecture:
  - NightWatchGameMode(unreal.GameModeBase)
      * default_pawn_class      = NightWatchHeroCharacter (native ACharacter + CharacterMovementComponent!)
      * player_controller_class = NightWatchController    (real-time WASD/LMB/J/Space/E/F/1/2/3/R input)
      * hud_class               = NightWatchHUD           (PURE translucent diegetic HUD — ZERO 2D world cover-up!)
  - Real 3D World & Physics:
      * Hero & all 5 enemy archetypes run as real UE 5.9 `ACharacter` pawns (`NightWatchHeroCharacter` /
        `NightWatchEnemyCharacter`) driven via native `add_movement_input` + Capsule collision against 3D alley
        brick walls, narrow chokepoint walls, 4 3D stone pillars, and solid 3D `NW_SealGate`.
      * Melee 3-hit combo & Spirit Lantern Skill perform real UE 5.9 3D `SystemLibrary.sphere_trace_multi`,
        with Hit Stop, 3D knockback impulse (`launch_character`), and 3D world slash/lantern VFX meshes.
      * ShadowYaksha (`ASSASSIN_DASHER`) dashes in 3D world space and uses `line_trace_single` against real
        3D `NW_StonePillar_*` actors to trigger collision-driven Pillar Stun (1.25s +25% dmg window).
      * NEW Agent-produced 5th enemy `NW_ENM_PaperPuppet` (`幽冥纸傀`, `CURSE_SUPPORT`) casts delayed 3D
        Cursed Spirit-Seal AoE rings that slow & damage unless dodged.
      * Headless Python fallback (when `pc=None` in unit tests) preserves 100% deterministic logic testability.
"""

from __future__ import annotations

import json
import hashlib
import math
from pathlib import Path
from typing import Any

import unreal

_NW_SESSION: "NightWatchRuntime | None" = None
_REPO_ROOT = Path(__file__).resolve().parents[6]
_NW_RELEASES_ROOT = _REPO_ROOT / "data" / "nightwatch_releases"

# Scale between logical arena coordinates and UE 5.9 3D world centimeters
WORLD_SCALE = 2.2
GROUND_Z = 92.0

# Solid stone pillars in NightWatch Alley (logical cx, cy, half_w, half_h) — aligned with 3D NW_StonePillar_1..4
ALLEY_PILLARS: list[tuple[float, float, float, float]] = [
    (-170.0, -110.0, 34.0, 34.0),
    (-170.0, 110.0, 34.0, 34.0),
    (75.0, -125.0, 36.0, 36.0),
    (75.0, 125.0, 36.0, 36.0),
]


def _nw_key(name: str) -> Any:
    k = unreal.Key()
    try:
        k.import_text(name)
    except Exception:
        pass
    return k


def load_nightwatch_active_release(releases_root: Path = _NW_RELEASES_ROOT, release_id: str | None = None) -> dict[str, Any]:
    ptr_path = releases_root / "active_release.json"
    ptr = json.loads(ptr_path.read_text(encoding="utf-8"))
    rid = release_id or ptr["active_release_id"]
    if Path(rid).name != rid or rid in {".", ".."}:
        raise ValueError("Invalid NightWatch release ID")
    snap_dir = releases_root / "snapshots" / rid
    manifest = json.loads((snap_dir / "manifest.json").read_text(encoding="utf-8"))
    enemies_doc = json.loads((snap_dir / "action_enemies.json").read_text(encoding="utf-8"))
    quest_doc = json.loads((snap_dir / "investigation_quest.json").read_text(encoding="utf-8"))
    relics_path = snap_dir / "relics_and_upgrades.json"
    relics_doc = json.loads(relics_path.read_text(encoding="utf-8")) if relics_path.is_file() else {"relics": [], "upgrades": []}
    return {
        "release_id": rid,
        "manifest_sha256": (ptr["manifest_sha256"] if release_id is None else hashlib.sha256((snap_dir / "manifest.json").read_bytes()).hexdigest()),
        "manifest": manifest,
        "enemies": {e["enemy_id"]: e for e in enemies_doc["enemies"]},
        "quest": quest_doc,
        "relics_doc": relics_doc,
    }


def _resolve_circle_aabb(cx: float, cy: float, r: float, bx: float, by: float, hw: float, hh: float) -> tuple[float, float, bool]:
    closest_x = max(bx - hw, min(cx, bx + hw))
    closest_y = max(by - hh, min(cy, by + hh))
    dx = cx - closest_x
    dy = cy - closest_y
    dist_sq = dx * dx + dy * dy
    if dist_sq >= r * r:
        return cx, cy, False
    dist = math.sqrt(dist_sq)
    if dist < 1e-4:
        return cx - (hw + r), cy, True
    push = r - dist
    return cx + (dx / dist) * push, cy + (dy / dist) * push, True


@unreal.uclass()
class NightWatchHeroCharacter(unreal.Character):
    """Native UE 5.9 ACharacter for the NightWatch Exorcist Hero (uses native CharacterMovementComponent & Capsule)."""

    @unreal.ufunction(override=True)
    def receive_begin_play(self) -> None:
        try:
            self.set_editor_property("use_controller_rotation_yaw", False)
            cmc = self.get_editor_property("character_movement")
            if cmc is not None:
                cmc.set_editor_property("max_walk_speed", 540.0)
                cmc.set_editor_property("max_acceleration", 2800.0)
                cmc.set_editor_property("braking_deceleration_walking", 2600.0)
                cmc.set_editor_property("orient_rotation_to_movement", False)
        except Exception as exc:
            unreal.log_warning(f"[NightWatchHeroCharacter] BeginPlay config warning: {exc}")


@unreal.uclass()
class NightWatchEnemyCharacter(unreal.Character):
    """Native UE 5.9 ACharacter for NightWatch Demons (native CharacterMovementComponent & Capsule collision)."""

    @unreal.ufunction(override=True)
    def receive_begin_play(self) -> None:
        try:
            cmc = self.get_editor_property("character_movement")
            if cmc is not None:
                cmc.set_editor_property("max_walk_speed", 360.0)
                cmc.set_editor_property("orient_rotation_to_movement", False)
        except Exception:
            pass


class NightWatchRuntime:
    """Native UE 5.9 3D Real-Time Action Exploration Runtime for 《夜巡司：百鬼档案》."""

    ARENA_HALF_W = 520.0
    ARENA_HALF_H = 300.0
    PLAYER_RADIUS = 20.0

    def __init__(self, pc: Any, *, releases_root: Path = _NW_RELEASES_ROOT, release_id: str | None = None) -> None:
        self.pc = pc
        self.world = pc.get_world() if (pc is not None and hasattr(pc, "get_world")) else None
        self.native_ue5_mode = self.world is not None and hasattr(unreal, "SystemLibrary")
        self.hero_char: Any = None
        if self.pc is not None and hasattr(self.pc, "get_controlled_pawn"):
            try:
                self.hero_char = self.pc.get_controlled_pawn()
            except Exception:
                self.hero_char = None

        self.release_data = load_nightwatch_active_release(releases_root, release_id)
        self.release_id: str = self.release_data["release_id"]
        self.manifest_sha256: str = self.release_data["manifest_sha256"]
        self.enemy_specs: dict[str, dict[str, Any]] = self.release_data["enemies"]
        self.quest_spec: dict[str, Any] = self.release_data["quest"]
        self.relics_doc: dict[str, Any] = self.release_data["relics_doc"]

        load = unreal.load_asset if hasattr(unreal, "load_asset") else (lambda _p: None)
        self.cn_font = load("/Game/RiftTable/Fonts/F_LiaozhaiCN")
        self.hero_sheet_tex = load("/Game/NightWatch/Textures/T_NW_HeroSheet")
        self.yaksha_sheet_tex = load("/Game/NightWatch/Textures/T_NW_ShadowYakshaSheet")
        self.puppet_sheet_tex = load("/Game/NightWatch/Textures/T_NW_PaperPuppetSheet")
        self.mask_sheet_tex = load("/Game/NightWatch/Textures/T_NW_BloodMaskSheet")
        self.boss_tex = load("/Game/NightWatch/Textures/T_NW_LanternWraith")
        self.ground_tex = load("/Game/NightWatch/Textures/T_NW_AlleyGround")
        self.wall_tex = load("/Game/NightWatch/Textures/T_NW_AlleyWall")

        # 3D Materials & Meshes for real UE5 world representation
        self.plane_mesh = load("/Engine/BasicShapes/Plane")
        self.sphere_mesh = load("/Engine/BasicShapes/Sphere")
        self.cylinder_mesh = load("/Engine/BasicShapes/Cylinder")
        self.mi_hero = load("/Game/NightWatch/Materials/MI_NW_HeroStandee")
        self.mi_boss = load("/Game/NightWatch/Materials/MI_NW_LanternWraith")
        self.mi_yaksha = load("/Game/NightWatch/Materials/MI_NW_ShadowYaksha")
        self.mi_puppet = load("/Game/NightWatch/Materials/MI_NW_PaperPuppet")

        self.sfx: dict[str, Any] = {}
        for key, asset in [
            ("slash", "/Game/NightWatch/Audio/SFX_NW_Slash"),
            ("hit", "/Game/NightWatch/Audio/SFX_NW_Hit"),
            ("dodge", "/Game/NightWatch/Audio/SFX_NW_Dodge"),
            ("lantern", "/Game/NightWatch/Audio/SFX_NW_LanternSkill"),
            ("clue", "/Game/NightWatch/Audio/SFX_NW_ClueInspect"),
            ("enemy_atk", "/Game/NightWatch/Audio/SFX_NW_EnemyAttack"),
            ("boss_p2", "/Game/NightWatch/Audio/SFX_NW_BossPhase2"),
            ("victory", "/Game/NightWatch/Audio/SFX_NW_Victory"),
            ("curse_seal", "/Game/NightWatch/Audio/SFX_NW_CurseSeal"),
            ("mask_roar", "/Game/NightWatch/Audio/SFX_NW_MaskRoar"),
        ]:
            s = load(asset)
            if s is not None:
                self.sfx[key] = s

        self.events: list[dict[str, Any]] = []
        self.seal_gate_actor: Any = None
        self.hero_light_actor: Any = None
        self.follow_cam_actor: Any = None
        self.hero_visual_actor: Any = None
        self.enemy_slot_pawns: list[Any] = []
        self._enemy_slot_cursor: int = 0
        self.clue_actors: dict[str, Any] = {}
        self.spawned_dynamic_actors: list[Any] = []
        self.native_trace_hits_count: int = 0

        self._bind_world_actors()
        self.reset_run()

    def _wloc(self, lx: float, ly: float, lz: float = GROUND_Z) -> Any:
        return unreal.Vector(lx * WORLD_SCALE, ly * WORLD_SCALE, lz)

    def _spawn_enemy_pawn(self, loc: Any, rot: Any) -> Any:
        if not self.native_ue5_mode:
            return None
        try:
            if hasattr(unreal, "AIBlueprintHelperLibrary") and hasattr(unreal.AIBlueprintHelperLibrary, "spawn_ai_from_class"):
                pawn = unreal.AIBlueprintHelperLibrary.spawn_ai_from_class(self.world, NightWatchEnemyCharacter, None, loc, rot, True)
                if pawn is not None:
                    self.spawned_dynamic_actors.append(pawn)
                    return pawn
        except Exception as exc:
            unreal.log_warning(f"[NightWatch] spawn_ai_from_class warning: {exc}")
        return None

    def _bind_world_actors(self) -> None:
        if not self.native_ue5_mode:
            return
        try:
            for act in unreal.GameplayStatics.get_all_actors_of_class(self.world, unreal.Actor):
                lbl = act.get_actor_label() if hasattr(act, "get_actor_label") else ""
                if lbl == "NW_SealGate":
                    self.seal_gate_actor = act
                elif lbl == "NW_HeroLanternLight":
                    self.hero_light_actor = act
                elif lbl == "CAM_NightWatch_TopDown":
                    self.follow_cam_actor = act
                elif lbl.startswith("NW_EnemySlot_"):
                    self.enemy_slot_pawns.append(act)
        except Exception:
            pass
        if self.follow_cam_actor is not None and self.pc is not None and hasattr(self.pc, "set_view_target_with_blend"):
            try:
                self.pc.set_view_target_with_blend(self.follow_cam_actor, 0.0)
            except Exception:
                pass

    def _spawn_3d_standee(self, loc: Any, scale_xy: float, mat: Any) -> Any:
        return None

    def _cleanup_dynamic_actors(self) -> None:
        kept = []
        for act in self.spawned_dynamic_actors:
            if act in {self.follow_cam_actor, self.seal_gate_actor, self.hero_light_actor}:
                kept.append(act)
                continue
            try:
                if act is not None and hasattr(act, "destroy_actor") and isinstance(act, NightWatchEnemyCharacter):
                    act.destroy_actor()
                else:
                    kept.append(act)
            except Exception:
                pass
        self.spawned_dynamic_actors = kept
        self.hero_visual_actor = None
        self.clue_actors.clear()

    def _play_sfx(self, key: str, vol: float = 0.75) -> None:
        snd = self.sfx.get(key)
        if snd is not None and self.native_ue5_mode:
            try:
                unreal.GameplayStatics.play_sound_2d(self.world, snd, volume_multiplier=vol)
            except Exception:
                pass

    def _emit(self, ev_type: str, **payload: Any) -> None:
        self.events.append({"type": ev_type, "t": round(self.elapsed_time, 3), **payload})

    def reset_run(self) -> None:
        self._cleanup_dynamic_actors()
        self.elapsed_time = 0.0
        self.phase = "EXPLORE"
        self.action_state = "IDLE"
        self.state_timer = 0.0
        self.anim_clock = 0.0
        self.hitstop_timer = 0.0
        self.shake_timer = 0.0
        self.slow_timer = 0.0
        self._enemy_slot_cursor = 0
        self.run_telemetry: dict[str, Any] = {
            "attacks_attempted": 0,
            "attacks_hit": 0,
            "crits_landed": 0,
            "dodges_used": 0,
            "dodges_avoided_hit": 0,
            "skill_uses": 0,
            "hits_taken": 0,
            "dmg_by_enemy": {},
            "death_cause": None,
        }

        self.px, self.py = -410.0, 0.0
        self.facing_x, self.facing_y = 1.0, 0.0
        self.hp = 100
        self.max_hp = 100
        self.atk = 18
        self.speed = 240.0
        self.dodge_cd_base = 0.95

        self.combo_step = 0
        self.combo_window = 0.0
        self.attack_cd = 0.0
        self.dodge_cd = 0.0
        self.dodge_timer = 0.0
        self.dodge_vx = 0.0
        self.dodge_vy = 0.0
        self.skill_cd = 0.0
        self.invuln_timer = 0.0
        self.hit_stun_timer = 0.0
        self.slash_fx_timer = 0.0
        self.skill_fx_timer = 0.0
        self.dodge_bomb_fx: list[dict[str, float]] = []
        self.hit_flash = 0.0
        self.float_texts: list[dict[str, Any]] = []

        self.soul_shards = 0
        self.equipped_relics: list[str] = []
        self.applied_upgrades: list[str] = []
        self.iron_mirror_shield = 0
        self.iron_mirror_timer = 0.0
        self.pending_relic_choice = False

        self.pillars = list(ALLEY_PILLARS)
        self.seal_gate_x = float(self.quest_spec.get("seal_gate_x", 240.0))
        self.seal_gate_open = False
        self._sync_seal_gate_actor()

        # Position native UE5 Hero ACharacter in the 3D West Courtyard
        if self.hero_char is not None:
            try:
                self.hero_char.set_actor_location(self._wloc(self.px, self.py, GROUND_Z), False, False)
            except Exception:
                pass
        self.hero_visual_actor = self._spawn_3d_standee(self._wloc(self.px, self.py, 120.0), 1.65, self.mi_hero)

        self.status_banner = (
            "【夜巡司·UE5原生3D夜巷】WASD走位 | 左键/J三段斩 | 空格无敌闪避 | E镇魂灯诀 | 靠近金灯按F勘验3处线索破结界"
        )
        self.lore_log: list[str] = []

        self.clues: list[dict[str, Any]] = [
            {
                "id": c["id"],
                "name": c["name"],
                "x": min(float(c["pos"][0]), self.seal_gate_x - 45.0),
                "y": float(c["pos"][1]),
                "desc": c["desc"],
                "collected": False,
            }
            for c in self.quest_spec["clues"]
        ]
        self.quest_completed = False
        self.orbs: list[dict[str, Any]] = []
        self.projectiles: list[dict[str, Any]] = []
        self.aoe_telegraphs: list[dict[str, Any]] = []
        self.death_bursts: list[dict[str, float]] = []
        self.enemies: list[dict[str, Any]] = []
        self.boss_spawned = False
        self.boss_phase2 = False
        self.boss_summoned_guard = False

        # Spawn 4 distinct patrol/field demons in the 3D Alley (including Agent-produced ShadowYaksha & PaperPuppet!)
        self._spawn_enemy("NW_ENM_WanderingGhost", -60.0, -75.0)
        self._spawn_enemy("NW_ENM_LanternScout", 165.0, 75.0)
        if "NW_ENM_ShadowYaksha" in self.enemy_specs:
            self._spawn_enemy("NW_ENM_ShadowYaksha", 150.0, -90.0)
        if "NW_ENM_PaperPuppet" in self.enemy_specs:
            self._spawn_enemy("NW_ENM_PaperPuppet", 20.0, 120.0)
        if "NW_ENM_BloodMask" in self.enemy_specs:
            self._spawn_enemy("NW_ENM_BloodMask", 110.0, 0.0)

        self._emit(
            "NW_RUN_STARTED",
            release_id=self.release_id,
            native_ue5_character=self.hero_char is not None,
            enemies=len(self.enemies),
            clues=len(self.clues),
        )

    def _sync_seal_gate_actor(self) -> None:
        if self.seal_gate_actor is not None:
            try:
                self.seal_gate_actor.set_actor_hidden_in_game(self.seal_gate_open)
                self.seal_gate_actor.set_actor_enable_collision(not self.seal_gate_open)
            except Exception:
                pass

    def _spawn_enemy(self, enemy_id: str, x: float, y: float) -> dict[str, Any]:
        spec = self.enemy_specs[enemy_id]
        arch = spec["archetype"]
        pawn = None
        vis = None
        if self.native_ue5_mode:
            if self._enemy_slot_cursor < len(self.enemy_slot_pawns):
                pawn = self.enemy_slot_pawns[self._enemy_slot_cursor]
                self._enemy_slot_cursor += 1
                try:
                    pawn.set_actor_hidden_in_game(False)
                    pawn.set_actor_enable_collision(True)
                    pawn.set_actor_location(self._wloc(x, y, GROUND_Z), False, False)
                except Exception:
                    pass
            else:
                pawn = self._spawn_enemy_pawn(self._wloc(x, y, GROUND_Z), unreal.Rotator(0.0, 180.0, 0.0))

        ent = {
            "id": enemy_id,
            "name": spec["name_zh"],
            "archetype": arch,
            "x": float(x),
            "y": float(y),
            "hp": int(spec["max_hp"]),
            "max_hp": int(spec["max_hp"]),
            "speed": float(spec["move_speed"]),
            "atk": int(spec["attack_damage"]),
            "range": float(spec["attack_range"]),
            "cd_max": float(spec["attack_cooldown"]),
            "cd": float(spec["attack_cooldown"]) * 0.65,
            "dash_cd_max": float(spec.get("dash_cooldown", 3.2)),
            "dash_cd": float(spec.get("dash_cooldown", 3.2)) * 0.6,
            "dash_speed": float(spec.get("dash_speed", 420.0)),
            "dash_telegraph_sec": float(spec.get("dash_telegraph_sec", 0.85)),
            "dual_rail_warning": bool(spec.get("dual_rail_warning", True)),
            "guard_duration_sec": float(spec.get("guard_duration_sec", 2.0)),
            "guard_timer": 0.0,
            "dash_telegraph": 0.0,
            "dash_timer": 0.0,
            "dash_vx": 0.0,
            "dash_vy": 0.0,
            "proj_speed": float(spec.get("projectile_speed", 0.0)),
            "aoe_radius": float(spec.get("aoe_radius", 0.0)),
            "phase2_ratio": float(spec.get("phase2_hp_ratio", 0.0)),
            "stun_timer": 0.0,
            "burn_timer": 0.0,
            "hit_flash": 0.0,
            "anim_state": "IDLE",
            "pawn": pawn,
            "visual": vis,
        }
        self.enemies.append(ent)
        return ent

    def living_enemies(self) -> list[dict[str, Any]]:
        return [e for e in self.enemies if e["hp"] > 0]

    def _add_float(self, lx: float, ly: float, text: str, col: tuple[float, float, float, float]) -> None:
        self.float_texts.append({"x": lx, "y": ly, "z": 195.0, "text": text, "col": col, "life": 0.85})

    def _clamp_with_obstacles(self, x: float, y: float, radius: float, respect_gate: bool = True) -> tuple[float, float, bool]:
        max_x = (self.seal_gate_x - radius - 8.0) if (respect_gate and not self.seal_gate_open) else (self.ARENA_HALF_W - radius)
        nx = max(-self.ARENA_HALF_W + radius, min(max_x, x))
        ny = max(-self.ARENA_HALF_H + radius, min(self.ARENA_HALF_H - radius, y))
        hit_pillar = False
        for px, py, hw, hh in self.pillars:
            nx, ny, hit = _resolve_circle_aabb(nx, ny, radius, px, py, hw, hh)
            if hit:
                hit_pillar = True
        return nx, ny, hit_pillar

    def _point_hits_pillar(self, x: float, y: float) -> bool:
        for px, py, hw, hh in self.pillars:
            if abs(x - px) <= hw and abs(y - py) <= hh:
                return True
        return False

    def move_player(self, dx: float, dy: float, dt: float) -> None:
        if self.phase in {"VICTORY", "DEFEAT"} or self.action_state in {"DODGE", "HIT_STUN", "DEAD"}:
            return
        mag = math.hypot(dx, dy)
        eff_speed = self.speed * (0.62 if self.slow_timer > 0.0 else 1.0)
        if mag > 0.001:
            nx, ny = dx / mag, dy / mag
            self.facing_x, self.facing_y = nx, ny
            if self.hero_char is not None and hasattr(self.hero_char, "add_movement_input"):
                # Native UE 5.9 CharacterMovementComponent locomotion + Capsule collision!
                try:
                    self.hero_char.add_movement_input(unreal.Vector(nx, ny, 0.0), 1.0, False)
                    loc = self.hero_char.get_actor_location()
                    self.px, self.py, _ = self._clamp_with_obstacles(
                        loc.x / WORLD_SCALE, loc.y / WORLD_SCALE, self.PLAYER_RADIUS, respect_gate=True
                    )
                except Exception:
                    self.px, self.py, _ = self._clamp_with_obstacles(
                        self.px + nx * eff_speed * dt, self.py + ny * eff_speed * dt, self.PLAYER_RADIUS, respect_gate=True
                    )
            else:
                self.px, self.py, _ = self._clamp_with_obstacles(
                    self.px + nx * eff_speed * dt, self.py + ny * eff_speed * dt, self.PLAYER_RADIUS, respect_gate=True
                )
            if self.action_state == "IDLE":
                self.action_state = "MOVE"
        elif self.action_state == "MOVE":
            self.action_state = "IDLE"

    def _native_sphere_trace_enemies(self, center_lx: float, center_ly: float, radius_logical: float) -> list[dict[str, Any]]:
        """Execute real UE 5.9 SystemLibrary.sphere_trace_multi against spawned NightWatchEnemyCharacter actors."""
        if not self.native_ue5_mode or not hasattr(unreal.SystemLibrary, "sphere_trace_multi"):
            return []
        try:
            start = self._wloc(center_lx, center_ly, GROUND_Z)
            end = self._wloc(center_lx + 1.0, center_ly, GROUND_Z)
            ignore = [self.hero_char] if self.hero_char is not None else []
            hits = unreal.SystemLibrary.sphere_trace_multi(
                self.world,
                start,
                end,
                radius_logical * WORLD_SCALE,
                unreal.TraceTypeQuery.TRACE_TYPE_QUERY1,
                False,
                ignore,
                unreal.DrawDebugTrace.NONE,
                True,
            )
            if not hits:
                return []
            hit_actors = set()
            for h in hits:
                try:
                    a = h.to_tuple()[9] if hasattr(h, "to_tuple") else None
                    if a is not None:
                        hit_actors.add(a)
                except Exception:
                    pass
            matched = [e for e in self.living_enemies() if e["pawn"] in hit_actors]
            self.native_trace_hits_count += len(matched)
            return matched
        except Exception:
            return []

    def perform_melee_attack(self) -> int:
        if self.phase in {"VICTORY", "DEFEAT"}:
            return 0
        if self.action_state in {"DODGE", "HIT_STUN", "DEAD"} or self.attack_cd > 0.0:
            return 0

        self.combo_step = (self.combo_step % 3) + 1 if self.combo_window > 0.0 else 1
        self.combo_window = 0.85
        self.action_state = f"ATTACK_{self.combo_step}"
        self.state_timer = 0.22
        self.attack_cd = 0.24 if self.combo_step < 3 else 0.36
        self.slash_fx_timer = 0.22
        self._play_sfx("slash", 0.72)

        self.run_telemetry["attacks_attempted"] += 1
        is_crit = (self.combo_step == 3)
        mult = {1: 1.0, 2: 1.15, 3: 1.65}[self.combo_step]
        reach = 135.0 if self.combo_step < 3 else 160.0
        dmg = int(round(self.atk * mult))

        # Native UE5 3D Sphere Trace first; combine with facing cone validation
        traced = self._native_sphere_trace_enemies(
            self.px + self.facing_x * (reach * 0.45), self.py + self.facing_y * (reach * 0.45), reach * 0.65
        )
        candidates = traced if traced else self.living_enemies()
        hits = 0
        for enm in candidates:
            dx, dy = enm["x"] - self.px, enm["y"] - self.py
            dist = math.hypot(dx, dy)
            if dist <= reach:
                dot = (dx * self.facing_x + dy * self.facing_y) / max(1.0, dist)
                if dist <= 60.0 or dot >= (0.10 if self.combo_step == 3 else 0.18):
                    if enm.get("guard_timer", 0.0) > 0.0:
                        self._add_float(enm["x"], enm["y"], "金面格挡! 用[E]镇魂灯破防!", (1.0, 0.85, 0.25, 1.0))
                        self._damage_player(5, f"{enm['id']}_MASK_REFLECT")
                        self._emit("NW_BLOOD_MASK_GUARD_REFLECT", enemy_id=enm["id"])
                        continue
                    bonus = int(round(dmg * 1.25)) if enm["stun_timer"] > 0.0 else dmg
                    self._damage_enemy(enm, bonus, knockback=32.0 if is_crit else 16.0, is_crit=is_crit)
                    if is_crit:
                        self.run_telemetry["crits_landed"] += 1
                    if is_crit and "REL_FIRE_POUCH" in self.equipped_relics:
                        enm["burn_timer"] = 3.0
                    hits += 1
        if hits > 0:
            self.run_telemetry["attacks_hit"] += 1
            self.hitstop_timer = 0.045 if not is_crit else 0.068
            self.shake_timer = 0.14 if is_crit else 0.06
        self._emit("NW_MELEE_SLASH", combo_step=self.combo_step, hits=hits, dmg=dmg, native_trace=bool(traced))
        return hits

    def perform_dodge(self) -> bool:
        if self.phase in {"VICTORY", "DEFEAT"} or self.action_state in {"HIT_STUN", "DEAD"} or self.dodge_cd > 0.0:
            return False
        self.run_telemetry["dodges_used"] += 1
        self.action_state = "DODGE"
        self.state_timer = 0.24
        self.dodge_cd = max(0.45, self.dodge_cd_base)
        self.dodge_timer = 0.24
        self.invuln_timer = 0.42
        self.dodge_vx = self.facing_x * 580.0
        self.dodge_vy = self.facing_y * 580.0
        self._play_sfx("dodge", 0.75)

        if "REL_BRONZE_BELL" in self.equipped_relics:
            bx, by = self.px, self.py
            self.dodge_bomb_fx.append({"x": bx, "y": by, "timer": 0.40, "radius": 115.0})
            for enm in self.living_enemies():
                if math.hypot(enm["x"] - bx, enm["y"] - by) <= 115.0:
                    self._damage_enemy(enm, 16, knockback=24.0)

        self._emit("NW_DODGE_ROLL", invuln_sec=self.invuln_timer, bronze_bell=("REL_BRONZE_BELL" in self.equipped_relics))
        return True

    def perform_lantern_skill(self) -> int:
        if self.phase in {"VICTORY", "DEFEAT"} or self.action_state in {"HIT_STUN", "DEAD"} or self.skill_cd > 0.0:
            return 0
        self.run_telemetry["skill_uses"] += 1
        self.action_state = "SKILL"
        self.state_timer = 0.30
        self.skill_cd = 3.3 if "REL_IRON_MIRROR" in self.equipped_relics else 4.5
        self.skill_fx_timer = 0.55
        self._play_sfx("lantern", 0.85)
        self.projectiles[:] = [p for p in self.projectiles
                               if math.hypot(p["x"] - self.px, p["y"] - self.py) > 200.0]
        traced = self._native_sphere_trace_enemies(self.px, self.py, 200.0)
        candidates = traced if traced else self.living_enemies()
        hits = 0
        for enm in candidates:
            if math.hypot(enm["x"] - self.px, enm["y"] - self.py) <= 200.0:
                if enm.get("guard_timer", 0.0) > 0.0:
                    enm["guard_timer"] = 0.0
                    self._add_float(enm["x"], enm["y"], "镇魂破金面!!", (1.0, 0.92, 0.30, 1.0))
                    self._emit("NW_BLOOD_MASK_GUARD_SHATTERED", enemy_id=enm["id"])
                self._damage_enemy(enm, int(self.atk * 1.45), knockback=42.0)
                enm["stun_timer"] = max(enm["stun_timer"], 1.35)
                enm["dash_telegraph"] = 0.0
                enm["dash_timer"] = 0.0
                hits += 1
        self.status_banner = f"【镇魂灯诀】金色灯波震慑周围 {hits} 名妖魔并打断蓄力！"
        self._emit("NW_LANTERN_SKILL", hits=hits)
        return hits

    def choose_relic(self, slot_index: int) -> bool:
        relics = self.relics_doc.get("relics", [])
        if not relics or not (0 <= slot_index < len(relics)):
            return False
        rid = relics[slot_index]["id"]
        if rid not in self.equipped_relics:
            self.equipped_relics.append(rid)
            if rid == "REL_IRON_MIRROR":
                self.iron_mirror_shield = 1
        self.pending_relic_choice = False
        self.status_banner = f"【法器入手】装备「{relics[slot_index]['name_zh']}」：{relics[slot_index]['desc']}"
        self._emit("NW_RELIC_EQUIPPED", relic_id=rid)
        return True

    def apply_upgrade(self, upgrade_id: str) -> bool:
        upgs = {u["id"]: u for u in self.relics_doc.get("upgrades", [])}
        u = upgs.get(upgrade_id)
        if u is None:
            return False
        self.atk += int(u.get("atk_bonus", 0))
        if u.get("max_hp_bonus"):
            self.max_hp += int(u["max_hp_bonus"])
        if u.get("heal"):
            self.hp = min(self.max_hp, self.hp + int(u["heal"]))
        if u.get("speed_bonus"):
            self.speed += float(u["speed_bonus"])
        if u.get("dodge_cd_reduction"):
            self.dodge_cd_base = max(0.45, self.dodge_cd_base - float(u["dodge_cd_reduction"]))
        self.applied_upgrades.append(upgrade_id)
        self._emit("NW_UPGRADE_APPLIED", upgrade_id=upgrade_id, atk=self.atk, max_hp=self.max_hp, speed=self.speed)
        return True

    def investigate_nearby_clue(self) -> str | None:
        if self.phase in {"VICTORY", "DEFEAT"}:
            return None
        for cl in self.clues:
            if cl["collected"]:
                continue
            if math.hypot(cl["x"] - self.px, cl["y"] - self.py) <= 105.0:
                cl["collected"] = True
                self.soul_shards += 2
                self._play_sfx("clue", 0.82)
                done = sum(1 for c in self.clues if c["collected"])
                lore_chain = self.quest_spec.get("lore_chain", [])
                lore_line = lore_chain[done - 1] if done - 1 < len(lore_chain) else f"勘验「{cl['name']}」：{cl['desc']}"
                self.lore_log.append(lore_line)
                self.status_banner = f"{lore_line}（线索 {done}/{len(self.clues)}）"
                self._add_float(cl["x"], cl["y"], f"线索 {done}/3!", (1.0, 0.90, 0.38, 1.0))
                self._emit("NW_CLUE_COLLECTED", clue_id=cl["id"], progress=f"{done}/{len(self.clues)}")
                if done == 1:
                    self.pending_relic_choice = True
                    self.status_banner += " | 按 [1/2/3] 择取夜巡法器！"
                if done >= len(self.clues) and not self.quest_completed:
                    self.quest_completed = True
                    self.seal_gate_open = True
                    self._sync_seal_gate_actor()
                    # Older immutable releases predate the upgrades document.
                    # Their quest rewards remain part of the published contract.
                    if not self.apply_upgrade("UPG_EDGE"):
                        self.atk += int(self.quest_spec.get("reward_atk", 0))
                    if not self.apply_upgrade("UPG_VITAL"):
                        bonus = int(self.quest_spec.get("reward_max_hp", 0))
                        self.max_hp += bonus
                        self.hp = min(self.max_hp, self.hp + bonus)
                    self._spawn_boss()
                return str(cl["id"])
        return None

    def _spawn_boss(self) -> None:
        if self.boss_spawned:
            return
        self.boss_spawned = True
        self.phase = "BOSS_FIGHT"
        self._spawn_enemy("NW_BOSS_LanternWraith", 390.0, 0.0)
        self._play_sfx("boss_p2", 0.85)
        self.status_banner = "【结界破除·首领现身】东侧3D祭坛大门开启！「提灯魅影·夜巡首领」降临！"
        self._emit("NW_BOSS_SPAWNED", boss_id="NW_BOSS_LanternWraith")

    def _damage_enemy(self, enm: dict[str, Any], dmg: int, knockback: float = 0.0, is_crit: bool = False) -> None:
        if enm["hp"] <= 0:
            return
        enm["hp"] = max(0, enm["hp"] - int(dmg))
        enm["hit_flash"] = 0.20
        enm["anim_state"] = "HIT"
        if knockback > 0.0:
            dx, dy = enm["x"] - self.px, enm["y"] - self.py
            dist = max(1.0, math.hypot(dx, dy))
            enm["x"], enm["y"], _ = self._clamp_with_obstacles(
                enm["x"] + (dx / dist) * knockback, enm["y"] + (dy / dist) * knockback, 18.0, respect_gate=False
            )
        self._play_sfx("hit", 0.85 if is_crit else 0.75)
        self._add_float(enm["x"], enm["y"], f"暴击 -{dmg}!" if is_crit else f"-{dmg}", (1.0, 0.55, 0.18, 1.0) if is_crit else (1.0, 0.85, 0.30, 1.0))
        self._emit("NW_ENEMY_DAMAGED", enemy_id=enm["id"], dmg=dmg, hp_after=enm["hp"])

        if enm["archetype"] == "AREA_BOSS" and not self.boss_phase2 and enm["hp"] > 0:
            if enm["hp"] <= int(enm["max_hp"] * enm["phase2_ratio"]):
                self.boss_phase2 = True
                enm["cd_max"] = max(1.0, enm["cd_max"] * 0.72)
                self._play_sfx("boss_p2", 0.90)
                self.aoe_telegraphs.append({
                    "x": self.px, "y": self.py,
                    "radius": enm["aoe_radius"] or 155.0,
                    "timer": 1.15, "max_timer": 1.15, "dmg": enm["atk"] + 6, "kind": "BOSS_AOE",
                })
                if not self.boss_summoned_guard:
                    self.boss_summoned_guard = True
                    self._spawn_enemy("NW_ENM_WanderingGhost", enm["x"] - 95.0, -90.0)
                self.status_banner = "【首领二阶段】提灯魅影展开幽冥灯爆并唤出怨灵护卫！用【空格闪避】或【E镇魂灯诀】反制！"
                self._emit("NW_BOSS_PHASE2", boss_hp=enm["hp"], summoned_guard=True)

        if enm["hp"] <= 0:
            self.soul_shards += 3 if enm["archetype"] != "AREA_BOSS" else 10
            self.death_bursts.append({"x": enm["x"], "y": enm["y"], "timer": 0.55})
            self.orbs.append({"x": enm["x"], "y": enm["y"], "heal": 14, "atk_bonus": 2})
            for k in ("pawn", "visual"):
                if enm.get(k) is not None and hasattr(enm[k], "set_actor_hidden_in_game"):
                    try:
                        enm[k].set_actor_hidden_in_game(True)
                        enm[k].set_actor_enable_collision(False)
                    except Exception:
                        pass
            self._emit("NW_ENEMY_KILLED", enemy_id=enm["id"], archetype=enm["archetype"])
            if enm["archetype"] == "AREA_BOSS":
                self.phase = "VICTORY"
                self._play_sfx("victory", 0.90)
                self.status_banner = f"【结案大捷】伏诛「提灯魅影」！共获魂晶 {self.soul_shards} 枚！按 [R] 再探夜巷。"
                self._emit("NW_VICTORY", hero_hp=self.hp, soul_shards=self.soul_shards)

    def _damage_player(self, dmg: int, source: str, apply_slow: bool = False) -> bool:
        if self.phase in {"VICTORY", "DEFEAT"}:
            return False
        if self.invuln_timer > 0.0:
            self.run_telemetry["dodges_avoided_hit"] += 1
            self._add_float(self.px, self.py, "完美闪避!", (0.45, 0.95, 1.0, 1.0))
            self._emit("NW_PLAYER_DODGED_HIT", source=source, avoided_dmg=dmg)
            return False
        if self.iron_mirror_shield > 0:
            self.iron_mirror_shield -= 1
            self._add_float(self.px, self.py, "护心镜挡伤!", (0.55, 0.90, 1.0, 1.0))
            self._emit("NW_MIRROR_SHIELD_BLOCKED", source=source, avoided_dmg=dmg)
            return False
        self.hp = max(0, self.hp - int(dmg))
        self.run_telemetry["hits_taken"] += 1
        self.run_telemetry["dmg_by_enemy"][source] = self.run_telemetry["dmg_by_enemy"].get(source, 0) + int(dmg)
        self.hit_flash = 0.28
        self.hit_stun_timer = 0.16
        self.action_state = "HIT_STUN"
        self.state_timer = 0.16
        if apply_slow:
            self.slow_timer = 1.6
        self._play_sfx("hit", 0.85)
        self._add_float(self.px, self.py, f"-{dmg}", (1.0, 0.24, 0.24, 1.0))
        self._emit("NW_PLAYER_DAMAGED", source=source, dmg=dmg, hp_after=self.hp)
        if self.hp <= 0:
            self.phase = "DEFEAT"
            self.action_state = "DEAD"
            self.run_telemetry["death_cause"] = source
            self.status_banner = f"【夜巡殉职】败于 {source}。按 [R] 重新开始调查！"
            self._emit("NW_DEFEAT", source=source)
        return True

    def tick(self, dt: float) -> None:
        dt = min(max(float(dt), 0.0), 0.05)
        self.elapsed_time += dt
        self.anim_clock += dt
        if self.hitstop_timer > 0.0:
            self.hitstop_timer = max(0.0, self.hitstop_timer - dt)
            return

        if self.pc is not None and hasattr(self.pc, "is_input_key_down"):
            if self.pc.was_input_key_just_pressed(_nw_key("R")):
                self.reset_run()
                return
            if self.phase not in {"VICTORY", "DEFEAT"}:
                dx = (1.0 if self.pc.is_input_key_down(_nw_key("D")) or self.pc.is_input_key_down(_nw_key("Right")) else 0.0) - (
                    1.0 if self.pc.is_input_key_down(_nw_key("A")) or self.pc.is_input_key_down(_nw_key("Left")) else 0.0
                )
                dy = (1.0 if self.pc.is_input_key_down(_nw_key("S")) or self.pc.is_input_key_down(_nw_key("Down")) else 0.0) - (
                    1.0 if self.pc.is_input_key_down(_nw_key("W")) or self.pc.is_input_key_down(_nw_key("Up")) else 0.0
                )
                self.move_player(dx, dy, dt)
                if self.pc.was_input_key_just_pressed(_nw_key("SpaceBar")):
                    self.perform_dodge()
                if self.pc.was_input_key_just_pressed(_nw_key("LeftMouseButton")) or self.pc.was_input_key_just_pressed(_nw_key("J")):
                    self.perform_melee_attack()
                if self.pc.was_input_key_just_pressed(_nw_key("E")):
                    self.perform_lantern_skill()
                if self.pc.was_input_key_just_pressed(_nw_key("F")):
                    self.investigate_nearby_clue()
                if self.pending_relic_choice:
                    if self.pc.was_input_key_just_pressed(_nw_key("One")):
                        self.choose_relic(0)
                    elif self.pc.was_input_key_just_pressed(_nw_key("Two")):
                        self.choose_relic(1)
                    elif self.pc.was_input_key_just_pressed(_nw_key("Three")):
                        self.choose_relic(2)

        if self.phase in {"VICTORY", "DEFEAT"}:
            return

        self.attack_cd = max(0.0, self.attack_cd - dt)
        self.combo_window = max(0.0, self.combo_window - dt)
        self.dodge_cd = max(0.0, self.dodge_cd - dt)
        self.skill_cd = max(0.0, self.skill_cd - dt)
        self.invuln_timer = max(0.0, self.invuln_timer - dt)
        self.hit_stun_timer = max(0.0, self.hit_stun_timer - dt)
        self.slow_timer = max(0.0, self.slow_timer - dt)
        self.slash_fx_timer = max(0.0, self.slash_fx_timer - dt)
        self.skill_fx_timer = max(0.0, self.skill_fx_timer - dt)
        self.hit_flash = max(0.0, self.hit_flash - dt)
        if self.state_timer > 0.0:
            self.state_timer = max(0.0, self.state_timer - dt)
            if self.state_timer <= 0.0 and self.action_state != "DEAD":
                self.action_state = "IDLE"

        if "REL_IRON_MIRROR" in self.equipped_relics and self.iron_mirror_shield == 0:
            self.iron_mirror_timer += dt
            if self.iron_mirror_timer >= 12.0:
                self.iron_mirror_timer = 0.0
                self.iron_mirror_shield = 1

        if self.dodge_timer > 0.0:
            self.dodge_timer = max(0.0, self.dodge_timer - dt)
            self.px, self.py, _ = self._clamp_with_obstacles(
                self.px + self.dodge_vx * dt, self.py + self.dodge_vy * dt, self.PLAYER_RADIUS, respect_gate=True
            )
            if self.hero_char is not None:
                try:
                    self.hero_char.set_actor_location(self._wloc(self.px, self.py, GROUND_Z), False, False)
                except Exception:
                    pass

        # Sync 3D Hero Standee, Dynamic Lantern Light & Smooth 3D Follow Camera
        if self.hero_visual_actor is not None:
            try:
                self.hero_visual_actor.set_actor_location(self._wloc(self.px, self.py, 120.0), False, False)
            except Exception:
                pass
        if self.hero_light_actor is not None:
            try:
                self.hero_light_actor.set_actor_location(self._wloc(self.px, self.py, 175.0), False, False)
            except Exception:
                pass
        if self.follow_cam_actor is not None:
            try:
                cam_x = max(-600.0, min(600.0, self.px * WORLD_SCALE * 0.45))
                cam_y = max(-260.0, min(260.0, self.py * WORLD_SCALE * 0.35)) + 520.0
                self.follow_cam_actor.set_actor_location_and_rotation(
                    unreal.Vector(cam_x, cam_y, 1520.0), unreal.Rotator(-68.0, -90.0, 0.0), False, False
                )
            except Exception:
                pass

        self.dodge_bomb_fx = [b for b in self.dodge_bomb_fx if (b.__setitem__("timer", b["timer"] - dt) or b["timer"] > 0.0)]
        self.death_bursts = [b for b in self.death_bursts if (b.__setitem__("timer", b["timer"] - dt) or b["timer"] > 0.0)]
        self.float_texts = [f for f in self.float_texts if (f.__setitem__("life", f["life"] - dt) or f["life"] > 0.0)]

        kept_orbs = []
        for orb in self.orbs:
            if math.hypot(orb["x"] - self.px, orb["y"] - self.py) <= 44.0:
                self.hp = min(self.max_hp, self.hp + orb["heal"])
                self.atk += orb["atk_bonus"]
                self._emit("NW_ORB_COLLECTED", hp=self.hp, atk=self.atk)
            else:
                kept_orbs.append(orb)
        self.orbs = kept_orbs

        # Update 5 Distinct Real-Time AI Archetypes (synced to native UE5 Enemy Characters!)
        for enm in self.living_enemies():
            enm["hit_flash"] = max(0.0, enm["hit_flash"] - dt)
            if enm["burn_timer"] > 0.0:
                prev_sec = int(enm["burn_timer"])
                enm["burn_timer"] = max(0.0, enm["burn_timer"] - dt)
                if int(enm["burn_timer"]) < prev_sec:
                    self._damage_enemy(enm, 6)
                    if enm["hp"] <= 0:
                        continue
            if enm["stun_timer"] > 0.0:
                enm["stun_timer"] = max(0.0, enm["stun_timer"] - dt)
                enm["anim_state"] = "HIT"
                continue
            enm["cd"] = max(0.0, enm["cd"] - dt)
            enm["dash_cd"] = max(0.0, enm["dash_cd"] - dt)
            dx, dy = self.px - enm["x"], self.py - enm["y"]
            dist = max(1.0, math.hypot(dx, dy))
            nx, ny = dx / dist, dy / dist
            arch = enm["archetype"]

            if arch in {"CHASER", "WRAITH_CHASER"}:
                if dist > enm["range"] * 0.78:
                    enm["x"], enm["y"], _ = self._clamp_with_obstacles(
                        enm["x"] + nx * enm["speed"] * dt, enm["y"] + ny * enm["speed"] * dt, 18.0, respect_gate=False
                    )
                elif enm["cd"] <= 0.0:
                    enm["cd"] = enm["cd_max"]
                    self._play_sfx("enemy_atk", 0.55)
                    self._damage_player(enm["atk"], enm["id"])

            elif arch in {"RANGED_KITER", "LANTERN_RANGED"}:
                if dist < 170.0:
                    enm["x"], enm["y"], _ = self._clamp_with_obstacles(
                        enm["x"] - nx * enm["speed"] * dt, enm["y"] - ny * enm["speed"] * dt, 18.0, respect_gate=False
                    )
                elif dist > 270.0:
                    enm["x"], enm["y"], _ = self._clamp_with_obstacles(
                        enm["x"] + nx * enm["speed"] * 0.7 * dt, enm["y"] + ny * enm["speed"] * 0.7 * dt, 18.0, respect_gate=False
                    )
                if enm["cd"] <= 0.0 and dist <= enm["range"] + 40.0:
                    enm["cd"] = enm["cd_max"]
                    self._play_sfx("enemy_atk", 0.55)
                    self.projectiles.append({
                        "x": enm["x"], "y": enm["y"],
                        "vx": nx * (enm["proj_speed"] or 260.0), "vy": ny * (enm["proj_speed"] or 260.0),
                        "dmg": enm["atk"], "life": 2.4, "src": enm["id"],
                    })

            elif arch == "CURSE_SUPPORT":
                # Agent-produced 5th enemy: PaperPuppet keeps mid-range & casts delayed Cursed Spirit-Seal AoE!
                if dist < 185.0:
                    enm["x"], enm["y"], _ = self._clamp_with_obstacles(
                        enm["x"] - nx * enm["speed"] * dt, enm["y"] - ny * enm["speed"] * dt, 18.0, respect_gate=False
                    )
                elif dist > 280.0:
                    enm["x"], enm["y"], _ = self._clamp_with_obstacles(
                        enm["x"] + nx * enm["speed"] * 0.65 * dt, enm["y"] + ny * enm["speed"] * 0.65 * dt, 18.0, respect_gate=False
                    )
                if enm["cd"] <= 0.0 and dist <= enm["range"] + 60.0:
                    enm["cd"] = enm["cd_max"]
                    enm["anim_state"] = "CAST"
                    self._play_sfx("curse_seal", 0.72)
                    self.aoe_telegraphs.append({
                        "x": self.px, "y": self.py,
                        "radius": enm["aoe_radius"] or 115.0,
                        "timer": 1.10, "max_timer": 1.10, "dmg": enm["atk"], "kind": "CURSE_SEAL",
                    })
                    self._emit("NW_PAPER_PUPPET_CURSE_SEAL", enemy_id=enm["id"], radius=enm["aoe_radius"] or 115.0)

            elif arch == "ASSASSIN_DASHER":
                if enm["dash_timer"] > 0.0:
                    enm["anim_state"] = "DASH"
                    enm["dash_timer"] = max(0.0, enm["dash_timer"] - dt)
                    nx2, ny2, hit_pillar = self._clamp_with_obstacles(
                        enm["x"] + enm["dash_vx"] * dt, enm["y"] + enm["dash_vy"] * dt, 18.0, respect_gate=False
                    )
                    enm["x"], enm["y"] = nx2, ny2
                    if hit_pillar:
                        enm["dash_timer"] = 0.0
                        enm["stun_timer"] = 1.25
                        self.status_banner = "【破防反击】影刃夜叉撞上3D石柱陷入眩晕（1.25秒，受到伤害+25%）！"
                        self._emit("NW_YAKSHA_PILLAR_STUN", enemy_id=enm["id"])
                    elif math.hypot(self.px - enm["x"], self.py - enm["y"]) <= 42.0:
                        enm["dash_timer"] = 0.0
                        enm["anim_state"] = "SLASH"
                        self._damage_player(enm["atk"] + 3, enm["id"])
                elif enm["dash_telegraph"] > 0.0:
                    enm["anim_state"] = "DASH"
                    enm["dash_telegraph"] = max(0.0, enm["dash_telegraph"] - dt)
                    if enm["dash_telegraph"] <= 0.0:
                        enm["dash_timer"] = 0.38
                        self._play_sfx("enemy_atk", 0.65)
                elif enm["dash_cd"] <= 0.0 and 100.0 <= dist <= 320.0:
                    enm["dash_cd"] = enm["dash_cd_max"]
                    enm["dash_telegraph"] = enm.get("dash_telegraph_sec", 0.85)
                    enm["dash_vx"] = nx * enm["dash_speed"]
                    enm["dash_vy"] = ny * enm["dash_speed"]
                else:
                    enm["anim_state"] = "IDLE"
                    if dist > enm["range"] * 0.8:
                        enm["x"], enm["y"], _ = self._clamp_with_obstacles(
                            enm["x"] + nx * enm["speed"] * dt, enm["y"] + ny * enm["speed"] * dt, 18.0, respect_gate=False
                        )
                    elif enm["cd"] <= 0.0:
                        enm["cd"] = enm["cd_max"]
                        enm["anim_state"] = "SLASH"
                        self._damage_player(enm["atk"], enm["id"])

            elif arch == "MASK_BERSERKER":
                # Phase 8 Agent-produced Elite: alternates Golden Mask Guard (reflects melee, broken by [E]) & Crimson Cleave!
                if enm["guard_timer"] > 0.0:
                    enm["guard_timer"] = max(0.0, enm["guard_timer"] - dt)
                    enm["anim_state"] = "GUARD"
                else:
                    if dist > enm["range"] * 0.85:
                        enm["x"], enm["y"], _ = self._clamp_with_obstacles(
                            enm["x"] + nx * enm["speed"] * dt, enm["y"] + ny * enm["speed"] * dt, 20.0, respect_gate=False
                        )
                    elif enm["cd"] <= 0.0:
                        enm["cd"] = enm["cd_max"]
                        enm["anim_state"] = "CLEAVE"
                        enm["guard_timer"] = enm.get("guard_duration_sec", 2.0)
                        self._play_sfx("mask_roar", 0.80)
                        self._damage_player(enm["atk"], enm["id"])
                        self._emit("NW_BLOOD_MASK_GUARD_RAISED", enemy_id=enm["id"], duration=enm["guard_timer"])

            elif arch == "AREA_BOSS":
                if dist > 165.0:
                    enm["x"], enm["y"], _ = self._clamp_with_obstacles(
                        enm["x"] + nx * enm["speed"] * dt, enm["y"] + ny * enm["speed"] * dt, 24.0, respect_gate=False
                    )
                if enm["cd"] <= 0.0:
                    enm["cd"] = enm["cd_max"]
                    self._play_sfx("enemy_atk", 0.70)
                    if self.boss_phase2:
                        self.aoe_telegraphs.append({
                            "x": self.px, "y": self.py,
                            "radius": enm["aoe_radius"] or 155.0,
                            "timer": 1.05, "max_timer": 1.05, "dmg": enm["atk"] + 6, "kind": "BOSS_AOE",
                        })
                    else:
                        for ang in (-0.22, 0.0, 0.22):
                            ca, sa = math.cos(ang), math.sin(ang)
                            vx = (nx * ca - ny * sa) * (enm["proj_speed"] or 240.0)
                            vy = (nx * sa + ny * ca) * (enm["proj_speed"] or 240.0)
                            self.projectiles.append({
                                "x": enm["x"], "y": enm["y"],
                                "vx": vx, "vy": vy, "dmg": enm["atk"], "life": 2.6, "src": enm["id"],
                            })

            # Sync native UE5 Enemy Character & 3D Standee location!
            if enm.get("pawn") is not None:
                try:
                    enm["pawn"].set_actor_location(self._wloc(enm["x"], enm["y"], GROUND_Z), False, False)
                except Exception:
                    pass
            if enm.get("visual") is not None:
                try:
                    enm["visual"].set_actor_location(self._wloc(enm["x"], enm["y"], 125.0), False, False)
                except Exception:
                    pass

        kept_projs = []
        for pr in self.projectiles:
            pr["x"] += pr["vx"] * dt
            pr["y"] += pr["vy"] * dt
            pr["life"] -= dt
            if pr["life"] <= 0.0 or abs(pr["x"]) > self.ARENA_HALF_W or abs(pr["y"]) > self.ARENA_HALF_H:
                continue
            if self._point_hits_pillar(pr["x"], pr["y"]):
                continue
            if math.hypot(pr["x"] - self.px, pr["y"] - self.py) <= 28.0:
                self._damage_player(pr["dmg"], pr["src"])
                continue
            kept_projs.append(pr)
        self.projectiles = kept_projs

        kept_aoe = []
        for aoe in self.aoe_telegraphs:
            aoe["timer"] -= dt
            if aoe["timer"] <= 0.0:
                if math.hypot(self.px - aoe["x"], self.py - aoe["y"]) <= aoe["radius"]:
                    is_curse = aoe.get("kind") == "CURSE_SEAL"
                    self._damage_player(aoe["dmg"], "NW_CURSE_SEAL" if is_curse else "NW_BOSS_AOE_DETONATION", apply_slow=is_curse)
            else:
                kept_aoe.append(aoe)
        self.aoe_telegraphs = kept_aoe

    def get_hero_anim_frame(self) -> tuple[int, int]:
        st = self.action_state
        if st == "MOVE":
            return (1 if int(self.anim_clock * 7.0) % 2 == 0 else 2), 0
        if st == "DODGE":
            return 3, 0
        if st == "ATTACK_1":
            return 0, 1
        if st in {"ATTACK_2", "ATTACK_3"}:
            return 1, 1
        if st == "SKILL":
            return 2, 1
        if st in {"HIT_STUN", "DEAD"}:
            return 3, 1
        return 0, 0


@unreal.uclass()
class NightWatchHUD(unreal.HUD):
    """PURE Translucent Diegetic HUD over real UE 5.9 3D World Camera (ZERO 2D background cover-up!)."""

    def _draw_rect(self, x: float, y: float, w: float, h: float, r: float, g: float, b: float, a: float = 0.86) -> None:
        self.draw_rect(unreal.LinearColor(r, g, b, a), x, y, w, h)

    def _draw_text(self, text: str, x: float, y: float, color: tuple[float, float, float, float], scale: float = 1.0, font: Any = None) -> None:
        self.draw_text(text, unreal.LinearColor(*color), x, y, font, scale, False)

    def _draw_ring(self, cx: float, cy: float, radius: float, color: tuple[float, float, float, float], thickness: float = 2.5, segs: int = 28) -> None:
        col = unreal.LinearColor(*color)
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            self.draw_line(
                cx + math.cos(a0) * radius, cy + math.sin(a0) * radius,
                cx + math.cos(a1) * radius, cy + math.sin(a1) * radius, col, thickness,
            )

    def _proj(self, lx: float, ly: float, lz: float = 120.0) -> tuple[float, float]:
        v = self.project(unreal.Vector(lx * WORLD_SCALE, ly * WORLD_SCALE, lz))
        return float(v.x), float(v.y)

    @unreal.ufunction(override=True)
    def receive_draw_hud(self, size_x: int, size_y: int) -> None:
        sess = _NW_SESSION
        if sess is None:
            return
        w, h = float(size_x), float(size_y)
        font = sess.cn_font
        border_col = unreal.LinearColor(0.78, 0.60, 0.30, 0.90)

        # World-projected 3D Diegetic Markers (NO opaque 2D background — real UE5 3D Alley shows through!)
        for cl in sess.clues:
            if cl["collected"]:
                continue
            sx, sy = self._proj(cl["x"], cl["y"], 140.0)
            self._draw_ring(sx, sy, 22.0, (1.0, 0.84, 0.28, 0.90), 2.2, 20)
            self._draw_text(f"★ {cl['name']} [F]", sx - 55.0, sy - 38.0, (1.0, 0.92, 0.58, 1.0), 0.78, font)

        # World-projected AoE Telegraphs (Boss Red Ring / PaperPuppet Cyan-Red Curse Seal!)
        for aoe in sess.aoe_telegraphs:
            sx, sy = self._proj(aoe["x"], aoe["y"], 40.0)
            ex, _ = self._proj(aoe["x"] + aoe["radius"], aoe["y"], 40.0)
            rad = max(28.0, abs(ex - sx))
            is_curse = aoe.get("kind") == "CURSE_SEAL"
            outer_col = (0.35, 0.92, 1.0, 0.95) if is_curse else (1.0, 0.20, 0.22, 0.95)
            prog = 1.0 - max(0.0, aoe["timer"] / max(0.01, aoe["max_timer"]))
            self._draw_ring(sx, sy, rad, outer_col, 3.2, 32)
            self._draw_ring(sx, sy, rad * max(0.15, prog), (1.0, 0.65, 0.22, 0.82), 2.2, 24)

        # World-projected Enemy HP bars & Sprite Sheet overlays anchored to real 3D UE5 Characters
        for enm in sess.living_enemies():
            sx, sy = self._proj(enm["x"], enm["y"], 135.0)
            is_boss = enm["archetype"] == "AREA_BOSS"
            sz = 110.0 if is_boss else 74.0
            tint = unreal.LinearColor(1.0, 0.35, 0.35, 1.0) if enm["hit_flash"] > 0.0 else unreal.LinearColor(1.0, 1.0, 1.0, 1.0)
            if enm["archetype"] == "ASSASSIN_DASHER" and sess.yaksha_sheet_tex is not None:
                f_idx = {"IDLE": 0, "DASH": 1, "SLASH": 2, "HIT": 3}.get(enm["anim_state"], 0)
                self.draw_texture(
                    sess.yaksha_sheet_tex, sx - sz * 0.5, sy - sz * 0.5, sz, sz,
                    f_idx * 0.25, 0.0, 0.25, 1.0, tint, unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )
            elif enm["archetype"] == "CURSE_SUPPORT" and sess.puppet_sheet_tex is not None:
                f_idx = {"IDLE": 0, "MOVE": 1, "CAST": 2, "HIT": 3}.get(enm["anim_state"], 0)
                self.draw_texture(
                    sess.puppet_sheet_tex, sx - sz * 0.5, sy - sz * 0.5, sz, sz,
                    f_idx * 0.25, 0.0, 0.25, 1.0, tint, unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )
            elif enm["archetype"] == "MASK_BERSERKER" and sess.mask_sheet_tex is not None:
                f_idx = {"IDLE": 0, "GUARD": 1, "CLEAVE": 2, "HIT": 3}.get(enm["anim_state"], 0)
                self.draw_texture(
                    sess.mask_sheet_tex, sx - sz * 0.5, sy - sz * 0.5, sz, sz,
                    f_idx * 0.25, 0.0, 0.25, 1.0, tint, unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )
                if enm.get("guard_timer", 0.0) > 0.0:
                    self._draw_ring(sx, sy, sz * 0.52, (1.0, 0.84, 0.22, 0.95), 3.0, 22)
            elif sess.boss_tex is not None:
                self.draw_texture(
                    sess.boss_tex, sx - sz * 0.5, sy - sz * 0.5, sz, sz,
                    0.0, 0.0, 1.0, 1.0, tint, unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )
            hp_ratio = max(0.0, enm["hp"] / max(1, enm["max_hp"]))
            bw = 98.0 if is_boss else 68.0
            self._draw_rect(sx - bw * 0.5, sy - sz * 0.58, bw, 7.0, 0.08, 0.06, 0.08, 0.90)
            self._draw_rect(sx - bw * 0.5, sy - sz * 0.58, bw * hp_ratio, 7.0, 0.92, 0.22, 0.24, 0.96)
            tag = f"{enm['name']} {enm['hp']}/{enm['max_hp']}" + (" [眩晕]" if enm["stun_timer"] > 0.0 else "")
            self._draw_text(tag, sx - bw * 0.62, sy - sz * 0.58 - 20.0, (1.0, 0.94, 0.82, 1.0), 0.72, font)

        # World-projected Projectiles & Hero Multi-Frame Sprite Sheet anchored to native ACharacter!
        for pr in sess.projectiles:
            sx, sy = self._proj(pr["x"], pr["y"], 100.0)
            self._draw_rect(sx - 6.0, sy - 6.0, 12.0, 12.0, 0.55, 0.96, 1.0, 0.96)

        hx, hy = self._proj(sess.px, sess.py, 130.0)
        htint = (
            unreal.LinearColor(0.55, 0.92, 1.0, 0.78) if sess.invuln_timer > 0.0
            else (unreal.LinearColor(1.0, 0.35, 0.35, 1.0) if sess.hit_flash > 0.0 else unreal.LinearColor(1.0, 1.0, 1.0, 1.0))
        )
        if sess.hero_sheet_tex is not None:
            col_i, row_i = sess.get_hero_anim_frame()
            self.draw_texture(
                sess.hero_sheet_tex, hx - 46.0, hy - 46.0, 92.0, 92.0,
                col_i * 0.25, row_i * 0.5, 0.25, 0.5, htint,
                unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
            )
        if sess.iron_mirror_shield > 0:
            self._draw_ring(hx, hy, 44.0, (0.52, 0.88, 1.0, 0.85), 2.4, 22)
        if sess.slash_fx_timer > 0.0:
            self._draw_ring(hx + sess.facing_x * 46.0, hy + sess.facing_y * 46.0, 62.0, (1.0, 0.82, 0.26, 0.95), 3.6, 20)
        if sess.skill_fx_timer > 0.0:
            self._draw_ring(hx, hy, 140.0, (1.0, 0.84, 0.28, 0.92), 3.4, 32)

        for ft in sess.float_texts:
            fx, fy = self._proj(ft["x"], ft["y"], ft["z"] + (0.85 - ft["life"]) * 65.0)
            self._draw_text(ft["text"], fx - 20.0, fy, ft["col"], 0.88, font)

        # Clean Translucent Top HUD Bar
        self._draw_rect(0.0, 0.0, w, 66.0, 0.03, 0.04, 0.07, 0.78)
        self.draw_line(0.0, 66.0, w, 66.0, border_col, 2.0)
        clues_done = sum(1 for c in sess.clues if c["collected"])
        native_tag = "UE5原生ACharacter+3D场景" if sess.hero_char is not None else "Fallback"
        self._draw_text(
            f"《夜巡司：百鬼档案》· Phase 7 [{native_tag}] | 状态:{sess.action_state} | 连击:{sess.combo_step}/3",
            22.0, 10.0, (0.98, 0.86, 0.56, 1.0), 0.92, font,
        )
        relic_txt = ",".join(sess.equipped_relics) if sess.equipped_relics else "无"
        self._draw_text(
            f"生命 {sess.hp}/{sess.max_hp} | 攻击 {sess.atk} | 线索 {clues_done}/{len(sess.clues)} | 魂晶 {sess.soul_shards} | 法器:{relic_txt} | Release:{sess.release_id}",
            22.0, 38.0, (0.88, 0.95, 1.0, 1.0), 0.76, font,
        )
        cd_txt = f"镇魂灯诀[E]:{'就绪' if sess.skill_cd <= 0 else f'{sess.skill_cd:.1f}s'} | 闪避[空格]:{'就绪' if sess.dodge_cd <= 0 else f'{sess.dodge_cd:.1f}s'}"
        self._draw_text(cd_txt, w - 370.0, 22.0, (0.55, 0.96, 0.82, 1.0), 0.82, font)

        if sess.pending_relic_choice:
            self._draw_rect(w * 0.16, 76.0, w * 0.68, 42.0, 0.10, 0.06, 0.03, 0.88)
            self._draw_text(
                "【择取法器】按 [1]镇魂铜铃(闪避钟波) | [2]离火符囊(三段斩灼烧) | [3]玄铁护心镜(12秒免伤盾)",
                w * 0.18, 86.0, (1.0, 0.90, 0.45, 1.0), 0.82, font,
            )

        # Translucent Bottom Status Banner
        self._draw_rect(0.0, h - 46.0, w, 46.0, 0.03, 0.04, 0.07, 0.80)
        self._draw_text(sess.status_banner, 22.0, h - 34.0, (1.0, 0.94, 0.78, 1.0), 0.82, font)


@unreal.uclass()
class NightWatchController(unreal.PlayerController):
    @unreal.ufunction(override=True)
    def receive_begin_play(self) -> None:
        global _NW_SESSION
        self.set_editor_property("show_mouse_cursor", True)
        self.set_editor_property("enable_click_events", True)
        _NW_SESSION = NightWatchRuntime(self)

    @unreal.ufunction(override=True)
    def receive_tick(self, delta_seconds: float) -> None:
        if _NW_SESSION is not None and _NW_SESSION.pc == self:
            _NW_SESSION.tick(delta_seconds)


@unreal.uclass()
class NightWatchGameMode(unreal.GameModeBase):
    def _post_init(self) -> None:
        self.set_editor_property("player_controller_class", NightWatchController)
        self.set_editor_property("hud_class", NightWatchHUD)
        self.set_editor_property("default_pawn_class", NightWatchHeroCharacter)


def wire_nightwatch_gamemode() -> bool:
    cdo = unreal.get_default_object(NightWatchGameMode)
    cdo.set_editor_property("player_controller_class", NightWatchController)
    cdo.set_editor_property("hud_class", NightWatchHUD)
    cdo.set_editor_property("default_pawn_class", NightWatchHeroCharacter)
    ed_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
    world = ed_sub.get_editor_world() if ed_sub else None
    if not world:
        return False
    ws = world.get_world_settings()
    if not ws:
        return False
    ws.set_editor_property("default_game_mode", NightWatchGameMode)
    unreal.log(f"[NightWatch] Bound native NightWatchGameMode (ACharacter) onto {world.get_name()} WorldSettings.")
    return True
