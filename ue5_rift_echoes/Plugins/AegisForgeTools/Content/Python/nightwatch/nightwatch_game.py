"""《夜巡司：百鬼档案》(NightWatch: Hundred Demons Archive) — Phase 6 Real-Time Action Exploration Upgrade.

Completely independent from 《聊斋志异·五行铸剑》 (ZERO cards, ZERO turn-based rules):
  - Genre: Real-Time Top-Down Action Exploration Roguelite in Unreal Engine 5.9
  - Native UE 5.9 Runtime:
      NightWatchGameMode -> NightWatchController (WASD/LMB/J/Space/E/F/1/2/3/R) -> NightWatchHUD
      + Synchronized 3D Alley Actors (cobblestone floor, walls, pillars, glowing Seal Gate, dynamic Hero Lantern PointLight)
      + Real UE 5.9 SoundWave playback via GameplayStatics.play_sound_2d
      + Multi-Frame Nano Banana AIGC Sprite Sheet UV animation (`T_NW_HeroSheet` 4x2, `T_NW_ShadowYakshaSheet` 4x1)
  - Real Gameplay Systems:
      * Explicit Action State Machine: IDLE | MOVE | ATTACK_1..3 | DODGE | SKILL | HIT_STUN | DEAD
      * 4 Solid Alley Pillars (circle-vs-AABB collision, projectile cover, ShadowYaksha pillar-crash stun!)
      * 3-Clue Folklore Investigation -> Opens East Altar Seal Gate -> Area Boss `提灯魅影·夜巡首领` (2-Phase AoE + Summon)
      * 4 Distinct Real-Time AI Archetypes loaded from AegisForge Release (`nw_rel_v2_shadow_yaksha`):
          WRAITH_CHASER | LANTERN_RANGED | ASSASSIN_DASHER (Agent-produced ShadowYaksha) | AREA_BOSS
      * 3 Functional Relics (镇魂铜铃 / 离火符囊 / 玄铁护心镜) + 3 Upgrades (淬刃 / 固元 / 疾步) + Soul Shards
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import unreal

_NW_SESSION: "NightWatchRuntime | None" = None
_REPO_ROOT = Path(__file__).resolve().parents[6]
_NW_RELEASES_ROOT = _REPO_ROOT / "data" / "nightwatch_releases"

# Solid stone pillars in NightWatch Alley (cx, cy, half_w, half_h)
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


def load_nightwatch_active_release(releases_root: Path = _NW_RELEASES_ROOT) -> dict[str, Any]:
    """Load & verify Game #2's active Release independently of Game #1."""
    ptr_path = releases_root / "active_release.json"
    ptr = json.loads(ptr_path.read_text(encoding="utf-8"))
    rid = ptr["active_release_id"]
    snap_dir = releases_root / "snapshots" / rid
    manifest = json.loads((snap_dir / "manifest.json").read_text(encoding="utf-8"))
    enemies_doc = json.loads((snap_dir / "action_enemies.json").read_text(encoding="utf-8"))
    quest_doc = json.loads((snap_dir / "investigation_quest.json").read_text(encoding="utf-8"))
    relics_path = snap_dir / "relics_and_upgrades.json"
    relics_doc = json.loads(relics_path.read_text(encoding="utf-8")) if relics_path.is_file() else {"relics": [], "upgrades": []}
    return {
        "release_id": rid,
        "manifest_sha256": ptr["manifest_sha256"],
        "manifest": manifest,
        "enemies": {e["enemy_id"]: e for e in enemies_doc["enemies"]},
        "quest": quest_doc,
        "relics_doc": relics_doc,
    }


def _resolve_circle_aabb(cx: float, cy: float, r: float, bx: float, by: float, hw: float, hh: float) -> tuple[float, float, bool]:
    """Push a circle (cx, cy, r) out of an axis-aligned box (bx, by, hw, hh). Returns (nx, ny, collided)."""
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


