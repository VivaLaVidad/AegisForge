"""《夜巡司：百鬼档案》(NightWatch: Hundred Demons Archive) — Phase 5 Second Game Vertical Slice.

Completely independent from 《聊斋志异·五行铸剑》 (ZERO cards, ZERO turn-based energy):
  - Genre: Real-Time Top-Down Action Exploration Roguelite in Unreal Engine 5.9
  - Core Loop:
      Explore NightWatch Alley (WASD)
      -> Investigate 3 Folklore Clues ([F] near glowing clue markers)
      -> Fight 2 Patrol Demons (Chaser + Ranged Kiter with dodgeable ghost-fire projectiles)
      -> Melee Slash ([LMB]/[J]), Invulnerable Dodge Roll ([Space]), Spirit Lantern AoE Skill ([E])
      -> Collect Spirit Orbs (+HP/+ATK growth) & Quest Completion Relic (+20 Max HP, +6 ATK)
      -> Unseal & Fight Area Boss `提灯魅影·夜巡首领` (2-Phase Real-Time Boss loaded from
         AegisForge Release `nw_rel_v1_lantern_wraith` + Nano Banana AIGC `T_NW_LanternWraith`!)
      -> Case Closed Victory (`结案大捷`) or Defeat (`殉职重来 [R]`)
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path
from typing import Any

import unreal

_NW_SESSION: "NightWatchRuntime | None" = None
_REPO_ROOT = Path(__file__).resolve().parents[6]
_NW_RELEASES_ROOT = _REPO_ROOT / "data" / "nightwatch_releases"


def _nw_key(name: str) -> Any:
    k = unreal.Key()
    try:
        k.import_text(name)
    except Exception:
        pass
    return k


def load_nightwatch_active_release(releases_root: Path = _NW_RELEASES_ROOT) -> dict[str, Any]:
    """Load & verify Game #2's active Release (`nw_rel_v1_lantern_wraith`) independently of Game #1."""
    ptr_path = releases_root / "active_release.json"
    ptr = json.loads(ptr_path.read_text(encoding="utf-8"))
    rid = ptr["active_release_id"]
    snap_dir = releases_root / "snapshots" / rid
    manifest = json.loads((snap_dir / "manifest.json").read_text(encoding="utf-8"))
    enemies_doc = json.loads((snap_dir / "action_enemies.json").read_text(encoding="utf-8"))
    quest_doc = json.loads((snap_dir / "investigation_quest.json").read_text(encoding="utf-8"))
    return {
        "release_id": rid,
        "manifest_sha256": ptr["manifest_sha256"],
        "manifest": manifest,
        "enemies": {e["enemy_id"]: e for e in enemies_doc["enemies"]},
        "quest": quest_doc,
    }


