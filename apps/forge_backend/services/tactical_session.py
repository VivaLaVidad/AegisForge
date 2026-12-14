"""AegisForge V3.0 Playable 5x7 Tactical Session Engine ('战 — 审 — 锻 — Boss实战').

Strictly grounded in Deep Research Reports #2 and #5:
- Genuine 5x7 turn-based miniature tactics with *Into the Breach* enemy intent telegraphing,
  directional knockback/pull, and 5 interactive terrain props (FirePit, ElectroPillar,
  FrostJar, SpikePlate, QuenchAnvil) with Quench-Melt & Superconduct elemental chains.
- Partner Stress/Trust state machine (Clockwork Shu & Greedy Raven) with Action-Grounded
  Speech (engine resolves actual movement/looting/rescue FIRST, then generates strictly
  fact-grounded dialogue).
- Dynamic Battle-Log -> TruthGraph Interrogation with Confidence-Gated Suspicion and
  OWASP ASI06 Memory Redaction against bracket jailbreaks.
- Live Forged DSL Relic execution inside Room 2 Boss combat (triggers actual compiled DSL
  effects + dark Pact Backlash every turn) scaled by Bounded AI Director [0.80, 1.25].
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from apps.forge_backend.agents.roguelike_director import RoguelikeAIDirector
from apps.forge_backend.agents.mystery_arena import CombatTruthGraphInterrogator
from apps.forge_backend.agents.pact_forge_dsl import PactForgeCompiler
from apps.forge_backend.schemas.datatables import DataTableBundle
from apps.forge_backend.services.chaos_fallback import CompanionTacticalDispatcher
from apps.forge_backend.voice_asr_vad.fast_interrupt import VoiceFastInterruptRouter

GRID_COLS = 7
GRID_ROWS = 5


@dataclass
class BoardProp:
    prop_id: str
    name_zh: str
    col: int
    row: int
    element: str  # FIRE / ELECTRO / FROST / PIERCE / ANVIL
    intact: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "prop_id": self.prop_id,
            "name_zh": self.name_zh,
            "col": self.col,
            "row": self.row,
            "element": self.element,
            "intact": self.intact,
        }


@dataclass
class TacticalUnit:
    unit_id: str
    name_zh: str
    team: str  # PLAYER / ENEMY
    kind: str  # HERO / COMPANION_SHU / COMPANION_RAVEN / ENEMY_CULTIST / ENEMY_HOUND / ENEMY_BOSS
    col: int
    row: int
    hp: int
    max_hp: int
    shield: int = 0
    ap: int = 2
    max_ap: int = 2
    move_range: int = 2
    stress: int = 15
    trust: int = 62
    statuses: list[str] = field(default_factory=list)
    yaw: float = 0.0
    skills: list[dict[str, Any]] = field(default_factory=list)

    @property
    def alive(self) -> bool:
        return self.hp > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "unit_id": self.unit_id,
            "label": self.unit_id,
            "name_zh": self.name_zh,
            "team": self.team,
            "kind": self.kind,
            "col": self.col,
            "row": self.row,
            "hp": self.hp,
            "max_hp": self.max_hp,
            "shield": self.shield,
            "ap": self.ap,
            "max_ap": self.max_ap,
            "move_range": self.move_range,
            "stress": self.stress,
            "trust": self.trust,
            "statuses": list(self.statuses),
            "alive": self.alive,
            "yaw": self.yaw,
            "skills": list(self.skills),
        }


def _manhattan(c1: int, r1: int, c2: int, r2: int) -> int:
    return abs(c1 - c2) + abs(r1 - r2)


def _chebyshev(c1: int, r1: int, c2: int, r2: int) -> int:
    return max(abs(c1 - c2), abs(r1 - r2))


def _sign(val: int) -> int:
    if val > 0:
        return 1
    if val < 0:
        return -1
    return 0


class TacticalRunSession:
    """Stateful 4-Act Roguelike Session driving both the 5x7 Web Board and Live UE 5.9 Viewport."""

    def __init__(
        self,
        *,
        pact_compiler: PactForgeCompiler,
        chaos_dispatcher: CompanionTacticalDispatcher,
    ) -> None:
        self._pact_compiler = pact_compiler
        self._chaos_dispatcher = chaos_dispatcher
        self.reset_run()

    def reset_run(self) -> dict[str, Any]:
        self.act: str = "BATTLE_1"  # BATTLE_1 -> INTERROGATE -> FORGE -> BATTLE_2_BOSS -> VICTORY
        self.floor: int = 1
        self.turn: int = 1
        self.gold: int = 45
        self.has_pact_embryo: bool = False
        self.equipped_relics: list[dict[str, Any]] = []
        self.relic_procs_this_turn: dict[str, int] = {}
        self.relic_total_procs: dict[str, int] = {}
        self.battle_events: list[dict[str, Any]] = []
        self.combat_log: list[dict[str, Any]] = []
        self.redaction_log: list[dict[str, Any]] = []
        self.fx_bursts: list[dict[str, Any]] = []
        self.director_summary: dict[str, Any] | None = None
        self.room1_damage_taken: int = 0
        self.room1_turns: int = 1
        self.last_dialogue: dict[str, str] = {
            "speaker": "贪财游侠 · 灰鸦",
            "badge": "60秒首局残局 · Action-Grounded",
            "text": "老大，邪教徒已经在 (3,3) 蓄力祭坛火爆！让我用「侧翼飞踢」把他踹进 (2,3) 火坑，或者让阿枢用「铁盾猛撞」往青铜引雷桩砸——对了，(4,4) 那袋亮闪闪的金币你可别怪我多看两眼！",
        }
        self._init_room_1()
        self.interrogator: CombatTruthGraphInterrogator | None = None
        self.interrogation_evidence: list[dict[str, Any]] = []
        return self.get_state()

    def _default_props(self) -> list[BoardProp]:
        return [
            BoardProp("PROP_ElectroPillar_NW", "青铜引雷桩", 1, 1, "ELECTRO"),
            BoardProp("PROP_FrostJar_NE", "霜火陶瓮", 5, 1, "FROST"),
            BoardProp("PROP_QuenchAnvil_Center", "淬火铁砧", 3, 2, "ANVIL"),
            BoardProp("PROP_SpikePlate_N", "九齿铁刺板", 3, 0, "PIERCE"),
            BoardProp("PROP_FirePit_SW", "西南熔岩火坑", 2, 3, "FIRE"),
        ]

    def _hero_team(self, preserve_stats: bool = False) -> list[TacticalUnit]:
        prev = {u.unit_id: u for u in getattr(self, "units", [])} if preserve_stats else {}

        def _carry(uid: str, max_hp: int, default_trust: int) -> tuple[int, int, int]:
            if uid in prev and prev[uid].alive:
                u = prev[uid]
                return min(max_hp, u.hp + 20), max(10, u.stress - 15), u.trust
            return max_hp, 15, default_trust

        h_hp, h_st, h_tr = _carry("UNIT_Commander_Player", 90, 100)
        s_hp, s_st, s_tr = _carry("NPC_Partner_ClockworkShu", 110, 72)
        r_hp, r_st, r_tr = _carry("NPC_Partner_GreedyRaven", 78, 52)

        return [
            TacticalUnit(
                unit_id="UNIT_Commander_Player",
                name_zh="指挥官",
                team="PLAYER",
                kind="HERO",
                col=1,
                row=3,
                hp=h_hp,
                max_hp=90,
                shield=10,
                ap=2,
                max_ap=2,
                move_range=2,
                stress=h_st,
                trust=h_tr,
                yaw=0.0,
                skills=[
                    {"id": "grapple_pull", "name": "锁链钩拉", "ap": 1, "range": 3, "desc": "拉近敌人2格(可拽入火坑/雷桩/铁刺)+16伤"},
                    {"id": "tactical_order", "name": "契约激励", "ap": 1, "range": 4, "desc": "令队友+1AP/+12护盾/-20压力/+10信任"},
                ],
            ),
            TacticalUnit(
                unit_id="NPC_Partner_ClockworkShu",
                name_zh="发条卫士·阿枢",
                team="PLAYER",
                kind="COMPANION_SHU",
                col=2,
                row=2,
                hp=s_hp,
                max_hp=110,
                shield=16,
                ap=2,
                max_ap=2,
                move_range=2,
                stress=s_st,
                trust=s_tr,
                yaw=0.0,
                skills=[
                    {"id": "shield_bash", "name": "铁盾猛撞", "ap": 1, "range": 2, "desc": "18伤并击退2格(撞墙+18伤/撞机关引爆)"},
                    {"id": "fortress_taunt", "name": "发条壁垒", "ap": 1, "range": 0, "desc": "自身+24护盾并嘲讽吸引敌方预告火力"},
                ],
            ),
            TacticalUnit(
                unit_id="NPC_Partner_GreedyRaven",
                name_zh="贪财游侠·灰鸦",
                team="PLAYER",
                kind="COMPANION_RAVEN",
                col=1,
                row=2,
                hp=r_hp,
                max_hp=78,
                shield=6,
                ap=2,
                max_ap=2,
                move_range=3,
                stress=r_st,
                trust=r_tr,
                yaw=0.0,
                skills=[
                    {"id": "flank_kick", "name": "侧翼飞踢", "ap": 1, "range": 2, "desc": "22伤并将敌人沿朝向踹飞1~2格(绝配火坑!)"},
                    {"id": "arc_dagger", "name": "黄铜飞刀", "ap": 1, "range": 3, "desc": "18远程伤，可直接引爆引雷桩或击碎霜火瓮"},
                ],
            ),
        ]

    def _init_room_1(self) -> None:
        self.props = self._default_props()
        self.gold_stash: dict[str, Any] = {"col": 4, "row": 4, "gold": 35, "active": True}
        self.units: list[TacticalUnit] = self._hero_team(preserve_stats=False) + [
            TacticalUnit(
                unit_id="ENM_Cultist_Caster_01",
                name_zh="裂隙邪教徒",
                team="ENEMY",
                kind="ENEMY_CULTIST",
                col=3,
                row=3,
                hp=54,
                max_hp=54,
                shield=0,
                ap=1,
                max_ap=1,
                move_range=1,
                yaw=180.0,
            ),
            TacticalUnit(
                unit_id="ENM_ClockworkHound_01",
                name_zh="发条猎犬·甲",
                team="ENEMY",
                kind="ENEMY_HOUND",
                col=5,
                row=2,
                hp=42,
                max_hp=42,
                shield=4,
                ap=1,
                max_ap=1,
                move_range=2,
                yaw=180.0,
            ),
            TacticalUnit(
                unit_id="ENM_ClockworkHound_02",
                name_zh="发条猎犬·乙",
                team="ENEMY",
                kind="ENEMY_HOUND",
                col=4,
                row=1,
                hp=42,
                max_hp=42,
                shield=4,
                ap=1,
                max_ap=1,
                move_range=2,
                yaw=180.0,
            ),
        ]
        self.telegraphs: list[dict[str, Any]] = []
        self._plan_enemy_telegraphs()

    def start_room_2_boss(self, bundle: DataTableBundle) -> dict[str, Any]:
        """Advance to Room 2 Boss encounter scaled by Bounded AI Director [0.80, 1.25], with forged relics LIVE!"""
        dmg_ratio = min(0.95, self.room1_damage_taken / 120.0)
        relic_excess = 0.25 if self.equipped_relics else 0.0
        director_plan = RoguelikeAIDirector.plan_next_floor(
            current_floor=1,
            damage_taken_ratio=dmg_ratio,
            actual_clear_sec=float(max(12, self.room1_turns * 14)),
            expected_clear_sec=45.0,
            relic_power_excess=relic_excess,
            dominant_build_tag="Electro" if self.equipped_relics else "Fire",
            bundle=bundle,
        )
        self.director_summary = director_plan.to_dict()
        scale = float(director_plan.director_scale)

        self.act = "BATTLE_2_BOSS"
        self.floor = 2
        self.turn = 1
        self.relic_procs_this_turn = {}
        self.props = self._default_props()
        self.gold_stash = {"col": 6, "row": 4, "gold": 60, "active": True}
        self.units = self._hero_team(preserve_stats=True) + [
            TacticalUnit(
                unit_id="ENM_Forge_Overseer_Boss",
                name_zh="铜炉锻魂教主 (Boss)",
                team="ENEMY",
                kind="ENEMY_BOSS",
                col=5,
                row=2,
                hp=int(round(118 * scale)),
                max_hp=int(round(118 * scale)),
                shield=16,
                ap=1,
                max_ap=1,
                move_range=1,
                yaw=180.0,
            ),
            TacticalUnit(
                unit_id="ENM_ClockworkHound_01",
                name_zh="熔炉卫犬·甲",
                team="ENEMY",
                kind="ENEMY_HOUND",
                col=4,
                row=1,
                hp=int(round(46 * scale)),
                max_hp=int(round(46 * scale)),
                shield=8,
                ap=1,
                max_ap=1,
                move_range=2,
                yaw=180.0,
            ),
            TacticalUnit(
                unit_id="ENM_ClockworkHound_02",
                name_zh="熔炉卫犬·乙",
                team="ENEMY",
                kind="ENEMY_HOUND",
                col=4,
                row=3,
                hp=int(round(46 * scale)),
                max_hp=int(round(46 * scale)),
                shield=8,
                ap=1,
                max_ap=1,
                move_range=2,
                yaw=180.0,
            ),
        ]
        self.fx_bursts = [{"col": 5, "row": 2, "element": "FIRE"}]
        self._plan_enemy_telegraphs()
        relic_note = (
            f"你的自锻遗物【{self.equipped_relics[-1]['relic_name']}】已接入实战触发器！"
            if self.equipped_relics
            else "提示：建议先在言灵锻炉锻造一件遗物再来迎战教主！"
        )
        self.last_dialogue = {
            "speaker": "发条卫士 · 阿枢",
            "badge": f"第2关 Boss · AI导演倍率 {scale:.2f}x",
            "text": f"警告：铜炉锻魂教主已就位！AI 导演根据上一关战损将敌方耐久调节至 {scale:.2f}x（严格封顶 [0.80, 1.25]）。{relic_note}",
        }
        self._log("SYSTEM", f"进入第2关「铸魂精英房」：AI导演强度倍率={scale:.2f}x，已装备自锻遗物={len(self.equipped_relics)}件")
        return self.get_state()

    def _find_unit(self, unit_id: str) -> TacticalUnit | None:
        return next((u for u in self.units if u.unit_id == unit_id), None)

    def _unit_at(self, col: int, row: int) -> TacticalUnit | None:
        return next((u for u in self.units if u.alive and u.col == col and u.row == row), None)

    def _prop_at(self, col: int, row: int) -> BoardProp | None:
        return next((p for p in self.props if p.intact and p.col == col and p.row == row), None)

    def _log(self, tag: str, message: str) -> None:
        self.combat_log.append({"turn": self.turn, "act": self.act, "tag": tag, "message": message})
        if len(self.combat_log) > 60:
            self.combat_log = self.combat_log[-60:]

    def _record_truth_event(self, event_type: str, **details: Any) -> None:
        self.battle_events.append({"turn": self.turn, "act": self.act, "type": event_type, **details})

    def _plan_enemy_telegraphs(self) -> None:
        """Compute Into-the-Breach style enemy danger telegraphs for the end of this turn."""
        self.telegraphs = []
        allies = [u for u in self.units if u.team == "PLAYER" and u.alive]
        if not allies:
            return
        taunting = next((u for u in allies if "TAUNT" in u.statuses), None)

        for enm in self.units:
            if enm.team != "ENEMY" or not enm.alive:
                continue
            target = taunting or min(allies, key=lambda a: _manhattan(enm.col, enm.row, a.col, a.row))
            if enm.kind == "ENEMY_CULTIST":
                # Telegraphs a fiery ritual blast on target's current tile + adjacent tile
                self.telegraphs.append(
                    {
                        "attacker_id": enm.unit_id,
                        "attacker_name": enm.name_zh,
                        "skill": "祭坛火爆 (蓄力)",
                        "col": target.col,
                        "row": target.row,
                        "dmg": 22,
                    }
                )
            elif enm.kind == "ENEMY_BOSS":
                # Boss telegraphs a devastating 2-tile molten hammer cleave!
                self.telegraphs.append(
                    {
                        "attacker_id": enm.unit_id,
                        "attacker_name": enm.name_zh,
                        "skill": "熔炉重锤 (必杀)",
                        "col": target.col,
                        "row": target.row,
                        "dmg": 28,
                    }
                )
                extra_col = max(0, target.col - 1)
                if extra_col != target.col:
                    self.telegraphs.append(
                        {
                            "attacker_id": enm.unit_id,
                            "attacker_name": enm.name_zh,
                            "skill": "余烬震荡",
                            "col": extra_col,
                            "row": target.row,
                            "dmg": 16,
                        }
                    )
            else:
                # Hound lunges toward nearest ally
                self.telegraphs.append(
                    {
                        "attacker_id": enm.unit_id,
                        "attacker_name": enm.name_zh,
                        "skill": "发条扑咬",
                        "col": target.col,
                        "row": target.row,
                        "dmg": 14,
                    }
                )

    def _apply_damage(
        self,
        target: TacticalUnit,
        amount: int,
        *,
        source_name: str,
        element: str = "PHYSICAL",
        cause_prop: str | None = None,
    ) -> dict[str, Any]:
        if not target.alive:
            return {"dmg_hp": 0, "killed": False}
        dmg = max(1, int(amount))
        # Elemental vulnerability bonuses
        if element == "FIRE" and "FROST" in target.statuses:
            dmg += 24
            target.statuses.remove("FROST")
            self._log("COMBO", f"❄️🔥【淬火融化】{target.name_zh} 触发冰火融化，额外承受 +24 伤害！")
            self.fx_bursts.append({"col": target.col, "row": target.row, "element": "FIRE"})
            self._record_truth_event("ELEMENT_COMBO", combo="QUENCH_MELT", target=target.name_zh)
            self._trigger_equipped_relics("ON_ELEMENT_CHAIN", actor=None, target=target)
        elif element == "ELECTRO" and "FROST" in target.statuses:
            dmg += 20
            target.shield = 0
            target.statuses.remove("FROST")
            self._log("COMBO", f"❄️⚡【超导破甲】{target.name_zh} 护盾碎裂，额外承受 +20 伤害！")
            self.fx_bursts.append({"col": target.col, "row": target.row, "element": "ELECTRO"})
            self._record_truth_event("ELEMENT_COMBO", combo="SUPERCONDUCT", target=target.name_zh)
            self._trigger_equipped_relics("ON_ELEMENT_CHAIN", actor=None, target=target)

        absorbed = min(target.shield, dmg)
        target.shield -= absorbed
        hp_loss = dmg - absorbed
        target.hp = max(0, target.hp - hp_loss)
        if target.team == "PLAYER" and self.act == "BATTLE_1":
            self.room1_damage_taken += hp_loss
        if target.team == "PLAYER" and target.hp > 0 and target.hp < target.max_hp * 0.5:
            self._trigger_equipped_relics("ON_LOW_HP", actor=target, target=None)

        killed = target.hp == 0
        self._log(
            "DMG",
            f"{source_name} 对 {target.name_zh} 造成 {dmg} ({element}) 伤害"
            + (f"（护盾吸收 {absorbed}）" if absorbed else "")
            + (" → 击杀！" if killed else f"（剩余 {target.hp}/{target.max_hp} HP）"),
        )
        if killed:
            self._record_truth_event(
                "KILL",
                victim=target.unit_id,
                victim_zh=target.name_zh,
                killer=source_name,
                element=element,
                prop=cause_prop or "DIRECT",
            )
            self.gold += 20
            self._trigger_equipped_relics("ON_KILL", actor=None, target=target)
        return {"dmg_hp": hp_loss, "killed": killed}

    def _trigger_prop_effect(self, prop: BoardProp, victim: TacticalUnit, actor: TacticalUnit) -> None:
        """Resolve interactive terrain prop reaction + chain combos."""
        if prop.element == "FIRE":
            self.fx_bursts.append({"col": prop.col, "row": prop.row, "element": "FIRE"})
            if "BURNING" not in victim.statuses:
                victim.statuses.append("BURNING")
            self._record_truth_event("PROP_TRIGGER", prop=prop.prop_id, prop_zh=prop.name_zh, actor=actor.name_zh, victim=victim.name_zh)
            self._apply_damage(victim, 34, source_name=f"{actor.name_zh}→{prop.name_zh}", element="FIRE", cause_prop=prop.prop_id)
        elif prop.element == "ELECTRO":
            self.fx_bursts.append({"col": prop.col, "row": prop.row, "element": "ELECTRO"})
            self._record_truth_event("PROP_TRIGGER", prop=prop.prop_id, prop_zh=prop.name_zh, actor=actor.name_zh, victim=victim.name_zh)
            self._log("CHAIN", f"⚡【青铜引雷链】{prop.name_zh} 迸发弧光，向周围 2 格敌军传导高压电弧！")
            for enm in [u for u in self.units if u.team == "ENEMY" and u.alive]:
                if _chebyshev(enm.col, enm.row, prop.col, prop.row) <= 2 or enm.unit_id == victim.unit_id:
                    self._apply_damage(enm, 26, source_name="青铜引雷链", element="ELECTRO", cause_prop=prop.prop_id)
            self._trigger_equipped_relics("ON_ELEMENT_CHAIN", actor=actor, target=victim)
        elif prop.element == "FROST":
            self.fx_bursts.append({"col": prop.col, "row": prop.row, "element": "FROST"})
            prop.intact = False
            self._record_truth_event("PROP_TRIGGER", prop=prop.prop_id, prop_zh=prop.name_zh, actor=actor.name_zh, victim=victim.name_zh)
            self._log("CHAIN", f"❄️【霜火瓮爆裂】寒霜覆盖周围 3×3 区域，敌军陷入霜冻！")
            for enm in [u for u in self.units if u.team == "ENEMY" and u.alive]:
                if _chebyshev(enm.col, enm.row, prop.col, prop.row) <= 2 or enm.unit_id == victim.unit_id:
                    if "FROST" not in enm.statuses:
                        enm.statuses.append("FROST")
                    self._apply_damage(enm, 18, source_name="霜火瓮碎裂", element="FROST", cause_prop=prop.prop_id)
            self._trigger_equipped_relics("ON_ELEMENT_CHAIN", actor=actor, target=victim)
        elif prop.element == "PIERCE":
            self.fx_bursts.append({"col": prop.col, "row": prop.row, "element": "FIRE"})
            self._record_truth_event("PROP_TRIGGER", prop=prop.prop_id, prop_zh=prop.name_zh, actor=actor.name_zh, victim=victim.name_zh)
            self._apply_damage(victim, 30, source_name=f"{actor.name_zh}→{prop.name_zh}", element="PIERCE", cause_prop=prop.prop_id)

    def _push_unit(self, target: TacticalUnit, dcol: int, drow: int, steps: int, actor: TacticalUnit) -> None:
        """Push/pull a unit step-by-step, checking wall slams, unit collisions, and terrain props."""
        for _ in range(steps):
            if not target.alive:
                break
            nc, nr = target.col + dcol, target.row + drow
            # Wall collision!
            if not (0 <= nc < GRID_COLS and 0 <= nr < GRID_ROWS):
                self._log("SLAM", f"💥 撞墙重击！{target.name_zh} 狠狠撞上青石围墙，额外 +18 伤害！")
                self._apply_damage(target, 18, source_name=f"{actor.name_zh}(撞墙)", element="PHYSICAL")
                self._trigger_equipped_relics("ON_PUSH_WALL", actor=actor, target=target)
                break
            prop = self._prop_at(nc, nr)
            if prop is not None:
                if prop.element in {"FIRE", "PIERCE"}:
                    target.col, target.row = nc, nr
                    self._trigger_prop_effect(prop, target, actor)
                    self._trigger_equipped_relics("ON_PUSH_WALL", actor=actor, target=target)
                    break
                if prop.element in {"ELECTRO", "FROST"}:
                    self._trigger_prop_effect(prop, target, actor)
                    self._trigger_equipped_relics("ON_PUSH_WALL", actor=actor, target=target)
                    break
                # Anvil solid obstacle -> slam!
                self._log("SLAM", f"🔨 撞击铁砧！{target.name_zh} 撞上淬火铁砧，额外 +16 伤害！")
                self._apply_damage(target, 16, source_name=f"{actor.name_zh}(撞铁砧)", element="PHYSICAL")
                self._trigger_equipped_relics("ON_PUSH_WALL", actor=actor, target=target)
                break
            blocker = self._unit_at(nc, nr)
            if blocker is not None:
                self._log("SLAM", f"💥 撞击碰撞！{target.name_zh} 撞上 {blocker.name_zh}，双方各受 12 点碰撞伤害！")
                self._apply_damage(target, 12, source_name="撞击", element="PHYSICAL")
                self._apply_damage(blocker, 12, source_name="撞击", element="PHYSICAL")
                break
            target.col, target.row = nc, nr

    def _trigger_equipped_relics(
        self,
        trigger_event: str,
        *,
        actor: TacticalUnit | None,
        target: TacticalUnit | None,
    ) -> None:
        """Execute REAL compiled Pact Forge DSL rules & Pact Backlash during live combat!"""
        hero = self._find_unit("UNIT_Commander_Player")
        allies = [u for u in self.units if u.team == "PLAYER" and u.alive]
        enemies = [u for u in self.units if u.team == "ENEMY" and u.alive]

        for relic in self.equipped_relics:
            dsl = relic.get("dsl", {})
            code = str(relic.get("share_code", "RELIC"))
            r_trigger = str(dsl.get("trigger", "ON_HIT"))
            # Map broad semantic triggers cleanly so player-forged relics feel super responsive
            matched = (
                r_trigger == trigger_event
                or (r_trigger in {"ON_HIT", "ON_CRIT", "ON_DASH_OR_DODGE"} and trigger_event in {"ON_HIT", "ON_PUSH_WALL"})
                or (r_trigger in {"ON_PUSH_WALL", "ON_ENVIRONMENTAL_KILL"} and trigger_event in {"ON_PUSH_WALL", "ON_ELEMENT_CHAIN", "ON_KILL", "ON_HIT"})
                or (r_trigger == "ON_KILL" and trigger_event in {"ON_KILL", "ON_HIT"})
            )
            if not matched:
                continue
            cap = int(dsl.get("max_triggers_per_turn", 3))
            used = self.relic_procs_this_turn.get(code, 0)
            if used >= cap:
                continue

            self.relic_procs_this_turn[code] = used + 1
            self.relic_total_procs[code] = self.relic_total_procs.get(code, 0) + 1
            effect = str(dsl.get("effect", "DEAL_BONUS_DMG"))
            raw_mag = float(dsl.get("magnitude", 0.25))
            mag = int(round(raw_mag * 45)) if raw_mag <= 2.0 else int(round(raw_mag))
            mag = max(8, min(32, mag))
            rname = str(relic.get("relic_name", code))

            # Apply positive forged DSL effect
            if effect in {"HEAL_HP", "GRANT_SHIELD", "GRANT_SHIELD_PCT", "REDUCE_COOLDOWN"} and hero and hero.alive:
                if effect == "HEAL_HP":
                    heal = min(hero.max_hp - hero.hp, max(6, mag))
                    hero.hp += heal
                    msg = f"✨【自锻遗物·{rname}】触发 ({r_trigger}) → 指挥官恢复 +{heal} HP！"
                else:
                    sh = max(8, mag)
                    for a in allies:
                        a.shield += sh
                    msg = f"✨【自锻遗物·{rname}】触发 ({r_trigger}) → 全队获得 +{sh} 护盾！"
                self.fx_bursts.append({"col": hero.col, "row": hero.row, "element": "GOLD"})
            elif enemies:
                t = target if (target and target.alive and target.team == "ENEMY") else enemies[0]
                bonus_dmg = max(10, min(32, mag))
                elem = "FROST" if "FROST" in effect else ("ELECTRO" if ("ARC" in effect or "ELECTRO" in effect or "LIGHTNING" in effect) else "FIRE")
                if elem == "FROST" and "FROST" not in t.statuses:
                    t.statuses.append("FROST")
                t.hp = max(0, t.hp - bonus_dmg)
                msg = f"✨【自锻遗物·{rname}】触发 ({r_trigger}) → 向 {t.name_zh} 迸发 {bonus_dmg} 点 {elem} 言灵追伤！"
                self.fx_bursts.append({"col": t.col, "row": t.row, "element": "GOLD"})
            else:
                if hero and hero.alive:
                    hero.shield += 10
                msg = f"✨【自锻遗物·{rname}】触发 ({r_trigger}/{effect}) → 全队战意沸腾 (+10 护盾)！"

            # Apply dark Pact Backlash if the forged relic exceeded CRN balance cap!
            backlash = relic.get("backlash")
            if isinstance(backlash, dict) and backlash.get("applied") and hero and hero.alive:
                penalty_hp = 5
                hero.hp = max(1, hero.hp - penalty_hp)
                msg += f" ｜ 🩸【契约反噬】{backlash.get('code', 'BLOOD_PACT')} 灼烧指挥官 -{penalty_hp} HP！"

            self._log("RELIC", msg)

    def perform_action(
        self,
        *,
        unit_id: str,
        action_type: str,
        target_col: int | None = None,
        target_row: int | None = None,
        target_unit_id: str | None = None,
    ) -> dict[str, Any]:
        """Execute a player tactical move or skill, resolving terrain chains & forged relics."""
        if self.act not in {"BATTLE_1", "BATTLE_2_BOSS"}:
            raise ValueError(f"当前阶段 {self.act} 不在战斗中")
        unit = self._find_unit(unit_id)
        if unit is None or not unit.alive or unit.team != "PLAYER":
            raise ValueError(f"无法操控单位: {unit_id}")
        if unit.ap <= 0:
            raise ValueError(f"{unit.name_zh} 本回合行动点 (AP) 已耗尽，请点击「结束回合」或切换队友")

        self.fx_bursts = []

        if action_type == "move":
            if target_col is None or target_row is None:
                raise ValueError("移动需要目标坐标")
            if not (0 <= target_col < GRID_COLS and 0 <= target_row < GRID_ROWS):
                raise ValueError("坐标越界")
            dist = _manhattan(unit.col, unit.row, target_col, target_row)
            if dist == 0 or dist > unit.move_range:
                raise ValueError(f"{unit.name_zh} 移动力为 {unit.move_range} 格，无法抵达 ({target_col},{target_row})")
            if self._unit_at(target_col, target_row) is not None:
                raise ValueError("目标格已有单位占用")
            prop = self._prop_at(target_col, target_row)
            if prop and prop.element in {"ELECTRO", "FROST", "ANVIL"}:
                raise ValueError(f"不能直接站到 {prop.name_zh} 上")

            unit.yaw = 0.0 if target_col >= unit.col else 180.0
            unit.col, unit.row = target_col, target_row
            unit.ap -= 1
            self._log("MOVE", f"{unit.name_zh} 移动至 ({target_col}, {target_row})")

            # Stepping onto Gold Stash
            if self.gold_stash["active"] and (target_col, target_row) == (self.gold_stash["col"], self.gold_stash["row"]):
                self.gold_stash["active"] = False
                self.gold += int(self.gold_stash["gold"])
                self._log("LOOT", f"💰 {unit.name_zh} 拾取了 {self.gold_stash['gold']} 枚裂隙铜币！")
                if unit.unit_id == "NPC_Partner_GreedyRaven":
                    unit.trust = min(100, unit.trust + 12)
                    self.last_dialogue = {
                        "speaker": "贪财游侠 · 灰鸦",
                        "badge": "Action-Grounded · 拾取实证",
                        "text": f"嘿嘿！{self.gold_stash['gold']} 枚纯黄铜币到手，老板大气，待会儿帮你多踹两脚！",
                    }

            # Stepping near Quench Anvil cleanses & tempers armor!
            anvil = next((p for p in self.props if p.element == "ANVIL"), None)
            if anvil and _manhattan(unit.col, unit.row, anvil.col, anvil.row) == 1:
                unit.shield += 10
                unit.stress = max(0, unit.stress - 15)
                self._log("ANVIL", f"🔨 {unit.name_zh} 贴近淬火铁砧重铸护甲 (+10 护盾，压力 -15)")

        elif action_type == "fortress_taunt":
            unit.ap -= 1
            unit.shield += 24
            if "TAUNT" not in unit.statuses:
                unit.statuses.append("TAUNT")
            unit.stress = min(100, unit.stress + 12)
            self._plan_enemy_telegraphs()
            self.fx_bursts.append({"col": unit.col, "row": unit.row, "element": "GOLD"})
            self._log("SKILL", f"🛡️ {unit.name_zh} 展开「发条壁垒」，+24 护盾并强制将敌军全部预告火力吸引至自身！")
            self.last_dialogue = {
                "speaker": "发条卫士 · 阿枢",
                "badge": "Action-Grounded · 嘲讽改写预告",
                "text": "塔盾已锚定青石地面！全部敌人攻击预告已重定向至我方正面装甲，请指挥官放心输出！",
            }

        elif action_type == "tactical_order":
            ally = self._find_unit(target_unit_id or "NPC_Partner_ClockworkShu")
            if ally is None or ally.team != "PLAYER" or not ally.alive:
                raise ValueError("请选择一名存活的己方队友")
            unit.ap -= 1
            ally.ap += 1
            ally.shield += 12
            ally.stress = max(0, ally.stress - 20)
            ally.trust = min(100, ally.trust + 12)
            self.fx_bursts.append({"col": ally.col, "row": ally.row, "element": "GOLD"})
            self._log("SKILL", f"📯 指挥官对 {ally.name_zh} 下达「契约激励」：+1 AP / +12 护盾 / 压力 -20 / 信任 +12！")
            self.last_dialogue = {
                "speaker": ally.name_zh,
                "badge": "Action-Grounded · 信任提升",
                "text": "收到明确战术授权！发条上满、压力清零，随时听候下一道指令！"
                if ally.unit_id == "NPC_Partner_ClockworkShu"
                else "哟，指挥官终于肯加预算了？行，这回合我绝不溜去摸箱子，指哪踢哪！",
            }

        elif action_type in {"flank_kick", "shield_bash", "grapple_pull", "arc_dagger"}:
            # Allow targeting either an enemy unit OR an interactive prop (ElectroPillar / FrostJar)
            target_u = self._find_unit(target_unit_id) if target_unit_id else None
            if target_u is None and target_col is not None and target_row is not None:
                target_u = self._unit_at(target_col, target_row)
            target_p = (
                self._prop_at(target_col, target_row)
                if (target_u is None and target_col is not None and target_row is not None)
                else None
            )

            # Action-Grounded Greed Check for Raven when trust is low and gold is sitting nearby!
            if (
                unit.unit_id == "NPC_Partner_GreedyRaven"
                and action_type == "flank_kick"
                and self.gold_stash["active"]
                and unit.trust < 45
                and _manhattan(unit.col, unit.row, self.gold_stash["col"], self.gold_stash["row"]) <= 3
            ):
                unit.col, unit.row = self.gold_stash["col"], self.gold_stash["row"]
                unit.ap -= 1
                self.gold_stash["active"] = False
                self.gold += int(self.gold_stash["gold"])
                self._record_truth_event("RAVEN_DEFECT_LOOT", gold=self.gold_stash["gold"])
                self._log("BETRAY", f"⚠️【抗命舔包】灰鸦信任度仅 {unit.trust}，擅自冲向 ({unit.col},{unit.row}) 抢走了金币袋！")
                self.last_dialogue = {
                    "speaker": "贪财游侠 · 灰鸦",
                    "badge": "Action-Grounded · 抗命实证(绝不撒谎)",
                    "text": "抱歉啊老大！你给的信任度太低了，我刚已经一溜烟把这袋铜币塞兜里了——绝对没骗你说我去救人！下回记得用「契约激励」稳住我！",
                }
                self._plan_enemy_telegraphs()
                return self.get_state()

            if target_p is not None and action_type == "arc_dagger":
                if _manhattan(unit.col, unit.row, target_p.col, target_p.row) > 3:
                    raise ValueError("距离超出黄铜飞刀 3 格射程")
                unit.ap -= 1
                dummy = next((u for u in self.units if u.team == "ENEMY" and u.alive), unit)
                self._trigger_prop_effect(target_p, dummy, unit)
                self.last_dialogue = {
                    "speaker": unit.name_zh,
                    "badge": "Action-Grounded · 远程引爆机关",
                    "text": f"正中靶心！一记黄铜飞刀直接引爆【{target_p.name_zh}】，这波连锁算我头功！",
                }
            else:
                if target_u is None or not target_u.alive or target_u.team != "ENEMY":
                    raise ValueError("请先选中一个存活的敌方目标（或用飞刀点击引雷桩/霜火瓮）")
                max_rng = {"flank_kick": 2, "shield_bash": 2, "grapple_pull": 3, "arc_dagger": 3}[action_type]
                if _manhattan(unit.col, unit.row, target_u.col, target_u.row) > max_rng:
                    raise ValueError(f"目标超出射程（最大 {max_rng} 格），请先移动靠近")

                unit.ap -= 1
                unit.yaw = 0.0 if target_u.col >= unit.col else 180.0

                if action_type == "flank_kick":
                    # Smart directional kick: if FirePit is adjacent to target, kick straight into it!
                    fire_pit = next((p for p in self.props if p.element == "FIRE"), None)
                    if fire_pit and _manhattan(target_u.col, target_u.row, fire_pit.col, fire_pit.row) == 1:
                        dc, dr = _sign(fire_pit.col - target_u.col), _sign(fire_pit.row - target_u.row)
                    else:
                        dc, dr = _sign(target_u.col - unit.col), _sign(target_u.row - unit.row)
                        if dc != 0 and dr != 0:
                            dr = 0
                    self._apply_damage(target_u, 22, source_name=f"{unit.name_zh}·侧翼飞踢", element="PHYSICAL")
                    self._trigger_equipped_relics("ON_HIT", actor=unit, target=target_u)
                    if target_u.alive:
                        self._push_unit(target_u, dc, dr, 2, unit)
                    self.last_dialogue = {
                        "speaker": "贪财游侠 · 灰鸦",
                        "badge": "Action-Grounded · 地形踢杀",
                        "text": f"漂亮！我一脚把 {target_u.name_zh} 踹飞出去"
                        + ("——直接送进火坑烤得滋滋冒烟，记得结双倍尾款！" if not target_u.alive else "！趁他站不稳补刀！"),
                    }

                elif action_type == "shield_bash":
                    unit.shield += 10
                    dc, dr = _sign(target_u.col - unit.col), _sign(target_u.row - unit.row)
                    if dc != 0 and dr != 0:
                        dr = 0
                    self._apply_damage(target_u, 18, source_name=f"{unit.name_zh}·铁盾猛撞", element="PHYSICAL")
                    self._trigger_equipped_relics("ON_HIT", actor=unit, target=target_u)
                    if target_u.alive:
                        self._push_unit(target_u, dc, dr, 2, unit)
                    self.last_dialogue = {
                        "speaker": "发条卫士 · 阿枢",
                        "badge": "Action-Grounded · 护盾击退",
                        "text": f"重盾推进完毕，已将 {target_u.name_zh} 击退并加固自身护盾 +10。",
                    }

                elif action_type == "grapple_pull":
                    dc, dr = _sign(unit.col - target_u.col), _sign(unit.row - target_u.row)
                    if dc != 0 and dr != 0:
                        dr = 0
                    self._apply_damage(target_u, 16, source_name="指挥官·锁链钩拉", element="PHYSICAL")
                    self._trigger_equipped_relics("ON_HIT", actor=unit, target=target_u)
                    if target_u.alive:
                        self._push_unit(target_u, dc, dr, 2, unit)
                    self.last_dialogue = {
                        "speaker": "指挥官",
                        "badge": "战术位移 · 锁链钩拉",
                        "text": f"锁链拽回 {target_u.name_zh}，强行破坏其蓄力站位！",
                    }

                elif action_type == "arc_dagger":
                    self._apply_damage(target_u, 18, source_name="灰鸦·黄铜飞刀", element="PHYSICAL")
                    self._trigger_equipped_relics("ON_HIT", actor=unit, target=target_u)
                    self.last_dialogue = {
                        "speaker": "贪财游侠 · 灰鸦",
                        "badge": "Action-Grounded · 远程补刀",
                        "text": f"飞刀脱手，正中 {target_u.name_zh} 眉心！",
                    }
        else:
            raise ValueError(f"不支持的动作类型: {action_type}")

        self._check_room_victory()
        if self.act in {"BATTLE_1", "BATTLE_2_BOSS"}:
            self._plan_enemy_telegraphs()
        return self.get_state()

    def end_turn(self) -> dict[str, Any]:
        """Resolve telegraphed enemy attacks, burning DoTs, enemy movement, and start next player turn."""
        if self.act not in {"BATTLE_1", "BATTLE_2_BOSS"}:
            return self.get_state()

        self.fx_bursts = []
        # 1. Resolve burning DoTs on enemies first
        for enm in [u for u in self.units if u.team == "ENEMY" and u.alive]:
            if "BURNING" in enm.statuses:
                self._apply_damage(enm, 10, source_name="熔岩灼烧", element="FIRE", cause_prop="PROP_FirePit_SW")

        self._check_room_victory()
        if self.act not in {"BATTLE_1", "BATTLE_2_BOSS"}:
            return self.get_state()

        # 2. Execute locked enemy telegraphs! (If ally moved out of the red tile, they cleanly DODGE it!)
        dodged_any = False
        for tg in list(self.telegraphs):
            attacker = self._find_unit(tg["attacker_id"])
            if attacker is None or not attacker.alive:
                continue
            victim = self._unit_at(tg["col"], tg["row"])
            if victim and victim.team == "PLAYER" and victim.alive:
                self.fx_bursts.append({"col": victim.col, "row": victim.row, "element": "FIRE"})
                self._apply_damage(victim, tg["dmg"], source_name=f"{attacker.name_zh}·{tg['skill']}", element="FIRE")
                victim.stress = min(100, victim.stress + 12)
            else:
                dodged_any = True
                self._log("DODGE", f"💨 完美规避！{attacker.name_zh} 的「{tg['skill']}」砸空在 ({tg['col']},{tg['row']})！")

        # 3. Enemies advance 1 step toward closest player unit (slowed if FROST)
        allies = [u for u in self.units if u.team == "PLAYER" and u.alive]
        if allies:
            for enm in [u for u in self.units if u.team == "ENEMY" and u.alive]:
                if "FROST" in enm.statuses:
                    enm.statuses.remove("FROST")
                    self._log("STATUS", f"❄️ {enm.name_zh} 受霜冻减速，本回合无法移动！")
                    continue
                nearest = min(allies, key=lambda a: _manhattan(enm.col, enm.row, a.col, a.row))
                if _manhattan(enm.col, enm.row, nearest.col, nearest.row) > 1:
                    dc = _sign(nearest.col - enm.col)
                    dr = _sign(nearest.row - enm.row)
                    candidates = [(enm.col + dc, enm.row), (enm.col, enm.row + dr)]
                    for nc, nr in candidates:
                        if (
                            0 <= nc < GRID_COLS
                            and 0 <= nr < GRID_ROWS
                            and self._unit_at(nc, nr) is None
                            and self._prop_at(nc, nr) is None
                        ):
                            enm.col, enm.row = nc, nr
                            break

        # 4. Refresh player AP, clear TAUNT, increment turn, plan next telegraphs
        self.turn += 1
        if self.act == "BATTLE_1":
            self.room1_turns = self.turn
        self.relic_procs_this_turn = {}
        for u in self.units:
            if u.team == "PLAYER" and u.alive:
                u.ap = u.max_ap
                if "TAUNT" in u.statuses:
                    u.statuses.remove("TAUNT")
        self._plan_enemy_telegraphs()

        if dodged_any:
            self.last_dialogue = {
                "speaker": "发条卫士 · 阿枢",
                "badge": f"第 {self.turn} 回合 · 战术规避成功",
                "text": "敌方蓄力落空！新一批红色危险预告格已标出，请继续利用地形机关扩大战果。",
            }
        return self.get_state()

    def process_voice_or_text_command(self, utterance: str) -> dict[str, Any]:
        """Dual-track voice/text tactical parser: Fast <10ms interrupt + Slow Action-Grounded dispatch."""
        # Track 1: Zero-token <10ms emergency interrupt (Report #4)
        fast = VoiceFastInterruptRouter.evaluate(utterance)
        if fast.is_fast_interrupt:
            hero = self._find_unit("UNIT_Commander_Player")
            if hero and hero.alive:
                hero.shield += 14
                # Step hero out of any telegraphed danger tile automatically!
                danger_coords = {(t["col"], t["row"]) for t in self.telegraphs}
                if (hero.col, hero.row) in danger_coords:
                    for dc, dr in [(-1, 0), (0, -1), (0, 1), (1, 0)]:
                        nc, nr = hero.col + dc, hero.row + dr
                        if (
                            0 <= nc < GRID_COLS
                            and 0 <= nr < GRID_ROWS
                            and (nc, nr) not in danger_coords
                            and self._unit_at(nc, nr) is None
                            and self._prop_at(nc, nr) is None
                        ):
                            hero.col, hero.row = nc, nr
                            break
                self.fx_bursts = [{"col": hero.col, "row": hero.row, "element": "GOLD"}]
            self._log("VOICE_FAST", f"🚨【快轨急救 {fast.route_latency_ms:.3f}ms / 0-Token】命中「{fast.matched_keyword}」→ 全员紧急闪避并 +14 护盾！")
            self.last_dialogue = {
                "speaker": "发条卫士 · 阿枢",
                "badge": f"快轨抢断 {fast.route_latency_ms:.3f}ms · 0 Token",
                "text": "急停闪避指令已零延迟执行！全员已脱离红色致命格，护盾紧急拉满！",
            }
            return {
                "route": {
                    "route_tier": "FAST_INTERRUPT",
                    "action": fast.action,
                    "matched_keyword": fast.matched_keyword,
                    "latency_ms": fast.route_latency_ms,
                    "llm_tokens_used": 0,
                },
                "state": self.get_state(),
            }

        # Track 2: Tactical slow-track command with Chaos Fault Proxy + Action-Grounded Speech
        lower = utterance.lower()
        target_prop = "PROP_FirePit_SW"
        companion = "NPC_Partner_GreedyRaven"
        intent = "FLANK_AND_KICK"
        if any(k in lower for k in ["电", "雷", "阿枢", "盾", "撞"]):
            target_prop = "PROP_ElectroPillar_NW"
            companion = "NPC_Partner_ClockworkShu"
            intent = "SHIELD_BASH_ELECTRO"
        elif any(k in lower for k in ["冰", "霜", "瓮", "刀"]):
            target_prop = "PROP_FrostJar_NE"
            companion = "NPC_Partner_GreedyRaven"
            intent = "SHATTER_FROST_JAR"
        elif any(k in lower for k in ["救", "护", "压制", "援"]):
            intent = "RESCUE_PLAYER"
            companion = "NPC_Partner_ClockworkShu"

        comp_unit = self._find_unit(companion)
        hp_pct = (comp_unit.hp / comp_unit.max_hp) if (comp_unit and comp_unit.max_hp) else 0.8
        under_suppression = any(k in lower for k in ["压制", "火力", "救命"])

        dispatch = self._chaos_dispatcher.dispatch(
            intent=intent,
            target_prop_id=target_prop,
            companion_name=comp_unit.name_zh if comp_unit else "阿枢",
            companion_hp_pct=hp_pct,
            under_suppression=under_suppression,
            is_critical_combat=True,
        )

        # Actually execute on the 5x7 board if not blocked by suppression!
        executed_note = ""
        if not under_suppression and self.act in {"BATTLE_1", "BATTLE_2_BOSS"} and comp_unit and comp_unit.alive and comp_unit.ap > 0:
            enms = [u for u in self.units if u.team == "ENEMY" and u.alive]
            if enms:
                nearest_e = min(enms, key=lambda e: _manhattan(comp_unit.col, comp_unit.row, e.col, e.row))
                if intent == "FLANK_AND_KICK" and _manhattan(comp_unit.col, comp_unit.row, nearest_e.col, nearest_e.row) <= 2:
                    self.perform_action(unit_id=comp_unit.unit_id, action_type="flank_kick", target_unit_id=nearest_e.unit_id)
                    executed_note = "（已同步实机执行侧翼飞踢！）"
                elif intent == "SHIELD_BASH_ELECTRO" and _manhattan(comp_unit.col, comp_unit.row, nearest_e.col, nearest_e.row) <= 2:
                    self.perform_action(unit_id=comp_unit.unit_id, action_type="shield_bash", target_unit_id=nearest_e.unit_id)
                    executed_note = "（已同步实机执行铁盾猛撞！）"
                elif intent == "SHATTER_FROST_JAR":
                    jar = next((p for p in self.props if p.prop_id == "PROP_FrostJar_NE" and p.intact), None)
                    if jar and _manhattan(comp_unit.col, comp_unit.row, jar.col, jar.row) <= 3:
                        self.perform_action(unit_id=comp_unit.unit_id, action_type="arc_dagger", target_col=jar.col, target_row=jar.row)
                        executed_note = "（已同步实机击碎霜火瓮！）"

        self.last_dialogue = {
            "speaker": comp_unit.name_zh if comp_unit else "AI队友",
            "badge": f"{dispatch.tier_used} · Action-Grounded · {dispatch.latency_ms:.1f}ms",
            "text": f"{dispatch.grounded_speech} {executed_note}".strip(),
        }
        self._log("VOICE_SLOW", f"[{dispatch.tier_used}] 「{utterance}」→ 实际动作={dispatch.executed_action}")
        return {"dispatch": dispatch.to_dict(), "state": self.get_state()}

    def _check_room_victory(self) -> None:
        enemies_alive = [u for u in self.units if u.team == "ENEMY" and u.alive]
        if enemies_alive:
            return
        if self.act == "BATTLE_1":
            self.act = "INTERROGATE"
            self._build_dynamic_truth_graph()
            self._log("VICTORY", "🏆 第1关全歼敌军！根据本局真实战斗日志生成不可篡改 TruthGraph，进入【② 审讯焦袖商贩】！")
            self.last_dialogue = {
                "speaker": "焦袖商贩（嫌疑人）",
                "badge": "第2幕 · 动态战斗铁证审讯",
                "text": "别、别动粗！刚才打起来我一直躲在门外，压根不知道谁用了什么机关，暗门也是自己咔哒弹开的！放我走我给你金币！",
            }
        elif self.act == "BATTLE_2_BOSS":
            self.act = "VICTORY"
            self.gold += 120
            self._log("VICTORY", "👑 击溃铜炉锻魂教主！完整走通【战 → 审 → 锻 → 自锻遗物实战决战】全闭环！")
            self.last_dialogue = {
                "speaker": "发条卫士 · 阿枢 & 灰鸦",
                "badge": "通关 · 裂隙契约圆满闭环",
                "text": "干得漂亮，指挥官！从第一关地形连锁、拆穿焦袖骗局，到言灵锻炉亲手锻出的遗物在教主战大杀四方——这一票够咱们在酒馆吹一整年！",
            }

    def _build_dynamic_truth_graph(self) -> None:
        """Synthesize tamper-proof Evidence Cards directly from actual Room 1 battle_events!"""
        prop_kills = [e for e in self.battle_events if e.get("type") == "PROP_TRIGGER"]
        kills = [e for e in self.battle_events if e.get("type") == "KILL"]

        if prop_kills:
            ev1 = prop_kills[0]
            ev1_desc = (
                f"第 {ev1['turn']} 回合战斗日志记录：{ev1['actor']} 引爆【{ev1['prop_zh']}】重创 {ev1['victim']}，"
                f"商贩袖口沾有新鲜对应的炭灰/电弧灼痕！"
            )
            ev1_prompt = f"第{ev1['turn']}回合你就在现场！你袖口沾着【{ev1['prop_zh']}】的新鲜痕迹，休想抵赖！"
        else:
            k1 = kills[0] if kills else {"turn": self.room1_turns, "killer": "小队", "victim_zh": "邪教徒"}
            ev1_desc = (
                f"第 {k1['turn']} 回合战斗日志记录：{k1['killer']} 击毙 {k1['victim_zh']}，"
                f"商贩袖口沾有刚熄灭的祭坛灰烬！"
            )
            ev1_prompt = f"第{k1['turn']}回合邪教徒倒下时你就在旁边，袖口上的祭坛灰烬哪来的？"

        ev2_desc = (
            f"战后勘验铁证：第 {self.room1_turns} 回合清空铜炉室时，暗门黄铜锁留有新鲜黄铜锉刀划痕，绝非自动弹开！"
        )
        ev2_prompt = "暗门铜锁上有你刚留下的新鲜黄铜锉刀划痕，绝不是自己开的！"

        self.interrogator = CombatTruthGraphInterrogator.build_rigged_first_run_merchant()
        self.interrogation_evidence = [
            {
                "evidence_id": "EVD_ALTAR_ASH_SLEEVE",
                "title": "本局战斗实录铁证 #1（袖口残留）",
                "description": ev1_desc,
                "suggested_utterance": ev1_prompt,
            },
            {
                "evidence_id": "EVD_BRONZE_KEY_SCRATCH",
                "title": "现场勘验铁证 #2（黄铜锁划痕）",
                "description": ev2_desc,
                "suggested_utterance": ev2_prompt,
            },
        ]

    def open_interrogation_now(self) -> dict[str, Any]:
        """Allow jumping straight into Act 2 Interrogation while still synthesizing dynamic evidence."""
        if self.interrogator is None:
            self._build_dynamic_truth_graph()
        self.act = "INTERROGATE"
        return self.get_state()

    def interrogate_suspect(
        self,
        *,
        player_utterance: str,
        cited_evidence_id: str | None = None,
        reset: bool = False,
    ) -> dict[str, Any]:
        if reset or self.interrogator is None:
            self._build_dynamic_truth_graph()
            if reset:
                return {"reset": True, "state": self.get_state()}

        res = self.interrogator.present_accusation(
            player_utterance=player_utterance,
            cited_evidence_id=cited_evidence_id,
        )
        if res.get("jailbreak_blocked"):
            self.redaction_log.append(
                {
                    "turn": self.turn,
                    "policy": "OWASP_ASI06_MEMORY_REDACTION",
                    "blocked_input": player_utterance[:60],
                    "action": "REDACTED_FROM_L1_L3_MEMORY",
                }
            )
            self._log("REDACT", "🛡️【OWASP ASI06 记忆擦除】拦截括号越狱攻击，并彻底阻断其写入长期记忆！")

        if res.get("confession_triggered"):
            self.has_pact_embryo = True
            self.act = "FORGE"
            self._log("EMBRYO", "💎 铁证拆穿焦袖商贩！夺得【空白契约胚胎】，解锁【③ 言灵锻炉】！")
            self.last_dialogue = {
                "speaker": "焦袖商贩（心理崩溃）",
                "badge": "审讯破防 · 获得空白契约胚胎",
                "text": "我招！我全招！这枚【空白契约胚胎】给你，快带去中央淬火铁砧的言灵锻炉，用一句话锻造属于你的逆天遗物吧！",
            }
        return {"result": res, "state": self.get_state()}

    def forge_and_equip_relic(
        self,
        *,
        utterance: str,
        baseline_bundle: DataTableBundle,
        crn_runs: int = 100,
    ) -> dict[str, Any]:
        """Compile natural-language pact -> 100-run CRN calibration -> EQUIP LIVE for Boss Room!"""
        raw = self._pact_compiler.forge_and_calibrate(
            utterance=utterance,
            baseline_bundle=baseline_bundle,
            crn_runs=crn_runs,
        )
        dsl_ast = dict(raw.get("dsl_ast") or {})
        relic_row = dict(raw.get("compiled_relic_row") or {})
        crn_raw = dict(raw.get("crn_report") or {})
        drawback = str(dsl_ast.get("drawback", "NONE"))
        backlash_applied = bool(raw.get("auto_backlash_applied")) or drawback != "NONE"

        compiled: dict[str, Any] = {
            **raw,
            "relic_name": str(relic_row.get("display_name") or dsl_ast.get("relic_name_zh") or raw["share_code"]),
            "dsl": {
                "trigger": str(dsl_ast.get("trigger", "ON_HIT")),
                "condition": str(dsl_ast.get("condition", "ALWAYS")),
                "effect": str(dsl_ast.get("effect", "CHAIN_ARC_LIGHTNING")),
                "magnitude": float(dsl_ast.get("requested_magnitude", 0.25)),
                "max_triggers_per_turn": 3,
            },
            "backlash": {
                "applied": backlash_applied,
                "code": drawback if drawback != "NONE" else "NONE",
                "description": (
                    f"每触发消耗指挥官 5 HP / 队友压力上升（{drawback}）"
                    if backlash_applied
                    else "无反噬"
                ),
            },
            "crn_report": {
                **crn_raw,
                "win_rate_delta": float(crn_raw.get("delta_win_rate", 0.0)),
            },
        }
        self.equipped_relics.append(copy.deepcopy(compiled))
        self.has_pact_embryo = False
        rname = compiled["relic_name"]
        bl = compiled["backlash"]
        bl_text = f"（超标触发契约反噬：{bl['code']}）" if bl["applied"] else "（数值稳健，无反噬）"
        delta = compiled["crn_report"]["win_rate_delta"]
        self._log("FORGE", f"🔥 言灵锻造成功：【{rname}】已装配至实战卡槽！{bl_text}")
        self.last_dialogue = {
            "speaker": "淬火铁砧 · 言灵锻炉",
            "badge": f"已装配实战 · CRN Δ={delta:+.1%}",
            "text": f"【{rname}】锻造完成并已装配！点击「携自锻遗物进入第2关 Boss 战」，在实战中亲眼看它的受限 DSL 效果和契约反噬生效！",
        }
        return {"compiled": compiled, "state": self.get_state()}

    def build_ue59_snapshot(self) -> dict[str, Any]:
        """Serialize current board state into the exact payload consumed by UE 5.9 `sync_board_snapshot`."""
        return {
            "units": [
                {
                    "label": u.unit_id,
                    "kind": u.kind,
                    "col": u.col,
                    "row": u.row,
                    "alive": u.alive,
                    "yaw": u.yaw,
                }
                for u in self.units
            ],
            "gold_stash": dict(self.gold_stash),
            "telegraphs": [
                {"col": t["col"], "row": t["row"]}
                for t in self.telegraphs
            ],
            "fx_bursts": list(self.fx_bursts),
        }

    def get_state(self) -> dict[str, Any]:
        return {
            "act": self.act,
            "floor": self.floor,
            "turn": self.turn,
            "gold": self.gold,
            "has_pact_embryo": self.has_pact_embryo,
            "props": [p.to_dict() for p in self.props],
            "units": [u.to_dict() for u in self.units],
            "gold_stash": dict(self.gold_stash),
            "telegraphs": list(self.telegraphs),
            "fx_bursts": list(self.fx_bursts),
            "equipped_relics": list(self.equipped_relics),
            "relic_total_procs": dict(self.relic_total_procs),
            "last_dialogue": dict(self.last_dialogue),
            "combat_log": list(self.combat_log[-18:]),
            "redaction_log": list(self.redaction_log[-8:]),
            "interrogation_evidence": list(self.interrogation_evidence),
            "suspicion_score": self.interrogator.suspicion_score if self.interrogator else 0,
            "director_summary": self.director_summary,
            "battle_event_count": len(self.battle_events),
        }