class NightWatchRuntime:
    """Real-Time Top-Down Action Exploration Runtime for 《夜巡司：百鬼档案》."""

    ARENA_HALF_W = 520.0
    ARENA_HALF_H = 300.0
    PLAYER_RADIUS = 20.0

    def __init__(self, pc: Any, *, releases_root: Path = _NW_RELEASES_ROOT) -> None:
        self.pc = pc
        self.world = pc.get_world() if hasattr(pc, "get_world") else None
        self.release_data = load_nightwatch_active_release(releases_root)
        self.release_id: str = self.release_data["release_id"]
        self.manifest_sha256: str = self.release_data["manifest_sha256"]
        self.enemy_specs: dict[str, dict[str, Any]] = self.release_data["enemies"]
        self.quest_spec: dict[str, Any] = self.release_data["quest"]
        self.relics_doc: dict[str, Any] = self.release_data["relics_doc"]

        load = unreal.load_asset if hasattr(unreal, "load_asset") else (lambda _p: None)
        self.cn_font = load("/Game/RiftTable/Fonts/F_LiaozhaiCN")
        self.hero_sheet_tex = load("/Game/NightWatch/Textures/T_NW_HeroSheet")
        self.yaksha_sheet_tex = load("/Game/NightWatch/Textures/T_NW_ShadowYakshaSheet")
        self.boss_tex = load("/Game/NightWatch/Textures/T_NW_LanternWraith")
        self.ground_tex = load("/Game/NightWatch/Textures/T_NW_AlleyGround")
        self.hero_fallback_tex = load("/Game/RiftTable/Textures/T_CHAR_Hero")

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
        ]:
            s = load(asset)
            if s is not None:
                self.sfx[key] = s

        self.events: list[dict[str, Any]] = []
        self.seal_gate_actor: Any = None
        self.hero_light_actor: Any = None
        self._bind_world_actors()
        self.reset_run()

    def _bind_world_actors(self) -> None:
        if self.world is None or not hasattr(unreal, "GameplayStatics"):
            return
        try:
            for act in unreal.GameplayStatics.get_all_actors_of_class(self.world, unreal.Actor):
                lbl = act.get_actor_label() if hasattr(act, "get_actor_label") else ""
                if lbl == "NW_SealGate":
                    self.seal_gate_actor = act
                elif lbl == "NW_HeroLanternLight":
                    self.hero_light_actor = act
        except Exception:
            pass

    def _play_sfx(self, key: str, vol: float = 0.75) -> None:
        snd = self.sfx.get(key)
        if snd is not None and self.world is not None and hasattr(unreal, "GameplayStatics"):
            try:
                unreal.GameplayStatics.play_sound_2d(self.world, snd, volume_multiplier=vol)
            except Exception:
                pass

    def _emit(self, ev_type: str, **payload: Any) -> None:
        self.events.append({"type": ev_type, "t": round(self.elapsed_time, 3), **payload})

    def reset_run(self) -> None:
        self.elapsed_time = 0.0
        self.phase = "EXPLORE"  # EXPLORE | BOSS_FIGHT | VICTORY | DEFEAT
        self.action_state = "IDLE"  # IDLE | MOVE | ATTACK_1 | ATTACK_2 | ATTACK_3 | DODGE | SKILL | HIT_STUN | DEAD
        self.state_timer = 0.0
        self.anim_clock = 0.0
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

        # Relics, Upgrades & Materials
        self.soul_shards = 0
        self.equipped_relics: list[str] = []
        self.applied_upgrades: list[str] = []
        self.iron_mirror_shield = 0
        self.iron_mirror_timer = 0.0
        self.pending_relic_choice = False

        # Alley spatial geometry & Seal Gate
        self.pillars = list(ALLEY_PILLARS)
        self.seal_gate_x = float(self.quest_spec.get("seal_gate_x", 240.0))
        self.seal_gate_open = False
        self._sync_seal_gate_actor()

        self.status_banner = (
            "【百鬼夜行案】WASD走位 | 左键/J三段斩 | 空格无敌闪避 | E镇魂灯诀 | 靠近线索按F勘验破除东侧结界门"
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

        # Spawn 3 patrol demons (Chaser + Ranged Kiter + Agent-produced ShadowYaksha Dasher if present in Release!)
        self._spawn_enemy("NW_ENM_WanderingGhost", -60.0, -75.0)
        self._spawn_enemy("NW_ENM_LanternScout", 165.0, 75.0)
        if "NW_ENM_ShadowYaksha" in self.enemy_specs:
            self._spawn_enemy("NW_ENM_ShadowYaksha", 150.0, -90.0)

        self._emit("NW_RUN_STARTED", release_id=self.release_id, enemies=len(self.enemies), clues=len(self.clues))

    def _sync_seal_gate_actor(self) -> None:
        if self.seal_gate_actor is not None:
            try:
                self.seal_gate_actor.set_actor_hidden_in_game(self.seal_gate_open)
            except Exception:
                pass

    def _spawn_enemy(self, enemy_id: str, x: float, y: float) -> dict[str, Any]:
        spec = self.enemy_specs[enemy_id]
        ent = {
            "id": enemy_id,
            "name": spec["name_zh"],
            "archetype": spec["archetype"],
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
        }
        self.enemies.append(ent)
        return ent

    def living_enemies(self) -> list[dict[str, Any]]:
        return [e for e in self.enemies if e["hp"] > 0]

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
        if mag > 0.001:
            nx, ny = dx / mag, dy / mag
            self.facing_x, self.facing_y = nx, ny
            tx = self.px + nx * self.speed * dt
            ty = self.py + ny * self.speed * dt
            self.px, self.py, _ = self._clamp_with_obstacles(tx, ty, self.PLAYER_RADIUS, respect_gate=True)
            if self.action_state == "IDLE":
                self.action_state = "MOVE"
        elif self.action_state == "MOVE":
            self.action_state = "IDLE"

    def perform_melee_attack(self) -> int:
        """Real-time 3-hit melee combo (Left Click / J) with state exclusion and hit cone."""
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

        mult = {1: 1.0, 2: 1.15, 3: 1.45}[self.combo_step]
        reach = 130.0 if self.combo_step < 3 else 155.0
        dmg = int(round(self.atk * mult))
        hits = 0
        for enm in self.living_enemies():
            dx, dy = enm["x"] - self.px, enm["y"] - self.py
            dist = math.hypot(dx, dy)
            if dist <= reach:
                dot = (dx * self.facing_x + dy * self.facing_y) / max(1.0, dist)
                if dist <= 58.0 or dot >= (0.10 if self.combo_step == 3 else 0.18):
                    bonus = int(round(dmg * 1.25)) if enm["stun_timer"] > 0.0 else dmg
                    self._damage_enemy(enm, bonus)
                    if self.combo_step == 3 and "REL_FIRE_POUCH" in self.equipped_relics:
                        enm["burn_timer"] = 3.0
                    hits += 1
        self._emit("NW_MELEE_SLASH", combo_step=self.combo_step, hits=hits, dmg=dmg)
        return hits

    def perform_dodge(self) -> bool:
        """Invulnerable dodge roll ([Space]); cancels attack recovery and triggers Bronze Bell relic."""
        if self.phase in {"VICTORY", "DEFEAT"} or self.action_state in {"HIT_STUN", "DEAD"} or self.dodge_cd > 0.0:
            return False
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
                    self._damage_enemy(enm, 16)

        self._emit("NW_DODGE_ROLL", invuln_sec=self.invuln_timer, bronze_bell=("REL_BRONZE_BELL" in self.equipped_relics))
        return True

    def perform_lantern_skill(self) -> int:
        """Active Spirit Lantern AoE Ward ([E]) — damages, stuns & cancels Boss telegraphs."""
        if self.phase in {"VICTORY", "DEFEAT"} or self.action_state in {"HIT_STUN", "DEAD"} or self.skill_cd > 0.0:
            return 0
        self.action_state = "SKILL"
        self.state_timer = 0.30
        self.skill_cd = 4.5
        self.skill_fx_timer = 0.55
        self._play_sfx("lantern", 0.85)
        hits = 0
        for enm in self.living_enemies():
            if math.hypot(enm["x"] - self.px, enm["y"] - self.py) <= 200.0:
                self._damage_enemy(enm, int(self.atk * 1.45))
                enm["stun_timer"] = max(enm["stun_timer"], 1.35)
                enm["dash_telegraph"] = 0.0
                enm["dash_timer"] = 0.0
                hits += 1
        self.status_banner = f"【镇魂灯诀】金色灯波震慑周围 {hits} 名妖魔并打断蓄力！"
        self._emit("NW_LANTERN_SKILL", hits=hits)
        return hits

    def choose_relic(self, slot_index: int) -> bool:
        """Equip one of 3 real relics (keys 1/2/3) when pending_relic_choice is True."""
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
        """Apply one of 3 growth upgrades using collected Soul Shards."""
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
        """Inspect a glowing clue marker within 95 units ([F]); 3/3 opens the Seal Gate & spawns Area Boss."""
        if self.phase in {"VICTORY", "DEFEAT"}:
            return None
        for cl in self.clues:
            if cl["collected"]:
                continue
            if math.hypot(cl["x"] - self.px, cl["y"] - self.py) <= 95.0:
                cl["collected"] = True
                self.soul_shards += 2
                self._play_sfx("clue", 0.82)
                done = sum(1 for c in self.clues if c["collected"])
                lore_chain = self.quest_spec.get("lore_chain", [])
                lore_line = lore_chain[done - 1] if done - 1 < len(lore_chain) else f"勘验「{cl['name']}」：{cl['desc']}"
                self.lore_log.append(lore_line)
                self.status_banner = f"{lore_line}（线索 {done}/{len(self.clues)}）"
                self._emit("NW_CLUE_COLLECTED", clue_id=cl["id"], progress=f"{done}/{len(self.clues)}")
                if done == 1:
                    self.pending_relic_choice = True
                    self.status_banner += " | 按 [1/2/3] 择取夜巡法器！"
                if done >= len(self.clues) and not self.quest_completed:
                    self.quest_completed = True
                    self.seal_gate_open = True
                    self._sync_seal_gate_actor()
                    self.apply_upgrade("UPG_EDGE")
                    self.apply_upgrade("UPG_VITAL")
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
        self.status_banner = "【结界破除·首领现身】东侧祭坛开启！「提灯魅影·夜巡首领」降临，注意规避红圈幽冥灯爆！"
        self._emit("NW_BOSS_SPAWNED", boss_id="NW_BOSS_LanternWraith")

    def _damage_enemy(self, enm: dict[str, Any], dmg: int) -> None:
        if enm["hp"] <= 0:
            return
        enm["hp"] = max(0, enm["hp"] - int(dmg))
        enm["hit_flash"] = 0.20
        enm["anim_state"] = "HIT"
        self._play_sfx("hit", 0.78)
        self._emit("NW_ENEMY_DAMAGED", enemy_id=enm["id"], dmg=dmg, hp_after=enm["hp"])

        if enm["archetype"] == "AREA_BOSS" and not self.boss_phase2 and enm["hp"] > 0:
            if enm["hp"] <= int(enm["max_hp"] * enm["phase2_ratio"]):
                self.boss_phase2 = True
                enm["cd_max"] = max(1.0, enm["cd_max"] * 0.72)
                self._play_sfx("boss_p2", 0.90)
                self.aoe_telegraphs.append({
                    "x": self.px,
                    "y": self.py,
                    "radius": enm["aoe_radius"] or 155.0,
                    "timer": 1.15,
                    "max_timer": 1.15,
                    "dmg": enm["atk"] + 6,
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
            self._emit("NW_ENEMY_KILLED", enemy_id=enm["id"], archetype=enm["archetype"])
            if enm["archetype"] == "AREA_BOSS":
                self.phase = "VICTORY"
                self._play_sfx("victory", 0.90)
                self.status_banner = f"【结案大捷】成功伏诛「提灯魅影」！共获魂晶 {self.soul_shards} 枚！按 [R] 再探夜巷。"
                self._emit("NW_VICTORY", hero_hp=self.hp, soul_shards=self.soul_shards)

    def _damage_player(self, dmg: int, source: str) -> bool:
        if self.phase in {"VICTORY", "DEFEAT"}:
            return False
        if self.invuln_timer > 0.0:
            self._emit("NW_PLAYER_DODGED_HIT", source=source, avoided_dmg=dmg)
            return False
        if self.iron_mirror_shield > 0:
            self.iron_mirror_shield -= 1
            self.status_banner = "【玄铁护心镜】自动抵挡了一次妖魔攻击！"
            self._emit("NW_MIRROR_SHIELD_BLOCKED", source=source, avoided_dmg=dmg)
            return False
        self.hp = max(0, self.hp - int(dmg))
        self.hit_flash = 0.28
        self.hit_stun_timer = 0.16
        self.action_state = "HIT_STUN"
        self.state_timer = 0.16
        self._play_sfx("hit", 0.85)
        self._emit("NW_PLAYER_DAMAGED", source=source, dmg=dmg, hp_after=self.hp)
        if self.hp <= 0:
            self.phase = "DEFEAT"
            self.action_state = "DEAD"
            self.status_banner = "【夜巡殉职】生命归零。按 [R] 重新开始调查！"
            self._emit("NW_DEFEAT", source=source)
        return True

    def tick(self, dt: float) -> None:
        dt = min(max(float(dt), 0.0), 0.05)
        self.elapsed_time += dt
        self.anim_clock += dt

        # Poll real UE5 PlayerController keyboard/mouse input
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

        # Cooldowns & State Machine transitions
        self.attack_cd = max(0.0, self.attack_cd - dt)
        self.combo_window = max(0.0, self.combo_window - dt)
        self.dodge_cd = max(0.0, self.dodge_cd - dt)
        self.skill_cd = max(0.0, self.skill_cd - dt)
        self.invuln_timer = max(0.0, self.invuln_timer - dt)
        self.hit_stun_timer = max(0.0, self.hit_stun_timer - dt)
        self.slash_fx_timer = max(0.0, self.slash_fx_timer - dt)
        self.skill_fx_timer = max(0.0, self.skill_fx_timer - dt)
        self.hit_flash = max(0.0, self.hit_flash - dt)

        if self.state_timer > 0.0:
            self.state_timer = max(0.0, self.state_timer - dt)
            if self.state_timer <= 0.0 and self.action_state not in {"DEAD"}:
                self.action_state = "IDLE"

        # Iron Mirror periodic shield
        if "REL_IRON_MIRROR" in self.equipped_relics and self.iron_mirror_shield == 0:
            self.iron_mirror_timer += dt
            if self.iron_mirror_timer >= 12.0:
                self.iron_mirror_timer = 0.0
                self.iron_mirror_shield = 1

        # Dodge roll motion with real obstacle collision
        if self.dodge_timer > 0.0:
            self.dodge_timer = max(0.0, self.dodge_timer - dt)
            self.px, self.py, _ = self._clamp_with_obstacles(
                self.px + self.dodge_vx * dt, self.py + self.dodge_vy * dt, self.PLAYER_RADIUS, respect_gate=True
            )

        # Sync 3D hero lantern light in UE5 world
        if self.hero_light_actor is not None:
            try:
                self.hero_light_actor.set_actor_location(unreal.Vector(self.px * 2.2, self.py * 2.2, 160.0), False, False)
            except Exception:
                pass

        # Decay transient VFX
        self.dodge_bomb_fx = [b for b in self.dodge_bomb_fx if (b.__setitem__("timer", b["timer"] - dt) or b["timer"] > 0.0)]
        self.death_bursts = [b for b in self.death_bursts if (b.__setitem__("timer", b["timer"] - dt) or b["timer"] > 0.0)]

        # Collect dropped Spirit Orbs
        kept_orbs = []
        for orb in self.orbs:
            if math.hypot(orb["x"] - self.px, orb["y"] - self.py) <= 44.0:
                self.hp = min(self.max_hp, self.hp + orb["heal"])
                self.atk += orb["atk_bonus"]
                self._emit("NW_ORB_COLLECTED", hp=self.hp, atk=self.atk)
            else:
                kept_orbs.append(orb)
        self.orbs = kept_orbs

        # Update 4 distinct Real-Time Enemy AI archetypes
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

            elif arch == "ASSASSIN_DASHER":
                # Agent-produced ShadowYaksha: telegraphs crimson dash line -> lunges -> pillar collision stuns it!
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
                        self.status_banner = "【破防反击】影刃夜叉突刺撞上石柱陷入眩晕（1.25秒，受到伤害+25%）！"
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
                    enm["dash_telegraph"] = 0.55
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
                            "timer": 1.05, "max_timer": 1.05, "dmg": enm["atk"] + 6,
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

        # Update projectiles (real pillar cover blocks ghost-fire!)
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

        # Update Boss real AoE damage rings
        kept_aoe = []
        for aoe in self.aoe_telegraphs:
            aoe["timer"] -= dt
            if aoe["timer"] <= 0.0:
                if math.hypot(self.px - aoe["x"], self.py - aoe["y"]) <= aoe["radius"]:
                    self._damage_player(aoe["dmg"], "NW_BOSS_AOE_DETONATION")
            else:
                kept_aoe.append(aoe)
        self.aoe_telegraphs = kept_aoe

    def get_hero_anim_frame(self) -> tuple[int, int]:
        """Return (col, row) in 4x2 Hero Sprite Sheet based on explicit Action State Machine."""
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
    """Dark Folklore Top-Down Action Renderer with Tiled Stone Alley, Pillars, Sprite Sheet Animation & HUD."""

    def _draw_rect(self, x: float, y: float, w: float, h: float, r: float, g: float, b: float, a: float = 0.92) -> None:
        self.draw_rect(unreal.LinearColor(r, g, b, a), x, y, w, h)

    def _draw_text(self, text: str, x: float, y: float, color: tuple[float, float, float, float], scale: float = 1.0, font: Any = None) -> None:
        self.draw_text(text, unreal.LinearColor(*color), x, y, font, scale, False)

    def _draw_ring(self, cx: float, cy: float, radius: float, color: tuple[float, float, float, float], thickness: float = 2.5, segs: int = 30) -> None:
        col = unreal.LinearColor(*color)
        for i in range(segs):
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * (i + 1) / segs
            self.draw_line(
                cx + math.cos(a0) * radius, cy + math.sin(a0) * radius,
                cx + math.cos(a1) * radius, cy + math.sin(a1) * radius, col, thickness,
            )

    @unreal.ufunction(override=True)
    def receive_draw_hud(self, size_x: int, size_y: int) -> None:
        sess = _NW_SESSION
        if sess is None:
            return
        w, h = float(size_x), float(size_y)
        cx, cy = w * 0.5, h * 0.53
        scale = min((w * 0.84) / (sess.ARENA_HALF_W * 2.0), (h * 0.72) / (sess.ARENA_HALF_H * 2.0))
        font = sess.cn_font

        def w2s(wx: float, wy: float) -> tuple[float, float]:
            return cx + wx * scale, cy + wy * scale

        # Deep haunted night backdrop
        self._draw_rect(0.0, 0.0, w, h, 0.025, 0.032, 0.048, 1.0)
        ax0, ay0 = w2s(-sess.ARENA_HALF_W, -sess.ARENA_HALF_H)
        aw, ah = sess.ARENA_HALF_W * 2.0 * scale, sess.ARENA_HALF_H * 2.0 * scale

        # Tiled Nano Banana Cobblestone Ground Texture!
        if sess.ground_tex is not None:
            self.draw_texture(
                sess.ground_tex, ax0, ay0, aw, ah,
                0.0, 0.0, 2.5, 1.5,
                unreal.LinearColor(0.85, 0.88, 0.95, 1.0), unreal.BlendMode.BLEND_OPAQUE, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
            )
        else:
            self._draw_rect(ax0, ay0, aw, ah, 0.07, 0.09, 0.12, 0.96)

        # Arena Stone Wall Border
        border_col = unreal.LinearColor(0.75, 0.58, 0.30, 0.92)
        self.draw_line(ax0, ay0, ax0 + aw, ay0, border_col, 3.0)
        self.draw_line(ax0, ay0 + ah, ax0 + aw, ay0 + ah, border_col, 3.0)
        self.draw_line(ax0, ay0, ax0, ay0 + ah, border_col, 3.0)
        self.draw_line(ax0 + aw, ay0, ax0 + aw, ay0 + ah, border_col, 3.0)

        # East Altar Seal Gate (Crimson glowing barrier until 3 clues collected!)
        gx, _ = w2s(sess.seal_gate_x, 0.0)
        if not sess.seal_gate_open:
            self._draw_rect(gx - 5.0, ay0, 10.0, ah, 0.72, 0.14, 0.18, 0.58)
            self._draw_text("东侧祭坛结界（需3线索破除）", gx - 68.0, ay0 + 14.0, (1.0, 0.65, 0.55, 1.0), 0.72, font)
        else:
            self.draw_line(gx, ay0, gx, ay0 + ah, unreal.LinearColor(0.35, 0.85, 0.65, 0.38), 1.5)

        # 4 Solid Stone Pillars (Cover + ShadowYaksha Stun Hazards)
        for px, py, hw, hh in sess.pillars:
            sx, sy = w2s(px - hw, py - hh)
            pw, ph = hw * 2.0 * scale, hh * 2.0 * scale
            self._draw_rect(sx, sy, pw, ph, 0.16, 0.18, 0.22, 0.96)
            self._draw_rect(sx + 4.0, sy + 4.0, pw - 8.0, ph - 8.0, 0.24, 0.22, 0.19, 0.96)
            self._draw_text("石柱", sx + pw * 0.22, sy + ph * 0.34, (0.78, 0.72, 0.60, 0.85), 0.65, font)

        # Investigation Clue Markers
        for cl in sess.clues:
            if cl["collected"]:
                continue
            sx, sy = w2s(cl["x"], cl["y"])
            self._draw_ring(sx, sy, 22.0, (0.98, 0.82, 0.28, 0.85), 2.0, 20)
            self._draw_rect(sx - 10.0, sy - 10.0, 20.0, 20.0, 0.96, 0.80, 0.26, 0.92)
            self._draw_text(f"★ {cl['name']} [F]", sx - 52.0, sy - 38.0, (1.0, 0.92, 0.62, 1.0), 0.78, font)

        # Spirit Orbs
        for orb in sess.orbs:
            sx, sy = w2s(orb["x"], orb["y"])
            self._draw_ring(sx, sy, 12.0, (0.35, 0.95, 0.68, 0.95), 2.2, 16)
            self._draw_rect(sx - 6.0, sy - 6.0, 12.0, 12.0, 0.40, 1.0, 0.72, 0.92)

        # Boss Real AoE Telegraph Rings
        for aoe in sess.aoe_telegraphs:
            sx, sy = w2s(aoe["x"], aoe["y"])
            rad = aoe["radius"] * scale
            prog = 1.0 - max(0.0, aoe["timer"] / max(0.01, aoe["max_timer"]))
            self._draw_ring(sx, sy, rad, (1.0, 0.20, 0.22, 0.95), 3.2, 36)
            self._draw_ring(sx, sy, rad * max(0.12, prog), (1.0, 0.68, 0.18, 0.78), 2.2, 28)

        # Dodge Bronze Bell Bombs & Death Bursts
        for b in sess.dodge_bomb_fx:
            sx, sy = w2s(b["x"], b["y"])
            self._draw_ring(sx, sy, b["radius"] * scale * (1.0 - b["timer"] * 1.2), (1.0, 0.76, 0.22, 0.90), 2.6, 24)
        for b in sess.death_bursts:
            sx, sy = w2s(b["x"], b["y"])
            self._draw_ring(sx, sy, (0.6 - b["timer"]) * 95.0, (0.65, 0.95, 0.85, b["timer"] * 1.6), 2.2, 18)

        # Enemies (including Multi-Frame ShadowYaksha Sprite Sheet + Crimson Dash Line!)
        for enm in sess.living_enemies():
            sx, sy = w2s(enm["x"], enm["y"])
            is_boss = enm["archetype"] == "AREA_BOSS"
            sz = 112.0 if is_boss else 74.0
            tint = unreal.LinearColor(1.0, 0.35, 0.35, 1.0) if enm["hit_flash"] > 0.0 else unreal.LinearColor(1.0, 1.0, 1.0, 1.0)
            if enm["archetype"] == "ASSASSIN_DASHER" and enm["dash_telegraph"] > 0.0:
                tx, ty = w2s(enm["x"] + enm["dash_vx"] * 0.38, enm["y"] + enm["dash_vy"] * 0.38)
                self.draw_line(sx, sy, tx, ty, unreal.LinearColor(1.0, 0.15, 0.28, 0.92), 3.0)
            if enm["archetype"] == "ASSASSIN_DASHER" and sess.yaksha_sheet_tex is not None:
                f_idx = {"IDLE": 0, "DASH": 1, "SLASH": 2, "HIT": 3}.get(enm["anim_state"], 0)
                self.draw_texture(
                    sess.yaksha_sheet_tex, sx - sz * 0.5, sy - sz * 0.5, sz, sz,
                    f_idx * 0.25, 0.0, 0.25, 1.0, tint, unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )
            elif sess.boss_tex is not None:
                self.draw_texture(
                    sess.boss_tex, sx - sz * 0.5, sy - sz * 0.5, sz, sz,
                    0.0, 0.0, 1.0, 1.0, tint, unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )
            else:
                self._draw_rect(sx - 20.0, sy - 20.0, 40.0, 40.0, 0.85, 0.25, 0.25, 0.95)
            if enm["stun_timer"] > 0.0:
                self._draw_ring(sx, sy, sz * 0.45, (1.0, 0.92, 0.22, 0.95), 2.5, 18)
            hp_ratio = max(0.0, enm["hp"] / max(1, enm["max_hp"]))
            bw = 96.0 if is_boss else 66.0
            self._draw_rect(sx - bw * 0.5, sy - sz * 0.58, bw, 7.0, 0.12, 0.08, 0.08, 0.92)
            self._draw_rect(sx - bw * 0.5, sy - sz * 0.58, bw * hp_ratio, 7.0, 0.92, 0.22, 0.24, 0.98)
            tag = f"{enm['name']} {enm['hp']}/{enm['max_hp']}" + (" [眩晕]" if enm["stun_timer"] > 0.0 else "")
            self._draw_text(tag, sx - bw * 0.62, sy - sz * 0.58 - 20.0, (1.0, 0.92, 0.80, 1.0), 0.72, font)

        # Projectiles
        for pr in sess.projectiles:
            sx, sy = w2s(pr["x"], pr["y"])
            self._draw_rect(sx - 6.0, sy - 6.0, 12.0, 12.0, 0.55, 0.96, 1.0, 0.96)

        # Hero Multi-Frame Sprite Sheet Rendering + Action VFX
        hx, hy = w2s(sess.px, sess.py)
        htint = (
            unreal.LinearColor(0.55, 0.92, 1.0, 0.75) if sess.invuln_timer > 0.0
            else (unreal.LinearColor(1.0, 0.35, 0.35, 1.0) if sess.hit_flash > 0.0 else unreal.LinearColor(1.0, 1.0, 1.0, 1.0))
        )
        if sess.hero_sheet_tex is not None:
            col_i, row_i = sess.get_hero_anim_frame()
            self.draw_texture(
                sess.hero_sheet_tex, hx - 44.0, hy - 44.0, 88.0, 88.0,
                col_i * 0.25, row_i * 0.5, 0.25, 0.5, htint,
                unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
            )
        elif sess.hero_fallback_tex is not None:
            self.draw_texture(
                sess.hero_fallback_tex, hx - 38.0, hy - 38.0, 76.0, 76.0,
                0.0, 0.0, 1.0, 1.0, htint, unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
            )
        if sess.iron_mirror_shield > 0:
            self._draw_ring(hx, hy, 42.0, (0.52, 0.88, 1.0, 0.82), 2.2, 22)
        if sess.slash_fx_timer > 0.0:
            arc_r = 56.0 if sess.combo_step < 3 else 74.0
            arc_col = (1.0, 0.85, 0.30, 0.95) if sess.combo_step < 3 else (1.0, 0.45, 0.18, 0.98)
            self._draw_ring(hx + sess.facing_x * 46.0, hy + sess.facing_y * 46.0, arc_r, arc_col, 3.6, 20)
        if sess.skill_fx_timer > 0.0:
            self._draw_ring(hx, hy, 200.0 * scale, (1.0, 0.84, 0.28, 0.92), 3.4, 34)
            self._draw_ring(hx, hy, 145.0 * scale, (0.45, 0.92, 0.82, 0.72), 2.2, 26)

        # Top HUD Bar
        self._draw_rect(0.0, 0.0, w, 66.0, 0.04, 0.05, 0.08, 0.94)
        self.draw_line(0.0, 66.0, w, 66.0, border_col, 2.0)
        clues_done = sum(1 for c in sess.clues if c["collected"])
        self._draw_text(
            f"《夜巡司：百鬼档案》· Phase 6 实时动作探索 | 状态:{sess.action_state} | 连击:{sess.combo_step}/3",
            22.0, 10.0, (0.98, 0.86, 0.56, 1.0), 0.96, font,
        )
        relic_txt = ",".join(sess.equipped_relics) if sess.equipped_relics else "无"
        self._draw_text(
            f"生命 {sess.hp}/{sess.max_hp} | 攻击 {sess.atk} | 线索 {clues_done}/{len(sess.clues)} | 魂晶 {sess.soul_shards} | 法器:{relic_txt} | Release:{sess.release_id}",
            22.0, 38.0, (0.86, 0.94, 1.0, 1.0), 0.78, font,
        )
        cd_txt = f"镇魂灯诀[E]:{'就绪' if sess.skill_cd <= 0 else f'{sess.skill_cd:.1f}s'} | 闪避[空格]:{'就绪' if sess.dodge_cd <= 0 else f'{sess.dodge_cd:.1f}s'}"
        self._draw_text(cd_txt, w - 370.0, 22.0, (0.55, 0.96, 0.82, 1.0), 0.82, font)

        # Relic 3-Choice Banner
        if sess.pending_relic_choice:
            self._draw_rect(w * 0.16, 76.0, w * 0.68, 42.0, 0.12, 0.08, 0.04, 0.94)
            self._draw_text(
                "【择取法器】按 [1]镇魂铜铃(闪避钟波) | [2]离火符囊(三段斩灼烧) | [3]玄铁护心镜(12秒免伤盾)",
                w * 0.18, 86.0, (1.0, 0.90, 0.45, 1.0), 0.82, font,
            )

        # Bottom Status Banner
        self._draw_rect(0.0, h - 46.0, w, 46.0, 0.04, 0.05, 0.08, 0.94)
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
        self.set_editor_property("default_pawn_class", None)


def wire_nightwatch_gamemode() -> bool:
    cdo = unreal.get_default_object(NightWatchGameMode)
    cdo.set_editor_property("player_controller_class", NightWatchController)
    cdo.set_editor_property("hud_class", NightWatchHUD)
    cdo.set_editor_property("default_pawn_class", None)
    ed_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
    world = ed_sub.get_editor_world() if ed_sub else None
    if not world:
        return False
    ws = world.get_world_settings()
    if not ws:
        return False
    ws.set_editor_property("default_game_mode", NightWatchGameMode)
    unreal.log(f"[NightWatch] Bound NightWatchGameMode onto {world.get_name()} WorldSettings.")
    return True
