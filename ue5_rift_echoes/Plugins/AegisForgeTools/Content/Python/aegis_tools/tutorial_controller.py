"""Progressive T0-T5 Interactive Tutorial Controller & Dynamic Card Text Formatter.

Zero Unreal Engine dependencies (pure Python stdlib) so it executes identically inside
UE 5.9 Python 3.13 PIE and host Python 3.12 automated test suites.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any


class TutorialStatus(StrEnum):
    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    SKIPPED = "SKIPPED"


class TutorialStage(StrEnum):
    T0_INTRO = "T0_INTRO"
    T1_ATTACK = "T1_ATTACK"
    T2_DEFEND = "T2_DEFEND"
    T3_COMBAT_LOOP = "T3_COMBAT_LOOP"
    T4_WUXING_SHENG = "T4_WUXING_SHENG"
    T5_SOLO_ENCOUNTER = "T5_SOLO_ENCOUNTER"


STAGE_ORDER: tuple[TutorialStage, ...] = (
    TutorialStage.T0_INTRO,
    TutorialStage.T1_ATTACK,
    TutorialStage.T2_DEFEND,
    TutorialStage.T3_COMBAT_LOOP,
    TutorialStage.T4_WUXING_SHENG,
    TutorialStage.T5_SOLO_ENCOUNTER,
)

ELEM_ZH_MAP: dict[str, str] = {
    "METAL": "金",
    "WOOD": "木",
    "WATER": "水",
    "FIRE": "火",
    "EARTH": "土",
    "PACT_GOLD": "太极",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def format_card_dynamic_overlay(
    card_def: dict[str, Any],
    *,
    effective_cost: int | None = None,
    effective_elem: str | None = None,
    is_upgraded: bool = False,
    release_id: str = "",
    manifest_sha256: str = "",
) -> dict[str, Any]:
    """Build 100% Release-driven dynamic card text for HUD rendering (eliminates baked stale copy)."""
    cid = str(card_def.get("card_id", ""))
    name_zh = str(card_def.get("name_zh", cid))
    if is_upgraded and not name_zh.endswith("+"):
        name_zh = f"{name_zh}+"
    cost = int(card_def.get("cost", 0)) if effective_cost is None else int(effective_cost)
    dmg = int(card_def.get("damage", 0))
    shd = int(card_def.get("shield", 0))
    hits = max(1, int(card_def.get("hits", 1)))
    draw = int(card_def.get("draw", 0))
    energy_gain = int(card_def.get("energy_gain", 0))
    burn = int(card_def.get("apply_burn", 0))
    self_hp = int(card_def.get("self_cost_hp", 0))
    elem = str(effective_elem or card_def.get("element", "METAL"))
    elem_zh = ELEM_ZH_MAP.get(elem, elem)
    target = str(card_def.get("target", "SINGLE_ENEMY"))

    stat_parts: list[str] = []
    if dmg > 0:
        dmg_txt = f"攻{dmg}×{hits}" if hits > 1 else f"攻{dmg}"
        if target == "ALL_ENEMIES":
            dmg_txt = f"全{dmg_txt}"
        stat_parts.append(dmg_txt)
    if shd > 0:
        stat_parts.append(f"盾{shd}")
    if draw > 0:
        stat_parts.append(f"抽+{draw}")
    if energy_gain > 0:
        stat_parts.append(f"能+{energy_gain}")
    if burn > 0:
        stat_parts.append(f"灼+{burn}")
    if self_hp > 0:
        stat_parts.append(f"自损{self_hp}")
    stats_line = " | ".join(stat_parts) if stat_parts else "战术"

    desc_raw = str(card_def.get("desc_zh", "")).strip()
    desc_lines = [ln.strip() for ln in desc_raw.splitlines() if ln.strip()]
    if not desc_lines:
        desc_lines = [stats_line]

    return {
        "card_id": cid,
        "name_zh": name_zh,
        "cost_text": str(cost),
        "cost": cost,
        "damage": dmg,
        "shield": shd,
        "hits": hits,
        "element": elem,
        "elem_zh": elem_zh,
        "stats_line": stats_line,
        "tag_zh": str(card_def.get("tag_zh", "")),
        "desc_lines": desc_lines,
        "desc_flat": " ".join(desc_lines),
        "release_id": release_id,
        "manifest_short": manifest_sha256[:12] if manifest_sha256 else "",
    }


class TutorialController:
    """Decoupled T0-T5 progressive onboarding state machine with safe JSON persistence."""

    def __init__(self, progress_path: Path | None = None) -> None:
        self.progress_path = progress_path
        self.status: TutorialStatus = TutorialStatus.NOT_STARTED
        self.stage: TutorialStage = TutorialStage.T0_INTRO
        self.completed_stages: list[str] = []
        self.attempts: int = 0
        self.stage_defeated: bool = False
        self.last_feedback: str = ""
        self.sheng_triggered_in_t4: bool = False
        self.attacked_in_t1: bool = False
        self.shielded_in_t2: bool = False
        self.enemy_blocked_in_t2: bool = False
        self.event_log: list[dict[str, Any]] = []
        self._load_progress()

    @property
    def is_active(self) -> bool:
        return self.status == TutorialStatus.IN_PROGRESS

    @property
    def should_start_on_boot(self) -> bool:
        return self.status in {TutorialStatus.NOT_STARTED, TutorialStatus.IN_PROGRESS}

    def _record(self, event: str, **extra: Any) -> None:
        self.event_log.append(
            {
                "event": event,
                "status": self.status.value,
                "stage": self.stage.value,
                "ts_utc": _utc_now(),
                **extra,
            }
        )

    def _load_progress(self) -> None:
        if self.progress_path is None or not self.progress_path.is_file():
            return
        try:
            raw = json.loads(self.progress_path.read_text(encoding="utf-8"))
            st = TutorialStatus(raw.get("status", TutorialStatus.NOT_STARTED.value))
            stg = TutorialStage(raw.get("current_stage", TutorialStage.T0_INTRO.value))
            self.status = st
            self.stage = stg
            self.completed_stages = [str(x) for x in raw.get("completed_stages", []) if isinstance(x, str)]
            self.attempts = int(raw.get("attempts", 0))
            # Crash recovery safety: if previous session died mid-T0..T5, restart cleanly from current stage
            if self.status == TutorialStatus.IN_PROGRESS:
                self._reset_stage_transient_flags()
        except Exception:
            # Never lock the game on corrupt/partial progress JSON
            self.status = TutorialStatus.NOT_STARTED
            self.stage = TutorialStage.T0_INTRO
            self.completed_stages = []
            self.attempts = 0

    def save_progress(self) -> None:
        if self.progress_path is None:
            return
        try:
            self.progress_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "schema_version": "tutorial-progress-v1",
                "status": self.status.value,
                "current_stage": self.stage.value,
                "completed_stages": list(self.completed_stages),
                "attempts": self.attempts,
                "updated_at_utc": _utc_now(),
            }
            tmp = self.progress_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, self.progress_path)
        except OSError:
            pass

    def _reset_stage_transient_flags(self) -> None:
        self.stage_defeated = False
        self.attacked_in_t1 = False
        self.shielded_in_t2 = False
        self.enemy_blocked_in_t2 = False
        self.sheng_triggered_in_t4 = False
        self.last_feedback = ""

    def begin_or_resume(self, *, restart_from_t0: bool = False) -> TutorialStage:
        if restart_from_t0 or self.status == TutorialStatus.NOT_STARTED:
            self.stage = TutorialStage.T0_INTRO
            self.completed_stages = []
            self.attempts += 1
        elif self.status in {TutorialStatus.COMPLETED, TutorialStatus.SKIPPED}:
            self.stage = TutorialStage.T0_INTRO
            self.completed_stages = []
            self.attempts += 1
        self.status = TutorialStatus.IN_PROGRESS
        self._reset_stage_transient_flags()
        self._record("TUTORIAL_STARTED", restart_from_t0=restart_from_t0)
        self.save_progress()
        return self.stage

    def skip_tutorial(self) -> None:
        self.status = TutorialStatus.SKIPPED
        self._reset_stage_transient_flags()
        self._record("TUTORIAL_SKIPPED")
        self.save_progress()

    def retry_current_stage(self) -> TutorialStage:
        self.status = TutorialStatus.IN_PROGRESS
        self._reset_stage_transient_flags()
        self.attempts += 1
        self._record("TUTORIAL_STAGE_RETRY")
        self.save_progress()
        return self.stage

    def _mark_stage_done(self, stage: TutorialStage) -> None:
        if stage.value not in self.completed_stages:
            self.completed_stages.append(stage.value)

    def advance_from_t0(self) -> None:
        if self.is_active and self.stage == TutorialStage.T0_INTRO:
            self._mark_stage_done(TutorialStage.T0_INTRO)
            self.stage = TutorialStage.T1_ATTACK
            self._record("STAGE_ADVANCED", to=self.stage.value)
            self.save_progress()

    def get_stage_encounter_spec(self) -> dict[str, Any]:
        """Return deterministic minimal encounter & deck specification for the active tutorial stage."""
        if self.stage in {
            TutorialStage.T0_INTRO,
            TutorialStage.T1_ATTACK,
            TutorialStage.T2_DEFEND,
            TutorialStage.T3_COMBAT_LOOP,
        }:
            return {
                "title": "新手试炼 · 基础攻防 (T0-T3)",
                "hero_hp": 50,
                "deck": [
                    "CARD_BronzeArc",
                    "CARD_BronzeArc",
                    "CARD_ClockShield",
                    "CARD_ClockShield",
                    "CARD_EmberSlash",
                    "CARD_ClockShield",
                ],
                "opening_hand": ["CARD_BronzeArc", "CARD_BronzeArc", "CARD_ClockShield"],
                "enemies": [
                    {
                        "slot": 0,
                        "name": "孤魂纸人",
                        "story": "《教学》",
                        "mat": "/Game/RiftTable/Materials/MI_LiaozhaiPaperPale",
                        "sprite_mi": "/Game/RiftTable/Materials/MI_CHAR_Jiangshi",
                        "hp": 16,
                        "shield": 0,
                        "atk": 5,
                        "element": "METAL",
                        "weakness": "FIRE",
                        "stagger": 2,
                        "xp": 15,
                        "ore": 0,
                        "initial_statuses": [],
                        "base_pos": (220.0, -30.0, 176.0),
                    }
                ],
                "allow_combo_mult": False,
                "allow_hex_drop": False,
            }
        if self.stage == TutorialStage.T4_WUXING_SHENG:
            return {
                "title": "新手试炼 · 五行相生 (T4)",
                "hero_hp": 55,
                "deck": [
                    "CARD_AnvilTemper",
                    "CARD_EmberSlash",
                    "CARD_ClockShield",
                    "CARD_AnvilTemper",
                    "CARD_EmberSlash",
                    "CARD_ClockShield",
                ],
                "opening_hand": ["CARD_AnvilTemper", "CARD_EmberSlash", "CARD_ClockShield"],
                "enemies": [
                    {
                        "slot": 0,
                        "name": "藤影画皮",
                        "story": "《五行》",
                        "mat": "/Game/RiftTable/Materials/MI_LiaozhaiGhostGreen",
                        "sprite_mi": "/Game/RiftTable/Materials/MI_CHAR_PaintedSkin",
                        "hp": 24,
                        "shield": 0,
                        "atk": 6,
                        "element": "WOOD",
                        "weakness": "METAL",
                        "stagger": 2,
                        "xp": 20,
                        "ore": 0,
                        "initial_statuses": [],
                        "base_pos": (220.0, -30.0, 176.0),
                    }
                ],
                "allow_combo_mult": False,
                "allow_hex_drop": False,
            }
        # T5_SOLO_ENCOUNTER: independent small combat check
        return {
            "title": "新手考核 · 独立除魔 (T5)",
            "hero_hp": 65,
            "deck": [
                "CARD_BronzeArc",
                "CARD_BronzeArc",
                "CARD_ClockShield",
                "CARD_ClockShield",
                "CARD_ClockShield",
                "CARD_AnvilTemper",
                "CARD_EmberSlash",
                "CARD_FrostJar",
            ],
            "opening_hand": None,
            "enemies": [
                {
                    "slot": 0,
                    "name": "画皮恶鬼",
                    "story": "《画皮》",
                    "mat": "/Game/RiftTable/Materials/MI_LiaozhaiGhostGreen",
                    "sprite_mi": "/Game/RiftTable/Materials/MI_CHAR_PaintedSkin",
                    "hp": 26,
                    "shield": 0,
                    "atk": 7,
                    "element": "WOOD",
                    "weakness": "METAL",
                    "stagger": 2,
                    "xp": 25,
                    "ore": 1,
                    "initial_statuses": [],
                    "base_pos": (195.0, -85.0, 178.0),
                },
                {
                    "slot": 1,
                    "name": "阴司纸人童",
                    "story": "《宅妖》",
                    "mat": "/Game/RiftTable/Materials/MI_LiaozhaiPaperPale",
                    "sprite_mi": "/Game/RiftTable/Materials/MI_CHAR_Jiangshi",
                    "hp": 18,
                    "shield": 0,
                    "atk": 5,
                    "element": "METAL",
                    "weakness": "FIRE",
                    "stagger": 2,
                    "xp": 20,
                    "ore": 1,
                    "initial_statuses": [],
                    "base_pos": (380.0, 95.0, 172.0),
                },
            ],
            "allow_combo_mult": False,
            "allow_hex_drop": False,
        }

    def is_action_allowed(
        self,
        action: str,
        *,
        card_def: dict[str, Any] | None = None,
        hand: list[str] | None = None,
        catalog: dict[str, dict[str, Any]] | None = None,
        energy: int = 3,
    ) -> tuple[bool, str]:
        """Enforce non-deadlocking progressive guardrails so mandatory steps aren't accidentally skipped."""
        if not self.is_active:
            return True, ""
        if self.stage == TutorialStage.T0_INTRO:
            if action == "PLAY_CARD" and card_def is not None and int(card_def.get("damage", 0)) > 0:
                self.advance_from_t0()
                return True, ""
            if action == "END_TURN":
                return False, "请先点击高亮的攻击牌完成首次出牌！"
            return True, ""
        if self.stage == TutorialStage.T1_ATTACK:
            if action == "END_TURN" and not self.attacked_in_t1:
                return False, "请先打出一张攻击牌消耗能量攻击纸人！"
            if action == "PLAY_CARD" and card_def is not None and int(card_def.get("damage", 0)) <= 0:
                # Only gently gate if player still has an affordable attack card in hand
                if hand and catalog and any(
                    int(catalog.get(c, {}).get("damage", 0)) > 0 and int(catalog.get(c, {}).get("cost", 99)) <= energy
                    for c in hand
                ):
                    return False, "这一步先点击攻击牌，观察费用扣除与敌人掉血！"
            return True, ""
        if self.stage == TutorialStage.T2_DEFEND:
            if action == "END_TURN" and not self.shielded_in_t2:
                if hand and catalog and any(
                    int(catalog.get(c, {}).get("shield", 0)) > 0 and int(catalog.get(c, {}).get("cost", 99)) <= energy
                    for c in hand
                ):
                    return False, "敌人下回合将攻击 5 点！请先打出【厚土金钟罩】获得护盾！"
            return True, ""
        return True, ""

    def get_ui_visibility(self) -> dict[str, bool]:
        """Hide complex non-essential systems during T0-T4 to prevent cognitive overload."""
        if not self.is_active:
            return {
                "show_combo": True,
                "show_mulligan": True,
                "show_shift_elem": True,
                "show_piles": True,
                "show_relics": True,
                "show_wuxing_tags": True,
                "show_skip_tutorial": False,
            }
        show_wx = self.stage in {TutorialStage.T4_WUXING_SHENG, TutorialStage.T5_SOLO_ENCOUNTER}
        show_piles = self.stage == TutorialStage.T5_SOLO_ENCOUNTER
        return {
            "show_combo": False,
            "show_mulligan": False,
            "show_shift_elem": False,
            "show_piles": show_piles,
            "show_relics": False,
            "show_wuxing_tags": show_wx,
            "show_skip_tutorial": True,
        }

    def get_prompt_banner(self) -> tuple[str, str]:
        """Concise single-focus guidance placed in a non-occluding safe zone."""
        if not self.is_active:
            return "", ""
        if self.last_feedback:
            return f"【新手引导 · {self.stage.value}】", self.last_feedback
        prompts = {
            TutorialStage.T0_INTRO: (
                "【新手引导 1/6 · 初识战场】",
                "你有 3 点能量。点击下方【庚金裂空剑】攻击孤魂纸人（随时可点右上角跳过教程）。",
            ),
            TutorialStage.T1_ATTACK: (
                "【新手引导 2/6 · 第一次攻击】",
                "点击高亮攻击牌打出伤害，观察左上角能量扣除与纸人血量变化。",
            ),
            TutorialStage.T2_DEFEND: (
                "【新手引导 3/6 · 意图与防御】",
                "纸人头顶显示【攻击 5】！先打【厚土金钟罩】叠护盾，再按【空格】结束回合挡下攻击。",
            ),
            TutorialStage.T3_COMBAT_LOOP: (
                "【新手引导 4/6 · 攻防循环】",
                "护盾已挡下攻击！继续攻防配合击败剩余纸人，完成首场战斗。",
            ),
            TutorialStage.T4_WUXING_SHENG: (
                "【新手引导 5/6 · 五行相生】",
                "先打【木系·青木生息诀】挂木印，再打【火系·离火焚天斩】触发「木生火 ×1.65」暴击！",
            ),
            TutorialStage.T5_SOLO_ENCOUNTER: (
                "【新手引导 6/6 · 独立遭遇战】",
                "自由运用攻防、敌人意图与五行相生击败眼前双妖，通关后解锁完整模式！",
            ),
        }
        return prompts.get(self.stage, ("", ""))

    def get_highlighted_card_index(self, hand: list[str], catalog: dict[str, dict[str, Any]], enemies: list[dict[str, Any]]) -> int | None:
        if not self.is_active or not hand:
            return None
        if self.stage in {TutorialStage.T0_INTRO, TutorialStage.T1_ATTACK}:
            return next((i for i, cid in enumerate(hand) if int(catalog.get(cid, {}).get("damage", 0)) > 0), None)
        if self.stage == TutorialStage.T2_DEFEND and not self.shielded_in_t2:
            return next((i for i, cid in enumerate(hand) if int(catalog.get(cid, {}).get("shield", 0)) > 0), None)
        if self.stage == TutorialStage.T4_WUXING_SHENG and not self.sheng_triggered_in_t4:
            has_wood = any("WOOD" in (e.get("statuses") or []) for e in enemies if e.get("hp", 0) > 0)
            if has_wood:
                return next((i for i, cid in enumerate(hand) if catalog.get(cid, {}).get("element") == "FIRE"), None)
            return next((i for i, cid in enumerate(hand) if catalog.get(cid, {}).get("element") == "WOOD"), None)
        return None

    def on_card_resolved(self, ev: dict[str, Any], card_def: dict[str, Any]) -> None:
        if not self.is_active:
            return
        self.last_feedback = ""
        if self.stage == TutorialStage.T0_INTRO:
            self.advance_from_t0()
        if self.stage == TutorialStage.T1_ATTACK and int(card_def.get("damage", 0)) > 0:
            self.attacked_in_t1 = True
            self._mark_stage_done(TutorialStage.T1_ATTACK)
            self.stage = TutorialStage.T2_DEFEND
            self._record("STAGE_ADVANCED", to=self.stage.value, card_id=card_def.get("card_id"))
            self.save_progress()
            return
        if self.stage == TutorialStage.T2_DEFEND and int(card_def.get("shield", 0)) > 0:
            self.shielded_in_t2 = True
            self.last_feedback = "护盾已展开！现在按【空格】或点击右下角【结束回合】承受敌人攻击。"
            self._record("T2_SHIELD_GAINED", hero_shield=ev.get("hero_shield", 0))
            return
        if self.stage == TutorialStage.T4_WUXING_SHENG:
            targets = ev.get("targets") or []
            if any(t.get("reaction_kind") == "SHENG" for t in targets):
                self.sheng_triggered_in_t4 = True
                self.last_feedback = "木生火 ×1.65 触发成功！继续击败藤影画皮进入独立考核。"
                self._record("T4_SHENG_TRIGGERED", card_id=card_def.get("card_id"))
            elif card_def.get("element") == "FIRE" and not self.sheng_triggered_in_t4:
                self.last_feedback = "提示：敌人身上尚未挂【木印】！下回合先打木系牌再打火系牌即可触发 ×1.65。"

    def on_enemy_action(self, ev: dict[str, Any]) -> None:
        if not self.is_active:
            return
        if self.stage == TutorialStage.T2_DEFEND and int(ev.get("shield_absorbed", 0)) > 0:
            self.enemy_blocked_in_t2 = True
            self._mark_stage_done(TutorialStage.T2_DEFEND)
            self.stage = TutorialStage.T3_COMBAT_LOOP
            self.last_feedback = ""
            self._record("STAGE_ADVANCED", to=self.stage.value, shield_absorbed=ev.get("shield_absorbed"))
            self.save_progress()

    def on_encounter_cleared(self) -> str:
        """Advance tutorial on encounter victory. Returns 'NEXT_TUTORIAL_STAGE' or 'TUTORIAL_COMPLETED'."""
        if not self.is_active:
            return "NOT_ACTIVE"
        if self.stage in {
            TutorialStage.T0_INTRO,
            TutorialStage.T1_ATTACK,
            TutorialStage.T2_DEFEND,
            TutorialStage.T3_COMBAT_LOOP,
        }:
            for s in (TutorialStage.T0_INTRO, TutorialStage.T1_ATTACK, TutorialStage.T2_DEFEND, TutorialStage.T3_COMBAT_LOOP):
                self._mark_stage_done(s)
            self.stage = TutorialStage.T4_WUXING_SHENG
            self._reset_stage_transient_flags()
            self._record("STAGE_ADVANCED", to=self.stage.value)
            self.save_progress()
            return "NEXT_TUTORIAL_STAGE"
        if self.stage == TutorialStage.T4_WUXING_SHENG:
            self._mark_stage_done(TutorialStage.T4_WUXING_SHENG)
            self.stage = TutorialStage.T5_SOLO_ENCOUNTER
            self._reset_stage_transient_flags()
            self._record("STAGE_ADVANCED", to=self.stage.value)
            self.save_progress()
            return "NEXT_TUTORIAL_STAGE"
        # T5_SOLO_ENCOUNTER cleared -> Tutorial COMPLETED!
        self._mark_stage_done(TutorialStage.T5_SOLO_ENCOUNTER)
        self.status = TutorialStatus.COMPLETED
        self._reset_stage_transient_flags()
        self._record("TUTORIAL_COMPLETED")
        self.save_progress()
        return "TUTORIAL_COMPLETED"

    def on_hero_defeated(self) -> None:
        if not self.is_active:
            return
        self.stage_defeated = True
        self.last_feedback = "本轮教学战落败：观察敌人攻击意图并合理分配护盾，按 [R] 或点右下角立即重试本阶段！"
        self._record("TUTORIAL_STAGE_DEFEATED")