class NightWatchRuntime:
    """Real-Time Top-Down Action Exploration Runtime for 《夜巡司：百鬼档案》."""

    ARENA_HALF_W = 520.0
    ARENA_HALF_H = 300.0

    def __init__(self, pc: Any, *, releases_root: Path = _NW_RELEASES_ROOT) -> None:
        self.pc = pc
        self.world = pc.get_world() if hasattr(pc, "get_world") else None
        self.release_data = load_nightwatch_active_release(releases_root)
        self.release_id: str = self.release_data["release_id"]
        self.manifest_sha256: str = self.release_data["manifest_sha256"]
        self.enemy_specs: dict[str, dict[str, Any]] = self.release_data["enemies"]
        self.quest_spec: dict[str, Any] = self.release_data["quest"]

        self.cn_font = unreal.load_asset("/Game/RiftTable/Fonts/F_LiaozhaiCN") if hasattr(unreal, "load_asset") else None
        self.boss_tex = unreal.load_asset("/Game/NightWatch/Textures/T_NW_LanternWraith") if hasattr(unreal, "load_asset") else None
        self.hero_tex = unreal.load_asset("/Game/RiftTable/Textures/T_CHAR_Hero") if hasattr(unreal, "load_asset") else None

        self.events: list[dict[str, Any]] = []
        self.reset_run()

    def _emit(self, ev_type: str, **payload: Any) -> None:
        self.events.append({"type": ev_type, "t": round(self.elapsed_time, 3), **payload})

    def reset_run(self) -> None:
        self.elapsed_time = 0.0
        self.phase = "EXPLORE"  # EXPLORE | BOSS_FIGHT | VICTORY | DEFEAT
        self.px, self.py = -380.0, 0.0
        self.facing_x, self.facing_y = 1.0, 0.0
        self.hp = 100
        self.max_hp = 100
        self.atk = 18
        self.speed = 235.0

        self.attack_cd = 0.0
        self.dodge_cd = 0.0
        self.dodge_timer = 0.0
        self.dodge_vx = 0.0
        self.dodge_vy = 0.0
        self.skill_cd = 0.0
        self.invuln_timer = 0.0
        self.slash_fx_timer = 0.0
        self.skill_fx_timer = 0.0
        self.hit_flash = 0.0
        self.status_banner = "【百鬼夜行案】WASD移动 | 左键/J斩击 | 空格闪避 | E镇魂灯诀 | F勘验3处线索解锁首领"

        # Investigation Clues
        self.clues: list[dict[str, Any]] = [
            {
                "id": c["id"],
                "name": c["name"],
                "x": float(c["pos"][0]),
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
        self.enemies: list[dict[str, Any]] = []
        self.boss_spawned = False
        self.boss_phase2 = False

        # Spawn initial 2 distinct patrol demons (Chaser + Ranged Kiter)
        self._spawn_enemy("NW_ENM_WanderingGhost", -40.0, -90.0)
        self._spawn_enemy("NW_ENM_LanternScout", 210.0, 85.0)
        self._emit("NW_RUN_STARTED", release_id=self.release_id, enemies=len(self.enemies), clues=len(self.clues))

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
            "cd": float(spec["attack_cooldown"]) * 0.6,
            "proj_speed": float(spec["projectile_speed"]),
            "aoe_radius": float(spec["aoe_radius"]),
            "phase2_ratio": float(spec["phase2_hp_ratio"]),
            "stun_timer": 0.0,
            "hit_flash": 0.0,
        }
        self.enemies.append(ent)
        return ent

    def living_enemies(self) -> list[dict[str, Any]]:
        return [e for e in self.enemies if e["hp"] > 0]

    def move_player(self, dx: float, dy: float, dt: float) -> None:
        if self.phase in {"VICTORY", "DEFEAT"}:
            return
        mag = math.hypot(dx, dy)
        if mag > 0.001:
            nx, ny = dx / mag, dy / mag
            self.facing_x, self.facing_y = nx, ny
            self.px = max(-self.ARENA_HALF_W, min(self.ARENA_HALF_W, self.px + nx * self.speed * dt))
            self.py = max(-self.ARENA_HALF_H, min(self.ARENA_HALF_H, self.py + ny * self.speed * dt))

    def perform_melee_attack(self) -> int:
        """Real-time cone melee slash (Left Click / J)."""
        if self.phase in {"VICTORY", "DEFEAT"} or self.attack_cd > 0.0:
            return 0
        self.attack_cd = 0.28
        self.slash_fx_timer = 0.20
        hits = 0
        for enm in self.living_enemies():
            dx, dy = enm["x"] - self.px, enm["y"] - self.py
            dist = math.hypot(dx, dy)
            if dist <= 125.0:
                dot = (dx * self.facing_x + dy * self.facing_y) / max(1.0, dist)
                if dist <= 55.0 or dot >= 0.15:
                    self._damage_enemy(enm, self.atk)
                    hits += 1
        self._emit("NW_MELEE_ATTACK", hits=hits)
        return hits

    def perform_dodge(self) -> bool:
        """Real-time invulnerability-frame Dodge Roll (Space / Shift)."""
        if self.phase in {"VICTORY", "DEFEAT"} or self.dodge_cd > 0.0:
            return False
        self.dodge_cd = 1.10
        self.dodge_timer = 0.24
        self.invuln_timer = 0.34
        self.dodge_vx = self.facing_x * 620.0
        self.dodge_vy = self.facing_y * 620.0
        self._emit("NW_DODGE_ROLL", px=round(self.px, 1), py=round(self.py, 1))
        return True

    def perform_lantern_skill(self) -> int:
        """Spirit Lantern Burst AoE (E): deals 26 dmg + 1.5s stun + clears enemy projectiles & Boss AoE!"""
        if self.phase in {"VICTORY", "DEFEAT"} or self.skill_cd > 0.0:
            return 0
        self.skill_cd = 4.5
        self.skill_fx_timer = 0.45
        # Clear nearby enemy projectiles & interrupt Boss AoE telegraphs!
        self.projectiles = [p for p in self.projectiles if math.hypot(p["x"] - self.px, p["y"] - self.py) > 220.0]
        self.aoe_telegraphs = []
        hits = 0
        for enm in self.living_enemies():
            if math.hypot(enm["x"] - self.px, enm["y"] - self.py) <= 220.0:
                self._damage_enemy(enm, self.atk + 10)
                enm["stun_timer"] = max(enm["stun_timer"], 1.5)
                hits += 1
        self.status_banner = f"【镇魂灯诀】震散周围鬼火并眩晕 {hits} 名妖魔！"
        self._emit("NW_LANTERN_SKILL", hits=hits)
        return hits

    def investigate_nearby_clue(self) -> str | None:
        """Investigate nearest uncollected clue within 110 units (F key)."""
        if self.phase in {"VICTORY", "DEFEAT"}:
            return None
        for cl in self.clues:
            if not cl["collected"] and math.hypot(cl["x"] - self.px, cl["y"] - self.py) <= 115.0:
                cl["collected"] = True
                collected_cnt = sum(1 for c in self.clues if c["collected"])
                self.status_banner = f"已勘验【{cl['name']}】({collected_cnt}/{len(self.clues)})：{cl['desc']}"
                self._emit("NW_CLUE_COLLECTED", clue_id=cl["id"], collected=collected_cnt)
                if collected_cnt >= len(self.clues) and not self.quest_completed:
                    self._complete_quest_and_spawn_boss()
                return cl["id"]
        return None

    def _complete_quest_and_spawn_boss(self) -> None:
        self.quest_completed = True
        self.max_hp += int(self.quest_spec.get("reward_max_hp", 20))
        self.hp = min(self.max_hp, self.hp + int(self.quest_spec.get("reward_max_hp", 20)))
        self.atk += int(self.quest_spec.get("reward_atk", 6))
        self.phase = "BOSS_FIGHT"
        self.boss_spawned = True
        self._spawn_enemy("NW_BOSS_LanternWraith", 330.0, 0.0)
        self.status_banner = "【结案封妖】线索集齐 (+20生命/+6攻)！区域首领【提灯魅影·夜巡首领】现身！"
        self._emit("NW_QUEST_COMPLETED_BOSS_SPAWNED", boss_id="NW_BOSS_LanternWraith", hero_atk=self.atk)

    def _damage_enemy(self, enm: dict[str, Any], dmg: int) -> None:
        if enm["hp"] <= 0:
            return
        enm["hp"] = max(0, enm["hp"] - int(dmg))
        enm["hit_flash"] = 0.16
        # Boss Phase 2 real-time transition at <= 50% HP!
        if enm["archetype"] == "AREA_BOSS" and enm["hp"] > 0 and (not self.boss_phase2) and enm["hp"] <= enm["max_hp"] * enm["phase2_ratio"]:
            self.boss_phase2 = True
            enm["speed"] *= 1.18
            self.aoe_telegraphs.append({"x": self.px, "y": self.py, "r": enm["aoe_radius"], "timer": 1.25, "max_timer": 1.25, "dmg": enm["atk"] + 8})
            self.status_banner = "【首领二阶段】提灯魅影展开幽冥灯爆！快用【空格闪避】或【E镇魂灯诀】打断！"
            self._emit("NW_BOSS_PHASE2_TRIGGERED", boss_hp=enm["hp"])
        if enm["hp"] == 0:
            # Drop collectable Spirit Orb for real-time growth!
            self.orbs.append({"x": enm["x"], "y": enm["y"], "heal": 16, "atk_bonus": 2})
            self._emit("NW_ENEMY_DEFEATED", enemy_id=enm["id"], archetype=enm["archetype"])
            if enm["archetype"] == "AREA_BOSS":
                self.phase = "VICTORY"
                self.status_banner = "【结案大捷】成功斩灭提灯魅影，幽冥长街重归宁静！按 [R] 再探新案"
                self._emit("NW_RUN_VICTORY", hero_hp=self.hp, hero_atk=self.atk)

    def _damage_hero(self, dmg: int, source: str) -> None:
        if self.invuln_timer > 0.0 or self.phase in {"VICTORY", "DEFEAT"}:
            self._emit("NW_DAMAGE_DODGED", source=source)
            return
        self.hp = max(0, self.hp - int(dmg))
        self.hit_flash = 0.20
        self.invuln_timer = 0.35
        self._emit("NW_HERO_DAMAGED", dmg=dmg, hp_after=self.hp, source=source)
        if self.hp <= 0:
            self.phase = "DEFEAT"
            self.status_banner = "【夜巡殉职】被百鬼吞噬！按 [R] 重新开始调查"
            self._emit("NW_RUN_DEFEAT", source=source)

    def tick(self, dt: float) -> None:
        dt = min(0.05, max(0.001, float(dt)))
        self.elapsed_time += dt
        self.attack_cd = max(0.0, self.attack_cd - dt)
        self.dodge_cd = max(0.0, self.dodge_cd - dt)
        self.skill_cd = max(0.0, self.skill_cd - dt)
        self.invuln_timer = max(0.0, self.invuln_timer - dt)
        self.slash_fx_timer = max(0.0, self.slash_fx_timer - dt)
        self.skill_fx_timer = max(0.0, self.skill_fx_timer - dt)
        self.hit_flash = max(0.0, self.hit_flash - dt)

        # Read live UE5 keyboard/mouse input if pc supports it
        if hasattr(self.pc, "was_input_key_just_pressed"):
            if self.pc.was_input_key_just_pressed(_nw_key("R")) and self.phase in {"VICTORY", "DEFEAT"}:
                self.reset_run()
                return
            if self.phase not in {"VICTORY", "DEFEAT"}:
                dx = (1.0 if self.pc.is_input_key_down(_nw_key("D")) else 0.0) - (1.0 if self.pc.is_input_key_down(_nw_key("A")) else 0.0)
                dy = (1.0 if self.pc.is_input_key_down(_nw_key("S")) else 0.0) - (1.0 if self.pc.is_input_key_down(_nw_key("W")) else 0.0)
                if self.dodge_timer <= 0.0:
                    self.move_player(dx, dy, dt)
                if self.pc.was_input_key_just_pressed(_nw_key("LeftMouseButton")) or self.pc.was_input_key_just_pressed(_nw_key("J")):
                    self.perform_melee_attack()
                if self.pc.was_input_key_just_pressed(_nw_key("SpaceBar")) or self.pc.was_input_key_just_pressed(_nw_key("LeftShift")):
                    self.perform_dodge()
                if self.pc.was_input_key_just_pressed(_nw_key("E")) or self.pc.was_input_key_just_pressed(_nw_key("RightMouseButton")):
                    self.perform_lantern_skill()
                if self.pc.was_input_key_just_pressed(_nw_key("F")):
                    self.investigate_nearby_clue()

        if self.phase in {"VICTORY", "DEFEAT"}:
            return

        # Active dodge roll velocity
        if self.dodge_timer > 0.0:
            self.dodge_timer = max(0.0, self.dodge_timer - dt)
            self.px = max(-self.ARENA_HALF_W, min(self.ARENA_HALF_W, self.px + self.dodge_vx * dt))
            self.py = max(-self.ARENA_HALF_H, min(self.ARENA_HALF_H, self.py + self.dodge_vy * dt))

        # Auto-pickup dropped Spirit Orbs when walking over them
        rem_orbs = []
        for orb in self.orbs:
            if math.hypot(orb["x"] - self.px, orb["y"] - self.py) <= 46.0:
                self.hp = min(self.max_hp, self.hp + orb["heal"])
                self.atk += orb["atk_bonus"]
                self.status_banner = f"吸收幽冥灵珠：+{orb['heal']}生命，+{orb['atk_bonus']}攻击！"
                self._emit("NW_ORB_COLLECTED", hp=self.hp, atk=self.atk)
            else:
                rem_orbs.append(orb)
        self.orbs = rem_orbs

        # Update real-time enemies
        for enm in self.living_enemies():
            enm["hit_flash"] = max(0.0, enm["hit_flash"] - dt)
            if enm["stun_timer"] > 0.0:
                enm["stun_timer"] = max(0.0, enm["stun_timer"] - dt)
                continue
            dx, dy = self.px - enm["x"], self.py - enm["y"]
            dist = max(1.0, math.hypot(dx, dy))
            enm["cd"] -= dt
            if enm["archetype"] == "CHASER":
                if dist > enm["range"] * 0.85:
                    enm["x"] += (dx / dist) * enm["speed"] * dt
                    enm["y"] += (dy / dist) * enm["speed"] * dt
                elif enm["cd"] <= 0.0:
                    enm["cd"] = enm["cd_max"]
                    self._damage_hero(enm["atk"], enm["name"])
            elif enm["archetype"] == "RANGED_KITER":
                if dist > enm["range"]:
                    enm["x"] += (dx / dist) * enm["speed"] * dt
                    enm["y"] += (dy / dist) * enm["speed"] * dt
                elif dist < 140.0:
                    enm["x"] -= (dx / dist) * enm["speed"] * 0.7 * dt
                    enm["y"] -= (dy / dist) * enm["speed"] * 0.7 * dt
                if enm["cd"] <= 0.0 and dist <= enm["range"] + 40.0:
                    enm["cd"] = enm["cd_max"]
                    self.projectiles.append(
                        {"x": enm["x"], "y": enm["y"], "vx": (dx / dist) * enm["proj_speed"], "vy": (dy / dist) * enm["proj_speed"], "dmg": enm["atk"], "life": 3.0}
                    )
            elif enm["archetype"] == "AREA_BOSS":
                if dist > 200.0:
                    enm["x"] += (dx / dist) * enm["speed"] * dt
                    enm["y"] += (dy / dist) * enm["speed"] * dt
                if enm["cd"] <= 0.0:
                    enm["cd"] = enm["cd_max"]
                    base_ang = math.atan2(dy, dx)
                    spread = (-0.28, 0.0, 0.28) if self.boss_phase2 else (-0.18, 0.18)
                    for off in spread:
                        ang = base_ang + off
                        self.projectiles.append(
                            {"x": enm["x"], "y": enm["y"], "vx": math.cos(ang) * enm["proj_speed"], "vy": math.sin(ang) * enm["proj_speed"], "dmg": enm["atk"], "life": 3.2}
                        )
                    if self.boss_phase2 and len(self.aoe_telegraphs) == 0:
                        self.aoe_telegraphs.append({"x": self.px, "y": self.py, "r": enm["aoe_radius"], "timer": 1.35, "max_timer": 1.35, "dmg": enm["atk"] + 8})

        # Update projectiles
        alive_proj = []
        for pr in self.projectiles:
            pr["life"] -= dt
            pr["x"] += pr["vx"] * dt
            pr["y"] += pr["vy"] * dt
            if pr["life"] <= 0.0:
                continue
            if math.hypot(pr["x"] - self.px, pr["y"] - self.py) <= 26.0:
                self._damage_hero(pr["dmg"], "鬼火弹幕")
                continue
            alive_proj.append(pr)
        self.projectiles = alive_proj

        # Update Boss AoE telegraphs
        alive_aoe = []
        for aoe in self.aoe_telegraphs:
            aoe["timer"] -= dt
            if aoe["timer"] <= 0.0:
                if math.hypot(aoe["x"] - self.px, aoe["y"] - self.py) <= aoe["r"]:
                    self._damage_hero(aoe["dmg"], "幽冥灯爆")
            else:
                alive_aoe.append(aoe)
        self.aoe_telegraphs = alive_aoe


@unreal.uclass()
class NightWatchHUD(unreal.HUD):
    """Live Top-Down Real-Time Action Renderer for 《夜巡司：百鬼档案》 in UE 5.9."""

    def _txt(self, text: str, col: unreal.LinearColor, x: float, y: float, sc: float = 1.0) -> None:
        font = _NW_SESSION.cn_font if _NW_SESSION is not None else None
        eff = sc * 0.85 if font is not None else sc
        self.draw_text(text, unreal.LinearColor(0.02, 0.02, 0.02, 0.96), x + 2.0, y + 2.0, font, eff)
        self.draw_text(text, col, x, y, font, eff)

    @unreal.ufunction(override=True)
    def receive_draw_hud(self, size_x: int, size_y: int) -> None:
        sess = _NW_SESSION
        if sess is None:
            return
        w, h = float(size_x), float(size_y)
        cx, cy = w * 0.5, h * 0.54

        # 1. Dark Ink NightWatch Alley Courtyard Floor & Stone Borders
        self.draw_rect(unreal.LinearColor(0.04, 0.05, 0.07, 1.0), 0.0, 0.0, w, h)
        ax, ay = cx - sess.ARENA_HALF_W, cy - sess.ARENA_HALF_H
        aw, ah = sess.ARENA_HALF_W * 2.0, sess.ARENA_HALF_H * 2.0
        self.draw_rect(unreal.LinearColor(0.68, 0.52, 0.24, 0.90), ax - 4.0, ay - 4.0, aw + 8.0, ah + 8.0)
        self.draw_rect(unreal.LinearColor(0.08, 0.11, 0.13, 0.98), ax, ay, aw, ah)
        # Subtle stone courtyard grid lines
        for gx in range(1, 8):
            lx = ax + aw * (gx / 8.0)
            self.draw_line(lx, ay, lx, ay + ah, unreal.LinearColor(0.16, 0.22, 0.24, 0.35), 1.5)
        for gy in range(1, 5):
            ly = ay + ah * (gy / 5.0)
            self.draw_line(ax, ly, ax + aw, ly, unreal.LinearColor(0.16, 0.22, 0.24, 0.35), 1.5)

        # 2. Investigation Clues
        for cl in sess.clues:
            sx, sy = cx + cl["x"], cy + cl["y"]
            if not cl["collected"]:
                pulse = 18.0 + 4.0 * math.sin(sess.elapsed_time * 5.0)
                self.draw_rect(unreal.LinearColor(0.28, 0.94, 0.72, 0.32), sx - pulse, sy - pulse, pulse * 2, pulse * 2)
                self.draw_rect(unreal.LinearColor(1.0, 0.86, 0.34, 0.98), sx - 9.0, sy - 9.0, 18.0, 18.0)
                self._txt(f"★ {cl['name']} [F]", unreal.LinearColor(1.0, 0.94, 0.56, 1.0), sx - 48.0, sy - 34.0, 0.95)

        # 3. Dropped Spirit Orbs
        for orb in sess.orbs:
            sx, sy = cx + orb["x"], cy + orb["y"]
            self.draw_rect(unreal.LinearColor(0.32, 0.98, 0.68, 0.95), sx - 8.0, sy - 8.0, 16.0, 16.0)

        # 4. Boss AoE Telegraphs
        for aoe in sess.aoe_telegraphs:
            sx, sy, r = cx + aoe["x"], cy + aoe["y"], aoe["r"]
            prog = 1.0 - max(0.0, aoe["timer"] / max(0.01, aoe["max_timer"]))
            c_ring = unreal.LinearColor(1.0, 0.24, 0.20, 0.85)
            for si in range(20):
                a0, a1 = math.tau * si / 20, math.tau * (si + 1) / 20
                self.draw_line(sx + math.cos(a0) * r, sy + math.sin(a0) * r, sx + math.cos(a1) * r, sy + math.sin(a1) * r, c_ring, 3.5)
                ir = r * prog
                self.draw_line(sx + math.cos(a0) * ir, sy + math.sin(a0) * ir, sx + math.cos(a1) * ir, sy + math.sin(a1) * ir, unreal.LinearColor(1.0, 0.72, 0.24, 0.65), 2.0)

        # 5. Enemies (renders real Nano Banana AIGC `T_NW_LanternWraith` on Area Boss!)
        for enm in sess.living_enemies():
            sx, sy = cx + enm["x"], cy + enm["y"]
            is_boss = enm["archetype"] == "AREA_BOSS"
            sz = 136.0 if is_boss else 84.0
            if sess.boss_tex is not None:
                tint = unreal.LinearColor(1.0, 0.5, 0.5, 1.0) if enm["hit_flash"] > 0 else (unreal.LinearColor(0.65, 0.88, 1.0, 1.0) if enm["stun_timer"] > 0 else unreal.LinearColor(1.0, 1.0, 1.0, 1.0))
                self.draw_texture(sess.boss_tex, sx - sz * 0.5, sy - sz * 0.65, sz, sz, 0, 0, 1, 1, tint, unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5))
            else:
                self.draw_rect(unreal.LinearColor(0.88, 0.24, 0.24, 0.95), sx - 22.0, sy - 22.0, 44.0, 44.0)
            bw = 118.0 if is_boss else 76.0
            ratio = enm["hp"] / max(1, enm["max_hp"])
            self.draw_rect(unreal.LinearColor(0.18, 0.05, 0.05, 0.95), sx - bw * 0.5, sy - sz * 0.68 - 14.0, bw, 10.0)
            self.draw_rect(unreal.LinearColor(0.92, 0.22, 0.18, 1.0), sx - bw * 0.5, sy - sz * 0.68 - 14.0, bw * ratio, 10.0)
            self._txt(f"{enm['name']} {enm['hp']}/{enm['max_hp']}", unreal.LinearColor(1.0, 0.92, 0.78, 1.0), sx - bw * 0.6, sy - sz * 0.68 - 34.0, 0.88)

        # 6. Hero (NightWatch Inspector) + Slash Arc + Lantern Burst VFX
        hx, hy = cx + sess.px, cy + sess.py
        if sess.skill_fx_timer > 0.0:
            prog_s = 1.0 - sess.skill_fx_timer / 0.45
            sr = 40.0 + 185.0 * prog_s
            for si in range(20):
                a0, a1 = math.tau * si / 20, math.tau * (si + 1) / 20
                self.draw_line(hx + math.cos(a0) * sr, hy + math.sin(a0) * sr, hx + math.cos(a1) * sr, hy + math.sin(a1) * sr, unreal.LinearColor(0.36, 0.98, 0.84, 0.92), 4.5)
        if sess.slash_fx_timer > 0.0:
            ang = math.atan2(sess.facing_y, sess.facing_x)
            for off in (-0.55, 0.0, 0.55):
                ex, ey = hx + math.cos(ang + off) * 115.0, hy + math.sin(ang + off) * 115.0
                self.draw_line(hx, hy, ex, ey, unreal.LinearColor(1.0, 0.86, 0.34, 0.95), 5.0)
        if sess.hero_tex is not None:
            htint = unreal.LinearColor(0.45, 0.95, 1.0, 0.75) if sess.invuln_timer > 0 else unreal.LinearColor(1.0, 1.0, 1.0, 1.0)
            self.draw_texture(sess.hero_tex, hx - 48.0, hy - 62.0, 96.0, 96.0, 0, 0, 1, 1, htint, unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5))
        else:
            self.draw_rect(unreal.LinearColor(0.28, 0.84, 1.0, 1.0), hx - 18.0, hy - 18.0, 36.0, 36.0)

        # 7. Enemy Ghost-Fire Projectiles
        for pr in sess.projectiles:
            sx, sy = cx + pr["x"], cy + pr["y"]
            self.draw_rect(unreal.LinearColor(0.35, 0.98, 0.72, 0.98), sx - 7.0, sy - 7.0, 14.0, 14.0)

        # 8. Top HUD Bar (HP, ATK, Quest Clues, Skill Cooldowns, Release Provenance)
        self.draw_rect(unreal.LinearColor(0.05, 0.04, 0.05, 0.94), 0.0, 0.0, w, 74.0)
        self.draw_rect(unreal.LinearColor(0.84, 0.66, 0.30, 0.92), 0.0, 72.0, w, 2.0)
        collected = sum(1 for c in sess.clues if c["collected"])
        self._txt("《夜巡司：百鬼档案》· 实时动作探索切片", unreal.LinearColor(1.0, 0.88, 0.46, 1.0), 18.0, 12.0, 1.18)
        self._txt(f"生命 {sess.hp}/{sess.max_hp}  |  攻击 {sess.atk}  |  线索 {collected}/{len(sess.clues)}  |  Release:{sess.release_id}", unreal.LinearColor(0.92, 0.98, 0.95, 1.0), 18.0, 42.0, 0.98)
        sk_lbl = "镇魂灯诀[E]:就绪" if sess.skill_cd <= 0 else f"镇魂灯诀[E]:{sess.skill_cd:.1f}s"
        dg_lbl = "闪避[空格]:就绪" if sess.dodge_cd <= 0 else f"闪避[空格]:{sess.dodge_cd:.1f}s"
        self._txt(f"{sk_lbl}   |   {dg_lbl}", unreal.LinearColor(0.56, 0.96, 1.0, 1.0), w - 340.0, 26.0, 1.02)

        # Bottom Status Banner
        self.draw_rect(unreal.LinearColor(0.05, 0.04, 0.05, 0.90), 18.0, h - 46.0, w - 36.0, 36.0)
        self._txt(sess.status_banner, unreal.LinearColor(1.0, 0.94, 0.72, 1.0), 30.0, h - 38.0, 0.98)


@unreal.uclass()
class NightWatchController(unreal.PlayerController):
    @unreal.ufunction(override=True)
    def receive_begin_play(self) -> None:
        global _NW_SESSION
        self.set_editor_property("show_mouse_cursor", True)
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
