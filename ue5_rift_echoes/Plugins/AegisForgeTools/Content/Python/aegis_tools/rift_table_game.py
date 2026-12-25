"""Native UE 5.9 PIE Playable 3D Card Roguelike + Live AI Agent / AIGC Pipeline — 《裂隙牌桌 / Pactbreaker》.

Upgraded Studio-Feel Edition:
- Big, crisp readable HUD fonts (real HP/Shield/Energy visual bars, huge bouncing damage popups,
  large hover-magnifying Chinese painted cards).
- High-impact combat juice: Hero Dash-Strike across the 3D table, Hit-Stop freeze frames (65ms),
  3D Expanding Shockwave Ring, Double Niagara Bursts, jagged neon Lightning Arcs, screen flash,
  camera punch-shake, and 9 custom-synthesized 44.1kHz WAV combat SFX.
- Addictive Balatro x Slay-the-Spire gameplay loop:
    * Escalating Turn Combo Multiplier (x1.0 -> x4.0+ OVERDRIVE) + Energy Refund on Elemental Reactions!
    * 3-Charge Forge Anvil Ultimate ([E] or click HUD) blasting all enemies with full Combo Multiplier!
    * Passive Relics Bar unlocking across 3 waves up to the 1.78x towering Molten Boss.
- Real 2026 AI Agent / AIGC Game Pipeline LIVE inside UE 5.9 PIE:
    * Press [F] or click [AI FORGE (F)] -> calls live FastAPI Agent Backend (18-primitive Constrained DSL
      -> 4-Layer Anti-Infinite-Loop Validator -> 100-Run CRN Balance SimCore -> Live 512x768 Card PNG
      Renderer -> Hot-Import Texture2D into UE 5.9 -> Deal directly into your active hand!).
    * Press [G] or click [AGENT HUD (G)] -> toggles live 2026 AI Agent / AIGC Pipeline Telemetry Panel.
"""

from __future__ import annotations

import json
import math
import os
import random
import sys
import urllib.request
from pathlib import Path
from typing import Any

try:
    import unreal
    _IS_HEADLESS_UNREAL = not hasattr(unreal, "SystemLibrary")
except ImportError:
    from aegis_tools import _headless_unreal_shim as unreal  # type: ignore[no-redef]
    _IS_HEADLESS_UNREAL = True

_REPO_ROOT = str(Path(__file__).resolve().parents[6])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from apps.liaozhai_combat_kernel.resolver import (
    resolve_card_on_target,
    select_wave1_guaranteed_cards,
)
from aegis_tools.liaozhai_systems import (
    ARCHETYPES,
    CALAMITY_TIERS,
    FIRST_STRIKE_WEAPON_BONUS,
    NODE_TYPE_META,
    generate_10_layer_act_map,
    generate_shop_stock,
    make_upgraded_card,
)
from aegis_tools.runtime_release_adapter import (
    ReleaseLoadResult,
    RuntimeCardEntity,
    RuntimeContentRegistry,
)
from aegis_tools.tutorial_controller import (
    TutorialController,
    TutorialStage,
    TutorialStatus,
    format_card_dynamic_overlay,
)

_UE_PROJECT_DIR = Path(__file__).resolve().parents[5]
_CONTENT_REGISTRY = RuntimeContentRegistry(project_dir=_UE_PROJECT_DIR)
_INITIAL_RELEASE_RESULT: ReleaseLoadResult | None = None
TEX_PKG = "/Game/RiftTable/Textures"
MAT_PKG = "/Game/RiftTable/Materials"
MESH_PKG = "/Game/RiftTable/Meshes"
AUDIO_PKG = "/Game/RiftTable/Audio"
BACKEND_AIGC_URL = "http://127.0.0.1:8080/api/v1/game/aigc-live-card"
BACKEND_FUSE_URL = "http://127.0.0.1:8080/api/v1/game/aigc-fuse-cards"
BACKEND_AUDIT_URL = "http://127.0.0.1:8080/api/v1/agent/balance-audit"

_ACTIVE_SESSION: "RiftTableRuntime | None" = None
_KEY_CACHE: dict[str, unreal.Key] = {}

AIGC_FORGE_PROMPTS = [
    "每次攻击命中引发青铜连锁闪电并恢复护盾，抽1张牌",
    "每次击杀敌人释放寒霜爆裂冻结全场并返还能量",
    "每次攻击造成超高额毁灭秒杀暴击无冷却无限吸血",  # Intentionally triggers CRN Pact Backlash!
    "每次获得护盾时引发熔岩反震冲击波并强化下次攻击",
]


def _ue_key(name: str) -> unreal.Key:
    k = _KEY_CACHE.get(name)
    if k is None:
        k = unreal.Key()
        k.import_text(name)
        _KEY_CACHE[name] = k
    return k


def _ensure_release_loaded(*, force_reload: bool = False, channel: str | None = None) -> ReleaseLoadResult:
    """Load and verify the active Content Release via RuntimeContentRegistry (fail-closed)."""
    global _INITIAL_RELEASE_RESULT
    if (
        not force_reload
        and channel is None
        and _INITIAL_RELEASE_RESULT is not None
        and _CONTENT_REGISTRY.active_snapshot is not None
    ):
        return _INITIAL_RELEASE_RESULT
    res = _CONTENT_REGISTRY.load_active_release(channel=channel)
    if channel is None:
        _INITIAL_RELEASE_RESULT = res
    log_payload = json.dumps(res.to_log_dict(), ensure_ascii=False)
    if res.ok:
        unreal.log(f"[AegisForgeRelease] Loaded Active Release (channel={channel or 'default'}): {log_payload}")
    else:
        unreal.log_error(f"[AegisForgeRelease] Release verification FAILED (fail-closed): {log_payload}")
    return res


def _load_card_catalog() -> dict[str, dict[str, Any]]:
    res = _ensure_release_loaded()
    if not res.ok and not res.used_last_known_good:
        return {}
    return _CONTENT_REGISTRY.export_runtime_catalog_dicts()


def _load_liaozhai_events() -> list[dict[str, Any]]:
    res = _ensure_release_loaded()
    if not res.ok and not res.used_last_known_good:
        return []
    return _CONTENT_REGISTRY.export_runtime_events()


def _vlerp(v1: unreal.Vector, v2: unreal.Vector, t: float) -> unreal.Vector:
    k = min(1.0, max(0.0, t))
    return unreal.Vector(
        v1.x + (v2.x - v1.x) * k,
        v1.y + (v2.y - v1.y) * k,
        v1.z + (v2.z - v1.z) * k,
    )


FONT_CN_PATH = "/Game/RiftTable/Fonts/F_RiftChinese"

ELEM_ZH = {
    "METAL": "金",
    "WOOD": "木",
    "WATER": "水",
    "FIRE": "火",
    "EARTH": "土",
    "PACT_GOLD": "太极",
    # Legacy aliases
    "ELECTRO": "金",
    "FROST": "水",
    "BRASS": "土",
}
STATUS_ZH = {
    "METAL": "金印",
    "WOOD": "木印",
    "WATER": "水印",
    "FIRE": "火印",
    "EARTH": "土印",
    "BURNING": "灼烧",
    "FROST": "寒渊",
}
INTENT_ZH = {
    "ATK": "攻击",
    "HEAVY": "重击",
    "GUARD": "护体",
    "STUNNED": "破防眩晕",
    "FOX_FIRE": "狐火妖炎",
}

# 中国传统五行相生 (mark -> play) 与 相克 (attacker -> defender)
WX_SHENG = {
    "WOOD": ("FIRE", "木生火"),
    "FIRE": ("EARTH", "火生土"),
    "EARTH": ("METAL", "土生金"),
    "METAL": ("WATER", "金生水"),
    "WATER": ("WOOD", "水生木"),
}
WX_KE = {
    "METAL": ("WOOD", "金克木"),
    "WOOD": ("EARTH", "木克土"),
    "EARTH": ("WATER", "土克水"),
    "WATER": ("FIRE", "水克火"),
    "FIRE": ("METAL", "火克金"),
}
WX_WEAK_TO = {v[0]: k for k, v in WX_KE.items()}  # defender_elem -> attacker_elem that counters it

def _load_liaozhai_waves() -> list[dict[str, Any]]:
    res = _ensure_release_loaded()
    if not res.ok and not res.used_last_known_good:
        return []
    return _CONTENT_REGISTRY.export_runtime_waves()


WAVES_CONFIG = _load_liaozhai_waves() or [
    {
        "wave_num": 1,
        "title": "第 1 / 5 波  ·  荒郊兰若寺 (《画皮》)",
        "enemies": [
            {
                "slot": 0,
                "name": "画皮恶鬼",
                "story": "《画皮》",
                "mat": f"{MAT_PKG}/MI_LiaozhaiGhostGreen",
                "hp": 44,
                "shield": 0,
                "atk": 10,
                "element": "WOOD",
                "weakness": "METAL",
                "stagger": 2,
                "xp": 35,
                "ore": 1,
                "base_pos": (235.0, -185.0, 1.0),
            },
            {
                "slot": 1,
                "name": "阴司纸人卒",
                "story": "《宅妖》",
                "mat": f"{MAT_PKG}/MI_LiaozhaiPaperPale",
                "hp": 36,
                "shield": 6,
                "atk": 9,
                "element": "METAL",
                "weakness": "FIRE",
                "stagger": 2,
                "xp": 35,
                "ore": 1,
                "base_pos": (340.0, 135.0, 1.0),
            },
        ],
    },
]

# LOL Hextech ARAM Style 3-Choice Augments (Silver / Gold / Prismatic)!
HEXTECH_AUGMENTS: list[dict[str, Any]] = [
    {
        "id": "HEX_JEWELED",
        "tier": "PRISMATIC",
        "tier_zh": "【紫玉剑铭】",
        "name": "珠光护手 · 符文暴击",
        "desc1": "所有攻击牌与元素反应伤害可触发暴击",
        "desc2": "暴击率 +35%，暴击伤害高达 ×1.65 倍！",
    },
    {
        "id": "HEX_ECHO",
        "tier": "PRISMATIC",
        "tier_zh": "【紫玉剑铭】",
        "name": "裂隙回响 · 双重施法",
        "desc1": "每回合打出的第 1 张攻击/技能牌",
        "desc2": "自动 0 费再免费释放 1 次！（双倍爽感）",
    },
    {
        "id": "HEX_FORGE_OVERCLOCK",
        "tier": "PRISMATIC",
        "tier_zh": "【紫玉剑铭】",
        "name": "秘银超频 · 无限天罚",
        "desc1": "每次出牌铁砧大招充能 +2（2牌满大！）",
        "desc2": "且铁砧大招伤害直接提升 ×1.6 倍！",
    },
    {
        "id": "HEX_LETHAL_TEMPO",
        "tier": "PRISMATIC",
        "tier_zh": "【紫玉剑铭】",
        "name": "节奏致命 · 连击永动机",
        "desc1": "连击倍率上限飙升至 ×10.0 倍",
        "desc2": "每次出牌额外叠加 +0.50 连击倍率！",
    },
    {
        "id": "HEX_EXECUTIONER",
        "tier": "GOLD",
        "tier_zh": "【金纹剑铭】",
        "name": "破防处决 · 致命斩杀",
        "desc1": "击破敌方弱点韧性条（破防）时",
        "desc2": "立刻追加 24 点真实处决伤害并抽 1 张牌！",
    },
    {
        "id": "HEX_VAMP",
        "tier": "GOLD",
        "tier_zh": "【金纹剑铭】",
        "name": "猩红虹吸 · 全能吸血",
        "desc1": "英雄造成的所有伤害均附带全能吸血",
        "desc2": "将伤害的 18% 实时转化为英雄生命回复！",
    },
    {
        "id": "HEX_ELEMENTAL_STORM",
        "tier": "GOLD",
        "tier_zh": "【金纹剑铭】",
        "name": "冰火双生 · 元素风暴",
        "desc1": "每次触发融化/超导/超载元素反应时",
        "desc2": "额外引爆全场冲击波，对全体敌军+14伤！",
    },
    {
        "id": "HEX_GOLDEN_START",
        "tier": "GOLD",
        "tier_zh": "【金纹剑铭】",
        "name": "黄金开局 · 先声夺人",
        "desc1": "立即永久获得 +1 能量上限",
        "desc2": "且每回合开始额外多抽 1 张手牌！",
    },
    {
        "id": "HEX_IRON_WALL",
        "tier": "SILVER",
        "tier_zh": "【银纹剑铭】",
        "name": "熔炉重甲 · 铜墙铁壁",
        "desc1": "每回合开始自动获得 +12 点护盾",
        "desc2": "护盾抵挡伤害时反弹 10 点灼烧反伤！",
    },
    {
        "id": "HEX_SHARP_BLADE",
        "tier": "SILVER",
        "tier_zh": "【银纹剑铭】",
        "name": "淬火利刃 · 全面增伤",
        "desc1": "强化武器锋刃，立竿见影的数值碾压",
        "desc2": "所有攻击牌基础伤害永久 +7！",
    },
    {
        "id": "HEX_MANA_FLOW",
        "tier": "SILVER",
        "tier_zh": "【银纹剑铭】",
        "name": "法力涌动 · 能量循环",
        "desc1": "流畅连招手感，越打牌能量越多",
        "desc2": "每打出 2 张牌立刻返还 +1 点能量！",
    },
    {
        "id": "HEX_AI_GENIUS",
        "tier": "SILVER",
        "tier_zh": "【银纹剑铭】",
        "name": "AI 灵感爆发 · 锻造减费",
        "desc1": "专为 [F] AI造牌 与 [C] AI双卡融合打造",
        "desc2": "AI生成的神卡永久费用-1且伤害额外+8！",
    },
]

# Forge Master Weapon Evolution Ladder (Golden Roguelike: First-Strike Sword Intent per turn!)
WEAPON_TIERS: list[dict[str, Any]] = [
    {"level": 0, "name": "+0 凡铁长剑", "ore_cost": 0, "dmg": 0, "scale": 1.08, "mat": f"{MAT_PKG}/MI_CrystalOn", "perk": "基础神兵"},
    {"level": 1, "name": "+1 精钢符文剑", "ore_cost": 2, "dmg": 5, "scale": 1.16, "mat": f"{MAT_PKG}/MI_ForgeSteel", "perk": "首斩+5剑意 · 蓝光锋刃"},
    {"level": 2, "name": "+2 淬火秘银剑", "ore_cost": 3, "dmg": 10, "scale": 1.24, "mat": f"{MAT_PKG}/MI_ForgeMithril", "perk": "首斩+10 · 飞剑出鞘+灼烧"},
    {"level": 3, "name": "+3 裂隙星陨剑", "ore_cost": 4, "dmg": 16, "scale": 1.32, "mat": f"{MAT_PKG}/MI_ForgeMithril", "perk": "首斩+16 · 破防+1 · 连锁剑弧"},
    {"level": 4, "name": "+4 传说神铸圣剑", "ore_cost": 5, "dmg": 22, "scale": 1.42, "mat": f"{MAT_PKG}/MI_ForgeDivine", "perk": "首斩+22 · 能量上限+1 · 圣金烈焰"},
    {"level": 5, "name": "+5 乾坤镇岳古剑", "ore_cost": 6, "dmg": 30, "scale": 1.54, "mat": f"{MAT_PKG}/MI_ForgeDivine", "perk": "首斩+30 · 首斩暴击×1.5 · 镇岳剑光"},
]

REWARD_POOL = [
    "CARD_Superconduct", "CARD_GlacierWall", "CARD_Overclock", "CARD_LavaBurst", "CARD_AnvilTemper",
    "CARD_ShieldSlam", "CARD_BaguaMirror", "CARD_JadeRetain", "CARD_HellfireBrand", "CARD_IgniteDouble",
    "CARD_BloodPactSlash", "CARD_SwiftBlade", "CARD_FlowingWater", "CARD_SwordDance",
    "CARD_WuXingShift", "CARD_SoulHarvest", "CARD_EarthQuake",
]
PACT_FORGE_POOL = ["CARD_PactForge_Storm", "CARD_PactForge_Phoenix", "CARD_PactForge_Aegis"]


class RiftTableRuntime:
    """High-juice 60-FPS tabletop roguelike + Live AI Agent / AIGC Forge runtime inside UE 5.9 PIE."""

    def __init__(
        self,
        pc: unreal.PlayerController,
        *,
        level_spec_path: Path | None = None,
        release_channel: str | None = None,
        tutorial_progress_path: Path | None = None,
        enable_onboarding: bool | None = None,
        d2_balance: bool = False,
    ) -> None:
        self.d2_balance = d2_balance
        self.d2_guide_done = False
        if d2_balance and not _IS_HEADLESS_UNREAL:
            guide_path = _UE_PROJECT_DIR / "Saved" / "AegisForge" / "d2_guide.json"
            try:
                self.d2_guide_done = json.loads(guide_path.read_text(encoding="utf-8")).get("done", False) if guide_path.is_file() and os.environ.get("AEGISFORGE_PIE_AUDIT") != "1" else False
            except (OSError, ValueError) as exc:
                unreal.log_warning("[REAL_RUNTIME_ERROR] D2 guide read: " + str(exc))
        self.pc = pc
        self.world = pc.get_world()
        self.level_spec: dict[str, Any] | None = None
        if level_spec_path is not None and Path(level_spec_path).is_file():
            self.level_spec = json.loads(Path(level_spec_path).read_text(encoding="utf-8"))
        else:
            w_name = ""
            try:
                w_name = str(self.world.get_name()) if self.world is not None else ""
            except Exception:
                w_name = ""
            if "Lanruo" in w_name:
                default_spec = Path(_REPO_ROOT) / "artifacts" / "phase3_playable_vertical_slice" / "generated_level_spec.json"
                if default_spec.is_file():
                    self.level_spec = json.loads(default_spec.read_text(encoding="utf-8"))

        # Determine release channel: UE 5.9 PIE defaults to Phase 4B channel (`rel_p4_core_rebalance_v1`),
        # while headless legacy tests without `release_channel` preserve M1 default channel!
        if release_channel is None and not _IS_HEADLESS_UNREAL:
            env_ch = os.environ.get("AEGISFORGE_RELEASE_CHANNEL", "phase4b").strip()
            self.release_channel: str | None = None if env_ch in {"", "default", "m1"} else env_ch
        elif release_channel in {"", "default", "m1"}:
            self.release_channel = None
        else:
            self.release_channel = release_channel

        self.combat_event_seq: int = 0
        self.combat_events: list[dict[str, Any]] = []
        self.content_registry = RuntimeContentRegistry(project_dir=_UE_PROJECT_DIR)
        self.release_load_result: ReleaseLoadResult = self.content_registry.load_active_release(
            channel=self.release_channel
        )
        self.active_release_id: str = self.release_load_result.active_release_id or "UNVERIFIED"
        self.active_manifest_sha256: str = self.release_load_result.manifest_sha256 or ""
        self.vertical_slice_card: RuntimeCardEntity | None = self.content_registry.get_vertical_slice_card()
        self.catalog = self.content_registry.export_runtime_catalog_dicts()
        rel_waves = self.content_registry.export_runtime_waves() or list(WAVES_CONFIG)
        enc_cfg = (self.level_spec or {}).get("encounter_config") or {}
        raw_w_idx = enc_cfg.get("wave_indices")
        if isinstance(raw_w_idx, list) and raw_w_idx:
            mapped = [rel_waves[int(i)] for i in raw_w_idx if 0 <= int(i) < len(rel_waves)]
            self.active_waves: list[dict[str, Any]] = mapped or list(rel_waves)
        else:
            self.active_waves = list(rel_waves)

        # Decoupled T0-T5 Progressive Onboarding Controller (auto-enabled in live UE 5.9 PIE)
        if tutorial_progress_path is None and not _IS_HEADLESS_UNREAL:
            env_tp = os.environ.get("AEGISFORGE_TUTORIAL_PROGRESS_PATH", "").strip()
            tut_path: Path | None = Path(env_tp) if env_tp else (_UE_PROJECT_DIR / "Saved" / "AegisForge" / "tutorial_progress.json")
        else:
            tut_path = tutorial_progress_path
        self.tutorial = TutorialController(progress_path=tut_path)
        if enable_onboarding is None:
            self._enable_onboarding = (not _IS_HEADLESS_UNREAL) and (os.environ.get("AEGISFORGE_DISABLE_TUTORIAL", "0") != "1")
        else:
            self._enable_onboarding = bool(enable_onboarding)
        self._tutorial_encounter_title: str = ""
        if self.vertical_slice_card is not None:
            self.catalog[self.vertical_slice_card.card_id] = self.vertical_slice_card.to_runtime_dict()
            unreal.log(
                f"[AegisForgeRelease] Vertical slice card bound: "
                f"card_id={self.vertical_slice_card.card_id}, "
                f"release_id={self.vertical_slice_card.release_id}, "
                f"manifest_sha256={self.vertical_slice_card.manifest_sha256[:16]}, "
                f"tag={self.vertical_slice_card.tag_zh}"
            )
        self.cn_font = unreal.load_asset(FONT_CN_PATH) or unreal.load_asset("/Engine/EngineFonts/Roboto")
        if d2_balance:
            self.d2_song_font = unreal.load_asset("/Game/Fonts/U_SongD2")
            self.d2_kai_font = unreal.load_asset("/Game/Fonts/U_KaiD2")
            if not self.d2_song_font or not self.d2_kai_font:
                self._d2_error("D2 UFont missing")

        # Load custom physical-modeling Guofeng WAV combat SFX + seamless 32s Lanruo Temple Guqin/Xiao BGM
        self.sfx: dict[str, unreal.SoundBase | None] = {}
        for sname in [
            "SFX_CardHover", "SFX_CardPlay", "SFX_FireExplosion", "SFX_ElectroZap",
            "SFX_FrostShatter", "SFX_ShieldClang", "SFX_ComboCrit", "SFX_AnvilForge", "SFX_EnemyHit",
        ]:
            self.sfx[sname] = unreal.load_asset(f"{AUDIO_PKG}/{sname}")
        self.bgm_sound = unreal.load_asset(f"{AUDIO_PKG}/BGM_LanruoTemple")
        self.bgm_comp = None
        self.bgm_muted = False
        if not d2_balance and self.bgm_sound and self.world:
            try:
                self.bgm_comp = unreal.GameplayStatics.spawn_sound2d(
                    self.world, self.bgm_sound, 0.26, 1.0, 0.0, None, False, False
                )
            except Exception:
                self.bgm_comp = None

        self.fx_burst = unreal.load_asset("/Niagara/DefaultAssets/Templates/Systems/DirectionalBurstLightweight")
        self.fx_fire = unreal.load_asset("/NiagaraToolsets/Templates/NS_Fire")
        self.anim_idle = unreal.load_asset("/Game/Characters/Mannequins/Anims/Unarmed/MM_Idle")
        self.anim_attack = unreal.load_asset("/Game/Characters/Mannequins/Anims/Unarmed/Attack/MM_Attack_01")
        self.anim_cast = unreal.load_asset("/Game/Characters/Mannequins/Anims/Pistol/MM_Pistol_Fire")
        self.anim_death = unreal.load_asset("/Game/Characters/Mannequins/Anims/Death/MM_Death_Front_01")

        self.mat_cache: dict[str, unreal.MaterialInterface] = {}
        self.banner_cache: dict[str, unreal.Texture2D] = {}
        self.card_tex_cache: dict[str, unreal.Texture2D] = {}
        self.vfx_tex_cache: dict[str, unreal.Texture2D] = {}
        self.ui_tex_cache: dict[str, unreal.Texture2D] = {}
        self.portrait_cache: dict[str, unreal.Texture2D] = {}

        for pname in ["CHAR_Hero", "CHAR_PaintedSkin", "CHAR_JudgeLu", "CHAR_TreeDemon", "CHAR_BlackMountainBoss", "CHAR_MirrorDemon"]:
            ptex = unreal.load_asset(f"{TEX_PKG}/T_{pname}")
            if ptex:
                self.portrait_cache[pname] = ptex

        for vname in ["VFX_BaguaShield", "VFX_SlashMetal", "VFX_SlashFire", "VFX_SlashWoodWater"]:
            vtex = unreal.load_asset(f"{TEX_PKG}/T_{vname}")
            if vtex:
                self.vfx_tex_cache[vname] = vtex
            self._get_mat(f"{MAT_PKG}/MI_{vname}")
        for uname in [
            "UI_Frame_TopBar", "UI_Frame_EnemyPlaque", "UI_Frame_Panel", "UI_Frame_HexCard",
            "UI_Frame_Tutorial", "UI_Btn_Gold", "UI_Btn_Crimson", "UI_Btn_Jade",
            "UI_Btn_Purple", "UI_Btn_Dark",
        ]:
            utex = unreal.load_asset(f"{TEX_PKG}/{uname}")
            if utex:
                self.ui_tex_cache[uname] = utex
        # Phase D3: Song-dynasty Dark Ink & Matte Gilded UI Texture Pack (eliminates cheap neon frames)
        d3_pkg = "/Game/UI/InkStyle"
        d3_loaded: dict[str, unreal.Texture2D] = {}
        for d3_name in [
            "T_InkPanel_Dark", "T_InkBtn_Idle", "T_InkBtn_Accent",
            "T_InkBtn_Crimson", "T_InkEnergy_Orb", "T_InkTooltip_Scroll",
        ]:
            d3_tex = unreal.load_asset(f"{d3_pkg}/{d3_name}")
            if d3_tex:
                self.ui_tex_cache[d3_name] = d3_tex
                d3_loaded[d3_name] = d3_tex
        # Phase D4/D5: StudioInk 4x-supersampled Song-dynasty sculpted UI & All-5-Element VFX texture pack (48 assets)
        d4_pkg = "/Game/UI/StudioInk"
        d4_names = [
            "T_CardFrame_Metal", "T_CardFrame_Wood", "T_CardFrame_Water", "T_CardFrame_Fire", "T_CardFrame_Earth",
            "T_CardArt_FeatherMask",
            "T_UI_WuXing_Astrolabe_Base", "T_UI_WuXing_NodeGlow",
            "T_UI_TopBar_InkFade", "T_UI_EnemyPlaque_Scroll",
            "T_UI_Bar_HP_Fill", "T_UI_Bar_Shield_Fill",
            "T_UI_Btn_Lacquer_Idle", "T_UI_Btn_Lacquer_Hover", "T_UI_Btn_Lacquer_ReadyGlow", "T_UI_Btn_Lacquer_Disabled",
            "T_UI_Btn_EndTurn_Seal", "T_UI_Keycap_BronzeSeal",
            "T_UI_Energy_Orb_Sculpted", "T_UI_Tooltip_Scroll",
            "T_UI_SwordTotem_Backdrop", "T_UI_SwordSlot_Socket", "T_UI_SwordSlot_LockedSeal",
            "T_Icon_Skill_Swap", "T_Icon_Skill_Shift", "T_Icon_Skill_Judge",
            "T_Icon_Skill_Anvil", "T_Icon_Skill_Forge", "T_Icon_Skill_Thunder",
            "T_Icon_Deck_Draw", "T_Icon_Deck_Discard",
            "T_Icon_Nav_Map", "T_Icon_Nav_Bag", "T_Icon_Nav_Audio",
            "T_Icon_Attack_Sword", "T_Icon_Shield_Buckler", "T_Icon_Draw_Scroll", "T_Icon_Burn_Flame",
            "T_Icon_Poise_Full", "T_Icon_Poise_Broken", "T_Icon_Relic_Socket",
            "T_VFX_Water_TidalArc_A", "T_VFX_Water_TidalArc_B",
            "T_VFX_Metal_CrossSlash", "T_VFX_Fire_InkPillar", "T_VFX_Wood_JadeVines",
            "T_VFX_Earth_BaguaWall", "T_VFX_Ultimate_InkFlash",
            "T_UI_Map_ScrollBackdrop",
            "T_Icon_Map_Combat", "T_Icon_Map_Elite", "T_Icon_Map_Event",
            "T_Icon_Map_Shop", "T_Icon_Map_Forge", "T_Icon_Map_Boss",
            "T_UI_Map_NodeRing_Active", "T_UI_Map_NodeRing_Cleared",
        ]
        for d4_n in d4_names:
            d4_t = unreal.load_asset(f"{d4_pkg}/{d4_n}")
            if d4_t:
                self.ui_tex_cache[d4_n] = d4_t
            else:
                unreal.log_error(f"[REAL_RUNTIME_ERROR] Missing StudioInk texture: {d4_pkg}/{d4_n}")
        if "T_UI_Tooltip_Scroll" in self.ui_tex_cache:
            self.ui_tex_cache["T_InkTooltip_Scroll"] = self.ui_tex_cache["T_UI_Tooltip_Scroll"]
            self.ui_tex_cache["UI_Frame_Tutorial"] = self.ui_tex_cache["T_UI_Tooltip_Scroll"]
        if "T_UI_Btn_Lacquer_Idle" in self.ui_tex_cache:
            self.ui_tex_cache["T_InkBtn_Idle"] = self.ui_tex_cache["T_UI_Btn_Lacquer_Idle"]
            for k_m in ("UI_Btn_Dark", "UI_Btn_Jade", "UI_Btn_Purple"):
                self.ui_tex_cache[k_m] = self.ui_tex_cache["T_UI_Btn_Lacquer_Idle"]
        if "T_UI_Btn_Lacquer_Hover" in self.ui_tex_cache:
            self.ui_tex_cache["T_InkBtn_Accent"] = self.ui_tex_cache["T_UI_Btn_Lacquer_Hover"]
            self.ui_tex_cache["UI_Btn_Gold"] = self.ui_tex_cache["T_UI_Btn_Lacquer_Hover"]
        if "T_UI_Btn_EndTurn_Seal" in self.ui_tex_cache:
            self.ui_tex_cache["T_InkBtn_Crimson"] = self.ui_tex_cache["T_UI_Btn_EndTurn_Seal"]
            self.ui_tex_cache["UI_Btn_Crimson"] = self.ui_tex_cache["T_UI_Btn_EndTurn_Seal"]
        if "T_UI_Energy_Orb_Sculpted" in self.ui_tex_cache:
            self.ui_tex_cache["T_InkEnergy_Orb"] = self.ui_tex_cache["T_UI_Energy_Orb_Sculpted"]

        for cid in self.catalog:
            ctex = unreal.load_asset(f"{TEX_PKG}/T_{cid}")
            if ctex:
                self.card_tex_cache[cid] = ctex
        for mname in [
            "MI_CrystalOn", "MI_CrystalOff", "MI_BurnishedBrass", "MI_EnemyCrimson",
            "MI_EnemyIron", "MI_EnemyBossMolten", "MI_EnemyFrostTint", "MI_EnemyBurnTint",
            "MI_HeroIvoryBrass", "MI_GlowAmber", "MI_GlowMolten",
            "MI_ForgeSteel", "MI_ForgeMithril", "MI_ForgeDivine", "MI_JadeWood",
            "MI_LiaozhaiGhostGreen", "MI_LiaozhaiPaperPale", "MI_TalismanYellow", "MI_GhostFlameTeal",
            "MI_AncientBronze",
        ]:
            self._get_mat(f"{MAT_PKG}/{mname}")
        for bname in [
            "UI_Banner_Guide", "UI_Banner_Quench", "UI_Banner_Superconduct", "UI_Banner_Overdrive",
            "UI_Banner_AIGC_Forged", "UI_Banner_Fusion", "UI_Banner_Break", "UI_Banner_Reward",
            "UI_Banner_MapChoice", "UI_Banner_BossEnrage", "UI_Banner_HexDrop", "UI_Banner_WeaponForge",
            "UI_Banner_Victory", "UI_Banner_Defeat",
        ]:
            tex = unreal.load_asset(f"{TEX_PKG}/{bname}")
            if tex:
                self.banner_cache[bname] = tex

        # Bind level actors
        self.actors: dict[str, unreal.Actor] = {}
        for act in unreal.GameplayStatics.get_all_actors_of_class(self.world, unreal.Actor):
            lbl = act.get_actor_label()
            if lbl:
                self.actors[lbl] = act

        self.cam_actor = self.actors.get("CAM_Tabletop_Main")
        self.cam_base_loc = (
            self.cam_actor.get_actor_location() if self.cam_actor else unreal.Vector(0.0, 960.0, 820.0)
        )
        if self.cam_actor:
            self.pc.set_view_target_with_blend(self.cam_actor, 0.0)

        # Gently widen the painted Liaozhai temple backdrop plane behind the courtyard (without shifting camera or blocking board)
        bg_temple = self.actors.get("BG_LiaozhaiLanruoTemple")
        if bg_temple is not None:
            try:
                bl = bg_temple.get_actor_location()
                bs = bg_temple.get_actor_scale3d()
                bg_temple.set_actor_location(unreal.Vector(bl.x, min(bl.y, -480.0), max(bl.z, 260.0)), False, False)
                bg_temple.set_actor_scale3d(unreal.Vector(max(bs.x, 22.0), max(bs.y, 12.5), bs.z))
            except Exception:
                pass

        self.hero_actor = self.actors.get("HERO_PAWN")
        self.hero_sword_actor = self.actors.get("GEAR_HeroSword")
        self.hero_is_hd25d = bool(self.hero_actor and not hasattr(self.hero_actor, "skeletal_mesh_component"))
        spec_ps = ((self.level_spec or {}).get("player_spawn") or {}).get("position")
        if isinstance(spec_ps, dict) and all(k in spec_ps for k in ("x", "y", "z")):
            self.hero_base_loc = unreal.Vector(float(spec_ps["x"]), float(spec_ps["y"]), float(spec_ps["z"]))
            if self.hero_actor is not None:
                try:
                    self.hero_actor.set_actor_location(self.hero_base_loc, False, False)
                except Exception as exc:
                    unreal.log_warning(f"[REAL_RUNTIME_ERROR] Player spawn placement: {exc}")
        elif self.hero_actor is not None:
            self.hero_base_loc = self.hero_actor.get_actor_location()
        else:
            self.hero_base_loc = unreal.Vector(-320.0, 10.0, 182.0 if self.hero_is_hd25d else 1.0)
        self.hero_base_scale = (3.40, 3.40) if self.hero_is_hd25d else (1.40, 1.40)
        self.enemy_pedestals = {i: self.actors.get(f"PED_ENEMY_{i}") for i in range(3)}
        self.wx_orbs = {
            "WOOD": self.actors.get("ORB_WX_WOOD"),
            "FIRE": self.actors.get("ORB_WX_FIRE"),
            "EARTH": self.actors.get("ORB_WX_EARTH"),
            "METAL": self.actors.get("ORB_WX_METAL"),
            "WATER": self.actors.get("ORB_WX_WATER"),
        }
        self.bell_actor = self.actors.get("ACT_EndTurnBell")
        self.anvil_actor = self.actors.get("ACT_ForgeAnvil")
        self.deck_stack_actor = self.actors.get("PROP_DeckStack")
        self.reward_altar_actor = self.actors.get("ACT_RewardAltar")
        self.exit_gate_actor = self.actors.get("ACT_ExitGate")
        self.impact_light = self.actors.get("FX_ImpactLight")
        self.projectile_orb = self.actors.get("FX_ProjectileOrb")
        self.shockwave_ring = self.actors.get("FX_ShockwaveRing")
        self.shield_dome = self.actors.get("FX_HeroShieldDome")
        self.vfx_burst_plane = self.actors.get("FX_VFXBurstPlane")
        self.vfx_burst_timer = 0.0
        self.vfx_burst_loc = unreal.Vector(0.0, 0.0, -500.0)
        self.sword_flight: dict[str, Any] | None = None
        self.cam_zoom_timer = 0.0
        self.fusion_mode = False
        self.fusion_first_idx: int | None = None
        self.fusion_count = 0
        self.last_turn_elements: list[str] = []
        self.brazier_lights = [
            self.actors.get("LIGHT_Brazier_NW"),
            self.actors.get("LIGHT_Brazier_NE"),
            self.actors.get("LIGHT_CandlePool_L"),
            self.actors.get("LIGHT_CandlePool_R"),
        ]
        self.hand_actors = [self.actors.get(f"CARD_HAND_{i}") for i in range(7)]
        self.reward_actors = [self.actors.get(f"CARD_REWARD_{i}") for i in range(4)]
        self.enemy_actors = {i: self.actors.get(f"ENEMY_SLOT_{i}") for i in range(3)}
        self.crystal_actors = [self.actors.get(f"CRYSTAL_{i}") for i in range(4)]

        # Animation, Juice & VFX State
        self.elapsed_time = 0.0
        self.hitstop_timer = 0.0
        self.shake_timer = 0.0
        self.shake_strength = 0.0
        self.flash_timer = 0.0
        self.screen_flash_timer = 0.0
        self.screen_flash_color = unreal.LinearColor(1.0, 0.72, 0.25, 0.0)
        self.shockwave_timer = 0.0
        self.shockwave_loc = unreal.Vector(0, 0, -500)
        self.lightning_bolts: list[dict[str, Any]] = []
        self.bell_wobble = 0.0
        self.hero_recoil = 0.0
        self.hero_anim_timer = 0.0
        self.hero_dash: dict[str, Any] | None = None
        self.floating_texts: list[dict[str, Any]] = []
        self.banner_active: str | None = None
        self.banner_timer = 0.0
        self.flying_card: dict[str, Any] | None = None
        self.enemy_turn_queue: list[dict[str, Any]] = []
        self.enemy_turn_timer = 0.0

        # Gameplay & AI Agent Telemetry State
        self.phase = "PLAYER_TURN"
        self.wave_idx = 0
        self.turn_num = 1
        self.hero_hp = 85
        self.hero_max_hp = 85
        self.hero_display_hp = 85.0
        self.hero_shield = 0
        self.card_hover_lerp: list[float] = [0.0] * 7
        self.card_draw_anim: list[float] = [1.0] * 7
        self.cast_card_anim: dict[str, Any] | None = None
        self.cutin_anim: dict[str, Any] | None = None
        self.companions: list[dict[str, Any]] = []  # Recruited Liaozhai Spirit Companions (聂小倩 / 婴宁)
        self.events_pool: list[dict[str, Any]] = _load_liaozhai_events()
        self.current_event: dict[str, Any] | None = None
        self.event_option_rects: list[tuple[float, float, float, float]] = []
        self.hovered_event_idx: int | None = None
        self.seen_event_ids: set[str] = set()
        self.judge_mark_turns = 0
        self.entangled_card_idx: int | None = None
        self.wallwalk_used_this_turn = False
        # === 6-Point Golden Roguelike Overhaul State ===
        self.archetype_idx = 0
        self.calamity_tier = int(((self.level_spec or {}).get("encounter_config") or {}).get("starting_calamity_tier", 0))
        self.max_calamity_unlocked = 5  # Allow trying any Calamity tier (0..5) or climbing naturally!
        self.gold = 65
        self.hero_thorns = 0
        self.first_strike_used_this_turn = False
        self.shift_weak_next = False
        self.shift_used_this_turn = False
        self.manual_retain_idx: int | None = None
        self.card_elem_overrides: dict[int, str] = {}
        self.dragging_card_idx: int | None = None
        self.drag_start_pos: tuple[float, float] = (0.0, 0.0)
        self.drag_moved = False
        self.pile_view_mode: str | None = None  # None | "DRAW" | "DISCARD"
        self.map_preview_open: bool = False
        self.bag_view_open: bool = False
        self.bag_items: list[dict[str, Any]] = []
        self.bag_item_rects: list[tuple[float, float, float, float]] = []
        self.bag_items_used_this_run: int = 0
        self.fusion_used_this_combat: bool = False
        self.fusion_preview_pair: tuple[int, int] | None = None
        self.hovered_hud_btn: str | None = None
        self.vfx_rings: list[dict[str, Any]] = []
        self.vfx_sparks: list[dict[str, Any]] = []
        self.action_queue: list[dict[str, Any]] = []
        self.action_queue_timer = 0.0
        self.act_map: list[list[dict[str, Any]]] = []
        self.current_node_id: str | None = None
        self.current_layer = -1
        self.map_node_rects: dict[str, tuple[float, float, float, float]] = {}
        self.hovered_act_node_id: str | None = None
        self.hovered_map_inspect_id: str | None = None
        self.pinned_map_inspect_id: str | None = None
        self.shop_stock: dict[str, Any] = {}
        self.shop_item_rects: dict[str, tuple[float, float, float, float]] = {}
        self.rest_choice_rects: list[tuple[float, float, float, float]] = []
        self.deck_pick_mode: str | None = None  # "REMOVE" | "UPGRADE" | "UPGRADE_FREE"
        self.deck_pick_return_phase = "SHOP"
        self.deck_pick_rects: list[tuple[float, float, float, float]] = []
        self.class_choice_rects: list[tuple[float, float, float, float]] = []
        self.calamity_btn_rects: list[tuple[float, float, float, float]] = []
        self.hovered_class_idx: int | None = None
        self.tutorial_step = 0  # 0: Fire->Wood combo, 1: Shield, 2: End Turn, 3+: Completed
        self.unlock_all_mode = False
        self.wave_unlock_hint = ""
        self.wave_unlock_timer = 0.0
        self.hud_btn_rects: dict[str, tuple[float, float, float, float]] = {}
        self.energy = 3
        self.max_energy = 3
        self.combo_mult = 1.0
        self.combo_flash = 0.0
        self.temper_mult = 1.0
        self.reaction_refunds = 0
        self.forge_charge = 0  # 0..3 -> at 3, unleash Anvil Ultimate [E]!
        self.forged_count = 0
        self.director_scale = 1.00
        self.show_agent_hud = False  # Pure immersive Liaozhai Zhiyi game viewport by default; press [G] anytime for dev pipeline monitor!
        self.agent_telemetry: dict[str, str] = {
            "asset": "Nano Banana HD-2.5D立绘+4套AIGC特效 + 古琴洞箫物理建模配乐",
            "dsl": "18原语受限白名单就绪 (按 [F] 实时造牌)",
            "validator": "4层防死循环DAG校验 · 就绪",
            "crn": "100局 CRN 平衡仿真核 · 待命",
            "director": "有界DDA [0.80..1.25] -> 当前倍率 1.00x",
        }

        self.relics: list[dict[str, Any]] = []
        self.fire_played_this_turn = False
        self.bonus_card_dmg = 0
        self.boss_enraged = False
        self.boss_blood_moon_active = False
        self.boss_blood_moon_suppressed = False
        self.phase6_fire_refund_used = False
        self.phase6_woodwater_proc_used = False
        self.phase7_metal_procs_this_turn = 0
        self.phase7_build_telemetry: dict[str, int] = {"metal_shatter": 0, "fire_refund": 0, "woodwater_sustain": 0, "blood_moon_suppressed": 0, "earth_thorns_proc": 0}
        self.phase6_route_history: list[dict[str, Any]] = []
        self.dev_overlay_enabled: bool = False
        self.current_bgm_track: str = "BGM_LanruoTemple"
        self.audio_event_log: list[dict[str, Any]] = []
        self.earth_thorns_vfx: list[dict[str, Any]] = []
        self.anim_mid_cache: dict[int, Any] = {}
        self.anim_state_telemetry: dict[str, list[int]] = {"hero": [], "treedemon": [], "boss": []}
        self._load_phase10_audio_assets()
        try:
            _mf = unreal.load_asset(f"{TEX_PKG}/T_ENV_DeepMountain_MidFrame")
            if _mf is not None:
                self.ui_tex_cache["ENV_DeepMountain_MidFrame"] = _mf
        except Exception:
            pass

        # Level-Up XP + LOL Hextech ARAM 3-Choice Augment State
        self.hero_level = 1
        self.hero_xp = 0
        self.hero_xp_next = 60
        self.hex_augments: list[dict[str, Any]] = []
        self.hex_choices: list[dict[str, Any]] = []
        self.hex_choice_rects: list[tuple[float, float, float, float]] = []
        self.hovered_hex_idx: int | None = None
        self.hex_return_phase = "PLAYER_TURN"
        self.hex_trigger_reason = ""
        self.cards_played_this_turn = 0
        self.echo_used_this_turn = False

        # Forge Master Weapon Evolution State (+0 Iron -> +5 Titan Blade!)
        self.weapon_level = 0
        self.forge_ore = 2

        # Signature Liaozhai Mechanics:
        # 1) Painted Skin Soul-Steal ([Q] free demon ultimate stolen on kill!)
        self.stolen_skin: dict[str, Any] | None = None
        self.skin_used_this_turn = False
        # 2) Bagua Wu Xing Pentagram Chain Array (Balatro-style auto-scoring chain lightning!)
        self.bagua_chain: list[str] = []
        self.bagua_barrage_queue: list[dict[str, Any]] = []
        self.bagua_barrage_timer = 0.0
        # 3) Wu Xing Ink-Wash & Nano Banana Additive Slash VFX queue + Narrative/Scorecard state!
        self.slash_vfx: list[dict[str, Any]] = []
        self.mulligan_used_this_turn = False
        self.wave_quote = ""
        self.wave_quote_timer = 0.0
        self.demon_taunt_text = ""
        self.demon_taunt_timer = 0.0
        self.stats: dict[str, int] = {
            "max_single_dmg": 0,
            "bagua_triggers": 0,
            "skins_stolen": 0,
            "enemies_slain": 0,
            "cards_played": 0,
        }

        self.map_choice_rects: list[tuple[float, float, float, float]] = []
        self.hovered_map_idx: int | None = None
        self.hand_rects: list[tuple[float, float, float, float]] = []
        self.reward_rects: list[tuple[float, float, float, float]] = []
        self.hovered_card_idx: int | None = None
        self.hovered_reward_idx: int | None = None
        self.hovered_enemy_slot: int | None = None
        self.selected_hand_idx: int | None = None
        self.master_deck: list[str] = []
        self.draw_pile: list[str] = []
        self.hand: list[str] = []
        self.discard_pile: list[str] = []
        self.enemies: list[dict[str, Any]] = []
        self.reward_choices: list[str] = []
        self.status_hint = "点手牌出牌(1-5) | [F] AI锻造新卡 | [C] AI双卡融合 | [E] 铁砧大招 | [空格] 结束回合 | [G] AI面板"
        # Phase 13: Traditional Liaozhai 2.5D Layered Stage + 16-Frame 「荒祠狐魅」 Rig + 4-Stage Fox-Fire VFX & Audio
        self.p121_stage: Any = None
        self.enable_phase13_fox: bool = False
        try:
            from aegis_tools.phase13_liaozhai_25d_stage import Phase13Liaozhai25DStageManager
            self.p13_stage: Any = Phase13Liaozhai25DStageManager(self)
            self.p13_stage.setup_camera_and_stage()
            self.enable_phase13_fox = bool(self.p13_stage.has_fox_rig)
        except Exception:
            self.p13_stage = None
        self.amb_comp: Any = None
        self.active_bgm_instances: int = 1 if getattr(self, "bgm_comp", None) is not None else 0

        if self._enable_onboarding and not self.d2_balance and self.tutorial.should_start_on_boot:
            self.start_tutorial(restart_from_t0=(self.tutorial.status == TutorialStatus.NOT_STARTED))
        else:
            self.start_new_run()

    def _get_mat(self, path: str) -> unreal.MaterialInterface | None:
        if path not in self.mat_cache:
            m = unreal.load_asset(path)
            if m:
                self.mat_cache[path] = m
        return self.mat_cache.get(path)

    def _mesh_comp(self, actor: unreal.Actor | None):
        if actor is None:
            return None
        if hasattr(actor, "skeletal_mesh_component") and actor.skeletal_mesh_component:
            return actor.skeletal_mesh_component
        if hasattr(actor, "static_mesh_component") and actor.static_mesh_component:
            return actor.static_mesh_component
        return None

    def _play_char_anim(self, actor: unreal.Actor | None, anim: unreal.AnimSequence | None, loop: bool = False, rate: float = 1.0) -> None:
        if actor is None or anim is None:
            return
        if hasattr(actor, "skeletal_mesh_component") and actor.skeletal_mesh_component:
            try:
                skc = actor.skeletal_mesh_component
                skc.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
                skc.play_animation(anim, bool(loop))
                skc.set_play_rate(float(rate))
            except Exception:
                pass

    def _load_phase10_audio_assets(self) -> None:
        if not hasattr(unreal, "load_asset") or not hasattr(self, "sfx"):
            return
        for s_name in (
            "AMB_DeepMountainWind", "BGM_NormalCombat", "BGM_EliteCombat", "BGM_BossPhase1", "BGM_BossPhase2",
            "SFX_Elem_Metal", "SFX_Elem_Wood", "SFX_Elem_Water", "SFX_Elem_Fire", "SFX_Elem_Earth",
            "SFX_ShieldBreak", "SFX_ShieldClang", "SFX_BossHeavySlam", "SFX_RelicGet", "SFX_Victory", "SFX_Defeat",
        ):
            if s_name not in self.sfx:
                try:
                    snd = unreal.load_asset(f"/Game/RiftTable/Audio/{s_name}")
                    if snd is not None:
                        self.sfx[s_name] = snd
                except Exception:
                    pass

    def _d2_error(self, message: str) -> None:
        if not hasattr(self, "_d2_errors"):
            self._d2_errors = set()
        if message not in self._d2_errors:
            self._d2_errors.add(message)
            unreal.log_warning("[REAL_RUNTIME_ERROR] " + message)

    def _d2_finish_guide(self) -> None:
        self.d2_guide_step = 3
        self.d2_guide_done = True
        if not _IS_HEADLESS_UNREAL and os.environ.get("AEGISFORGE_PIE_AUDIT") != "1":
            path = _UE_PROJECT_DIR / "Saved" / "AegisForge" / "d2_guide.json"
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"done": True}), encoding="utf-8")
            except OSError as exc:
                self._d2_error("D2 guide save: " + str(exc))

    def _d2_music(self, state: str) -> None:
        track = {"EXPLORE": "bgm_map_explore", "COMBAT": "bgm_combat_wuxing",
                 "BOSS": "bgm_boss_heishan"}[state]
        old = getattr(self, "bgm_comp", None)
        deadline = getattr(self, "_d2_music_pending", None)
        if deadline is None and getattr(self, "_d2_music_state", None) == state:
            return
        if old is not None and deadline is None:
            try:
                old.fade_out(.35, 0.0)
                self._d2_music_pending = self.elapsed_time + .35
                return
            except Exception as exc:
                self._d2_error("BGM fade: " + str(exc))
        if deadline is not None and self.elapsed_time < deadline:
            return
        if old is not None:
            try:
                old.stop()
            except Exception as exc:
                self._d2_error("BGM stop: " + str(exc))
                return
        self.bgm_comp = None
        self._d2_music_pending = None
        self._d2_music_state = None
        sound = unreal.load_asset("/Game/Audio/BGM/" + track)
        if sound is None or not self.world:
            self._d2_error("BGM missing: " + track)
            return
        try:
            comp = unreal.GameplayStatics.spawn_sound2d(self.world, sound, 0.0 if self.bgm_muted else 0.26, 1.0, 0.0, None, False, False)
            if comp is None:
                raise RuntimeError("spawn_sound2d returned None")
            self.bgm_comp = comp
            self._d2_music_state = state
            comp.fade_in(.45, 0.0 if self.bgm_muted else .26)
            unreal.log(f"[AUDIO_PLAYING] track={track} pitch=1.000 active_bgm_count=1")
        except Exception as exc:
            self._d2_error("BGM " + track + ": " + str(exc))

    def _switch_bgm_state(self, state_key: str) -> str:
        if getattr(self, "d2_balance", False):
            return state_key
        """Phase 12.1 Single-Instance Crossfade BGM & Ambience Router (strictly <=1 BGM AudioComponent alive!)."""
        track = {
            "NORMAL": "BGM_NormalCombat",
            "ELITE": "BGM_EliteCombat",
            "BOSS_P1": "BGM_BossPhase1",
            "BOSS_P2": "BGM_BossPhase2",
        }.get(state_key, "BGM_NormalCombat")
        prev_track = getattr(self, "current_bgm_track", "")
        if track != prev_track:
            self.current_bgm_track = track
            stopped_prev = False
            old_comp = getattr(self, "bgm_comp", None)
            if old_comp is not None:
                try:
                    if hasattr(old_comp, "fade_out"):
                        old_comp.fade_out(0.45, 0.0)
                    elif hasattr(old_comp, "stop"):
                        old_comp.stop()
                    stopped_prev = True
                except Exception:
                    pass
                self.bgm_comp = None
            snd = (self.sfx.get(track) or self.sfx.get("BGM_LanruoTemple")) if hasattr(self, "sfx") else None
            target_vol = 0.36 if state_key == "BOSS_P2" else (0.30 if state_key in {"ELITE", "BOSS_P1"} else 0.26)
            if snd is not None and getattr(self, "world", None) is not None and hasattr(unreal, "GameplayStatics"):
                try:
                    comp = unreal.GameplayStatics.spawn_sound2d(self.world, snd, target_vol, 1.0, 0.0, None, False, False)
                    if comp is not None and hasattr(comp, "fade_in"):
                        comp.fade_in(0.45, target_vol)
                    self.bgm_comp = comp
                    self.active_bgm_instances = 1 if comp is not None else 0
                except Exception:
                    pass
            if hasattr(self, "audio_event_log"):
                self.audio_event_log.append({
                    "sfx": track,
                    "event": f"BGM_SWITCH:{state_key}",
                    "stopped_previous": stopped_prev,
                    "active_bgm_instances": getattr(self, "active_bgm_instances", 1),
                    "vol": target_vol,
                    "t": round(float(getattr(self, "elapsed_time", 0.0)), 3),
                })
        if state_key == "ELITE":
            if getattr(self, "amb_comp", None) is None:
                amb_snd = self.sfx.get("AMB_DeepMountainWind") if hasattr(self, "sfx") else None
                if amb_snd is not None and getattr(self, "world", None) is not None and hasattr(unreal, "GameplayStatics"):
                    try:
                        self.amb_comp = unreal.GameplayStatics.spawn_sound2d(self.world, amb_snd, 0.24, 1.0, 0.0, None, False, False)
                    except Exception:
                        pass
            if hasattr(self, "audio_event_log"):
                self.audio_event_log.append({
                    "sfx": "AMB_DeepMountainWind",
                    "event": "AMBIENCE_DEEP_MOUNTAIN",
                    "vol": 0.24,
                    "t": round(float(getattr(self, "elapsed_time", 0.0)), 3),
                })
        return track

    def _play_element_sfx(self, elem: str) -> str:
        s_map = {
            "METAL": "SFX_Elem_Metal",
            "WOOD": "SFX_Elem_Wood",
            "WATER": "SFX_Elem_Water",
            "FROST": "SFX_Elem_Water",
            "FIRE": "SFX_Elem_Fire",
            "EARTH": "SFX_Elem_Earth",
        }
        s_name = s_map.get(str(elem).upper(), "SFX_Elem_Metal")
        self._play_sfx(s_name, pitch=1.0, vol=0.88)
        return s_name

    def _play_sfx(self, name: str, pitch: float = 1.0, vol: float = 0.95) -> None:
        """Studio-calibrated ear-friendly SFX playback (clamped pitch + warm headroom + audio telemetry log)."""
        if getattr(self, "d2_balance", False) and name == "SFX_ComboCrit":
            now = float(getattr(self, "elapsed_time", 0.0))
            if now - getattr(self, "_last_combo_sound", -100.0) < .080:
                return
            self._last_combo_sound = now
            pitches = (1.000, 1.122, 1.260, 1.498, 1.682, 2.000)
            pitch = min(pitches, key=lambda p: abs(p - float(pitch)))
        if hasattr(self, "audio_event_log"):
            self.audio_event_log.append({"sfx": name, "t": round(float(getattr(self, "elapsed_time", 0.0)), 3)})
        snd = self.sfx.get(name) if hasattr(self, "sfx") else None
        if not snd and getattr(self, "d2_balance", False):
            self._d2_error("SFX missing: " + name)
        if snd and getattr(self, "world", None):
            try:
                safe_pitch = float(pitch) if getattr(self, "d2_balance", False) and name == "SFX_ComboCrit" else max(0.84, min(1.14, float(pitch)))
                cat_gain = 0.34 if name == "SFX_CardHover" else 0.56
                unreal.GameplayStatics.play_sound2d(self.world, snd, max(0.05, float(vol) * cat_gain), safe_pitch)
                if name != "SFX_CardHover":
                    unreal.log(f"[AUDIO_PLAYING] track={name} pitch={safe_pitch:.3f}")
                if getattr(self, "d2_balance", False) and name == "SFX_ComboCrit":
                    unreal.log(f"[PENTATONIC_SFX] track={name} PitchMultiplier={safe_pitch:.3f}")
            except Exception as exc:
                self._d2_error("SFX " + name + ": " + str(exc))

    def get_release_provenance_summary(self) -> dict[str, Any]:
        """Return verifiable runtime Release ID, Manifest Hash, and vertical-slice card state."""
        res = self.release_load_result
        return {
            "release_id": self.active_release_id,
            "manifest_sha256": self.active_manifest_sha256,
            "bundle_sha256": res.bundle_sha256 or "",
            "load_ok": bool(res.ok),
            "error_code": res.error_code.value,
            "used_last_known_good": bool(res.used_last_known_good),
            "card_count": len(self.catalog),
            "vertical_slice_card_id": self.vertical_slice_card.card_id if self.vertical_slice_card else None,
        }

    def is_unlocked(self, feature: str) -> bool:
        """Progressive AAA Complexity Curve across Waves 1 -> 5 (press [F9] anytime to unlock all)."""
        if self.unlock_all_mode:
            return True
        if feature == "mulligan":
            return True
        if feature == "forge":
            return self.wave_idx >= 1
        if feature in {"skin", "bagua_hud"}:
            return self.wave_idx >= 2
        if feature in {"tribulation", "fusion", "ultimate"}:
            return self.wave_idx >= 3
        if feature == "aigc_forge":
            return self.wave_idx >= 4
        return True

    def preview_card_on_enemy(self, card: dict[str, Any], enm: dict[str, Any], hand_idx: int | None = None) -> dict[str, Any]:
        """Compute live tactical damage preview matching Golden Roguelike math (First-Strike, Shield Slam, Burn, Sheng/Ke)."""
        if getattr(self, "d2_balance", False):
            from aegis_tools.rift_game.presentation import next_element
            preview = dict(card)
            elem = self.card_elem_overrides.get(hand_idx, card["element"]) if hand_idx is not None else card["element"]
            preview["element"] = elem
            base = int(preview.get("damage", 0))
            if preview.get("apply_status") == "SHIELD_SLAM":
                base = max(6, self.hero_shield)
            if base > 0:
                base += self.bonus_card_dmg
                if not self.first_strike_used_this_turn:
                    base += FIRST_STRIKE_WEAPON_BONUS[min(self.weapon_level, 5)]
                if self._has_hex("HEX_SHARP_BLADE"):
                    base += 5
            ordered = next_element(getattr(self, "d2_previous_element", "")) == elem
            # UE vectors and actors cannot be pickled by deepcopy. The kernel mutates
            # scalar values and the statuses list, so copy just that mutable data.
            preview_enemy = dict(enm)
            preview_enemy["statuses"] = list(enm.get("statuses", []))
            result = resolve_card_on_target(preview, preview_enemy, combo_mult=1.2 if ordered else 1.0,
                temper_mult=self.temper_mult, base_dmg=base, weapon_level=self.weapon_level,
                is_first_strike=not self.first_strike_used_this_turn, shift_weak_next=self.shift_weak_next,
                has_cinnabar_pen=self._has_relic("CINNABAR_PEN"), has_hex_executioner=self._has_hex("HEX_EXECUTIONER"))
            tag = result.get("reaction_name") or ("弱点破防" if result.get("weakness_triggered") else "相生连携" if ordered else "")
            return {"est_dmg": sum(result.get("hit_damages", [])), "tag": tag,
                    "preview_base": base, "preview_mult": float(result.get("final_mult", 1.0)),
                    "hit_count": len(result.get("hit_damages", [])),
                    "is_synergy": bool(ordered or result.get("combo_triggered") or result.get("weakness_triggered"))}
        elem = self.card_elem_overrides.get(hand_idx, card["element"]) if hand_idx is not None else card["element"]
        st_cmd = card.get("apply_status", "NONE")
        dmg_base = int(card.get("damage", 0))
        if st_cmd == "SHIELD_SLAM":
            dmg_base = max(6, self.hero_shield)
        elif st_cmd == "DOUBLE_BURN":
            est_b = max(4, int(enm.get("burn_stacks", 0)) * 2)
            return {"est_dmg": est_b + dmg_base, "tag": f"业火×2({est_b}层)", "is_synergy": True}
        if dmg_base <= 0:
            return {"est_dmg": 0, "tag": "", "is_synergy": False}
        dmg_base += self.bonus_card_dmg
        if not self.first_strike_used_this_turn:
            dmg_base += int(FIRST_STRIKE_WEAPON_BONUS[min(self.weapon_level, 5)])
        if self._has_hex("HEX_SHARP_BLADE"):
            dmg_base += 5
        mult = self.combo_mult * self.temper_mult
        tag = ""
        is_syn = False
        for st in enm.get("statuses", []):
            if st in WX_SHENG and (WX_SHENG[st][0] == elem or elem == "PACT_GOLD"):
                mult *= 1.65
                tag = f"{WX_SHENG[st][1]} ×1.65"
                is_syn = True
                break
        if not is_syn and elem in WX_KE:
            ke_target, ke_name = WX_KE[elem]
            if ke_target in enm.get("statuses", []):
                mult *= 1.55
                tag = f"{ke_name} ×1.55"
                is_syn = True
        if elem == enm.get("weakness") or elem == "PACT_GOLD" or self.shift_weak_next:
            mult *= 1.25
            if not tag:
                tag = "弱点破防!"
            is_syn = True
        if enm.get("broken"):
            mult *= 1.35
        hits = int(card.get("hits", 1))
        return {"est_dmg": int(round(dmg_base * mult)) * hits, "tag": tag, "is_synergy": is_syn}

    def get_tutorial_target_card_idx(self) -> int | None:
        """Return the hand index to spotlight during Wave 1 interactive onboarding (steps 0 and 1)."""
        if self.wave_idx != 0 or self.phase != "PLAYER_TURN" or self.tutorial_step >= 2:
            return None
        if self.tutorial_step == 0:
            # Prefer a FIRE card to trigger 木生火 ×2 on Painted Skin Demon!
            for i, cid in enumerate(self.hand):
                c = self.catalog.get(cid, {})
                if c.get("element") == "FIRE" and int(c.get("cost", 1)) <= self.energy:
                    return i
            for i, cid in enumerate(self.hand):
                c = self.catalog.get(cid, {})
                if int(c.get("damage", 0)) > 0 and int(c.get("cost", 1)) <= self.energy:
                    return i
        elif self.tutorial_step == 1:
            for i, cid in enumerate(self.hand):
                c = self.catalog.get(cid, {})
                if int(c.get("shield", 0)) > 0 and int(c.get("cost", 1)) <= self.energy:
                    return i
        return None

    def _trigger_screen_flash(self, r: float, g: float, b: float, duration: float = 0.22) -> None:
        self.screen_flash_color = unreal.LinearColor(r, g, b, 0.35)
        self.screen_flash_timer = duration

    def _spawn_impact_fx(self, loc: unreal.Vector, element: str, big: bool = False) -> None:
        colors = {
            "METAL": unreal.LinearColor(1.0, 0.92, 0.45, 1.0),
            "WOOD": unreal.LinearColor(0.24, 0.94, 0.48, 1.0),
            "WATER": unreal.LinearColor(0.32, 0.88, 1.0, 1.0),
            "FIRE": unreal.LinearColor(1.0, 0.40, 0.08, 1.0),
            "EARTH": unreal.LinearColor(0.95, 0.72, 0.26, 1.0),
            "ELECTRO": unreal.LinearColor(1.0, 0.92, 0.45, 1.0),
            "FROST": unreal.LinearColor(0.32, 0.88, 1.0, 1.0),
            "PACT_GOLD": unreal.LinearColor(1.0, 0.84, 0.22, 1.0),
            "BRASS": unreal.LinearColor(0.95, 0.74, 0.30, 1.0),
        }
        col = colors.get(element, colors["FIRE"])
        if getattr(self, "d2_balance", False):
            if not hasattr(self, "_d2_fx"):
                self._d2_fx = []
            self._d2_fx.append((loc, element, self.elapsed_time))
            unreal.log("[D2_VFX] element=" + str(element))
            if element in {"WATER", "FROST"}:
                self._trigger_screen_flash(.22, .72, .86, .25)
        if self.impact_light:
            self.impact_light.set_actor_location(unreal.Vector(loc.x, loc.y, loc.z + 125.0), False, False)
            plc = self.impact_light.point_light_component
            plc.set_light_color(col)
            plc.set_intensity(68.0 if big else 44.0)
            self.flash_timer = 0.30

        if getattr(self, "d2_balance", False):
            return

        # Launch 3D expanding shockwave ring on tabletop!
        if self.shockwave_ring:
            ring_mat = self._get_mat(
                f"{MAT_PKG}/MI_CrystalOn" if element in {"FROST", "ELECTRO"}
                else f"{MAT_PKG}/MI_GlowMolten" if element == "FIRE"
                else f"{MAT_PKG}/MI_GlowAmber"
            )
            if ring_mat:
                self.shockwave_ring.static_mesh_component.set_material(0, ring_mat)
            self.shockwave_loc = unreal.Vector(loc.x, loc.y, 14.0)
            self.shockwave_ring.set_actor_location(self.shockwave_loc, False, False)
            self.shockwave_timer = 0.32

        if self.fx_burst and self.world:
            sc = 2.4 if big else 1.65
            try:
                unreal.NiagaraFunctionLibrary.spawn_system_at_location(
                    self.world, self.fx_burst, unreal.Vector(loc.x, loc.y, loc.z + 90.0),
                    unreal.Rotator(0.0, 0.0, 0.0), unreal.Vector(sc, sc, sc), True, True,
                )
                if big:
                    unreal.NiagaraFunctionLibrary.spawn_system_at_location(
                        self.world, self.fx_burst, unreal.Vector(loc.x + 25, loc.y - 20, loc.z + 125.0),
                        unreal.Rotator(0.0, 45.0, 0.0), unreal.Vector(sc * 0.85, sc * 0.85, sc * 0.85), True, True,
                    )
            except Exception:
                pass

        # Multi-layered GPU HUD shockwave rings + elemental spark burst!
        ring_cnt = 2 if big else 1
        for ri in range(ring_cnt):
            self.vfx_rings.append(
                {
                    "loc": unreal.Vector(loc.x, loc.y, loc.z + 75.0),
                    "color": col,
                    "life": 0.42 + ri * 0.14,
                    "max_life": 0.42 + ri * 0.14,
                    "max_radius": (210.0 if big else 145.0) + ri * 55.0,
                    "thickness": 5.5 if big else 4.0,
                }
            )
        spark_cnt = 24 if big else 14
        for _ in range(spark_cnt):
            ang = random.uniform(0.0, math.tau)
            spd = random.uniform(110.0, 340.0 if big else 240.0)
            self.vfx_sparks.append(
                {
                    "loc": unreal.Vector(loc.x, loc.y, loc.z + 85.0),
                    "vx": math.cos(ang) * spd,
                    "vy": math.sin(ang) * spd - random.uniform(30.0, 120.0),
                    "ox": 0.0,
                    "oy": 0.0,
                    "color": col,
                    "size": random.uniform(5.0, 11.0 if big else 8.5),
                    "life": random.uniform(0.30, 0.62),
                    "max_life": 0.62,
                }
            )

    def _add_lightning_bolt(self, start_world: unreal.Vector, end_world: unreal.Vector, color: tuple[float, float, float, float]) -> None:
        self.lightning_bolts.append(
            {
                "start": unreal.Vector(start_world.x, start_world.y, start_world.z + 115.0),
                "end": unreal.Vector(end_world.x, end_world.y, end_world.z + 115.0),
                "color": unreal.LinearColor(*color),
                "life": 0.28,
            }
        )

    def _add_float_text(self, world_loc: unreal.Vector, text: str, rgba: tuple[float, float, float, float], scale: float = 3.2) -> None:
        self.floating_texts.append(
            {
                "loc": unreal.Vector(world_loc.x + random.uniform(-24, 24), world_loc.y, world_loc.z + 185.0),
                "vx": random.uniform(-65.0, 65.0),
                "vz": 185.0,
                "text": text,
                "color": unreal.LinearColor(*rgba),
                "scale": scale,
                "life": 1.18,
                "max_life": 1.18,
            }
        )

    def _emit_combat_event(self, event_type: str, **payload: Any) -> dict[str, Any]:
        self.combat_event_seq += 1
        ev: dict[str, Any] = {
            "seq": self.combat_event_seq,
            "type": event_type,
            "ts": round(float(self.elapsed_time), 4),
            "phase": self.phase,
            "wave_idx": self.wave_idx,
            "turn_num": self.turn_num,
            **payload,
        }
        self.combat_events.append(ev)
        return ev

    def start_tutorial(self, *, restart_from_t0: bool = False) -> None:
        """Start or resume decoupled T0-T5 progressive onboarding without touching saved releases."""
        self.tutorial.begin_or_resume(restart_from_t0=restart_from_t0)
        self.start_new_run(open_class_select=True)
        self._load_tutorial_stage_encounter()

    def skip_tutorial_to_full_mode(self) -> None:
        """Allow player to skip onboarding at any time into full 3-archetype roguelike mode."""
        self.tutorial.skip_tutorial()
        self._tutorial_encounter_title = ""
        self.start_new_run(open_class_select=True)

    def retry_tutorial_stage(self) -> None:
        """Retry current tutorial stage cleanly after defeat (never deadlocks normal gameplay)."""
        self.tutorial.retry_current_stage()
        self._load_tutorial_stage_encounter()

    def _load_tutorial_stage_encounter(self) -> None:
        spec = self.tutorial.get_stage_encounter_spec()
        self._tutorial_encounter_title = str(spec.get("title", "新手试炼"))
        self.wave_idx = 0
        self.turn_num = 1
        self.phase = "PLAYER_TURN"
        self.hero_max_hp = int(spec["hero_hp"])
        self.hero_hp = self.hero_max_hp
        self.hero_display_hp = float(self.hero_max_hp)
        self.hero_shield = 0
        self.energy = 3
        self.max_energy = 3
        self.combo_mult = 1.0
        self.temper_mult = 1.0
        self.relics = []
        self.hex_augments = []
        self.hex_choices = []
        self.flying_card = None
        self.action_queue = []
        self.enemy_turn_queue = []
        self.selected_hand_idx = None
        self.banner_active = None
        self.banner_timer = 0.0
        self.tutorial_step = 3  # Suppress legacy 3-step banner in favor of TutorialController

        for slot_k, e_act in self.enemy_actors.items():
            if e_act:
                e_act.set_actor_location(unreal.Vector(340.0, 0.0, -520.0), False, False)
            ped = self.enemy_pedestals.get(slot_k)
            if ped:
                ped.set_actor_location(unreal.Vector(340.0, 0.0, -520.0), False, False)

        self.enemies = []
        for esp in spec["enemies"]:
            slot = int(esp["slot"])
            e_act = self.enemy_actors.get(slot)
            ped = self.enemy_pedestals.get(slot)
            bx, by, bz = esp["base_pos"]
            is_hd25d = bool(e_act and not hasattr(e_act, "skeletal_mesh_component"))
            stand_z = 176.0 if is_hd25d else bz
            if ped:
                ped.set_actor_location(unreal.Vector(bx, by, 0.5), False, False)
            if e_act:
                mc = self._mesh_comp(e_act)
                mat_path = esp.get("sprite_mi") if is_hd25d and esp.get("sprite_mi") else esp["mat"]
                mat = self._get_mat(mat_path)
                if mc and mat and mc.get_num_materials() > 0:
                    mc.set_material(0, mat)
                if is_hd25d:
                    e_act.set_actor_location(unreal.Vector(bx, by, stand_z), False, False)
                    e_act.set_actor_rotation(unreal.Rotator(roll=76.0, pitch=0.0, yaw=0.0), False)
                    e_act.set_actor_scale3d(unreal.Vector(3.30, 3.30, 1.0))
            self.enemies.append(
                {
                    "slot": slot,
                    "label": f"ENEMY_SLOT_{slot}",
                    "name": esp["name"],
                    "story": esp.get("story", ""),
                    "skin_skill": None,
                    "is_hd25d": is_hd25d,
                    "base_scale": 3.30,
                    "base_mat": esp.get("sprite_mi") or esp["mat"],
                    "hp": int(esp["hp"]),
                    "display_hp": float(esp["hp"]),
                    "max_hp": int(esp["hp"]),
                    "shield": int(esp.get("shield", 0)),
                    "atk": int(esp["atk"]),
                    "element": esp.get("element", "METAL"),
                    "weakness": esp.get("weakness", "FIRE"),
                    "stagger": int(esp.get("stagger", 2)),
                    "max_stagger": int(esp.get("stagger", 2)),
                    "elite": False,
                    "xp": int(esp.get("xp", 15)),
                    "ore": int(esp.get("ore", 0)),
                    "broken": False,
                    "burn_stacks": 0,
                    "statuses": list(esp.get("initial_statuses", [])),
                    "base_pos": unreal.Vector(bx, by, stand_z),
                    "recoil": 0.0,
                    "lunge": 0.0,
                    "anim_timer": 0.0,
                    "death_timer": 0.0,
                    "intent_type": "ATK",
                    "intent_val": int(esp["atk"]),
                }
            )

        self.master_deck = [cid for cid in spec["deck"] if cid in self.catalog]
        self.discard_pile = []
        opening = spec.get("opening_hand")
        if opening:
            self.hand = [cid for cid in opening if cid in self.catalog]
            rem = list(self.master_deck)
            for cid in self.hand:
                if cid in rem:
                    rem.remove(cid)
            self.draw_pile = rem
        else:
            self.draw_pile = list(self.master_deck)
            random.shuffle(self.draw_pile)
            self.hand = []
            self._draw_cards(5)
        self.card_draw_anim = [1.0] * max(7, len(self.hand))
        self._sync_crystals()

    def _enter_defeat(self, killer_name: str = "") -> None:
        if self.phase == "DEFEAT":
            return
        self.hero_hp = 0
        self.phase = "DEFEAT"
        self.flying_card = None
        self.hero_dash = None
        self.action_queue = []
        self.action_queue_timer = 0.0
        self.enemy_turn_queue = []
        self.enemy_turn_timer = 0.0
        self.bagua_barrage_queue = []
        self.bagua_barrage_timer = 0.0
        self.hex_choices = []
        self.selected_hand_idx = None
        self.dragging_card_idx = None
        self.fusion_mode = False
        self.fusion_first_idx = None
        if self.tutorial.is_active:
            self.tutorial.on_hero_defeated()
        self._show_banner("UI_Banner_Defeat", 999.0)
        self._emit_combat_event(
            "RUN_DEFEAT",
            killer_name=killer_name,
            hero_hp=0,
            hero_shield=self.hero_shield,
        )

    def trigger_scene_interaction(self, actor_label: str) -> bool:
        """Execute runtime gameplay interaction bound to a 3D LevelSpec scene interaction actor."""
        if actor_label == "ACT_EndTurnBell":
            if self.phase in {"PLAYER_TURN", "VICTORY", "DEFEAT"} and self.flying_card is None:
                self.end_player_turn()
                return True
            return False
        if actor_label == "ACT_ForgeAnvil":
            if self.phase == "PLAYER_TURN" and self.is_unlocked("forge"):
                self.upgrade_hero_weapon()
                return True
            return False
        if actor_label == "PROP_DeckStack":
            if self.phase in {"PLAYER_TURN", "ENEMY_TURN", "END_RESOLVE"}:
                self.pile_view_mode = "DRAW" if self.pile_view_mode is None else None
                return True
            return False
        if actor_label == "ACT_RewardAltar":
            if self.phase == "REWARD" and self.reward_choices:
                self._pick_reward(0)
                return True
            return False
        if actor_label == "ACT_ExitGate":
            if self.phase == "ACT_MAP":
                reach = sorted(self.get_reachable_node_ids())
                if reach:
                    self.enter_act_node(reach[0])
                    return True
            return False
        return False

    def _show_banner(self, banner_id: str, duration: float = 1.8) -> None:
        self.banner_active = banner_id
        self.banner_timer = duration

    def start_new_run(self, open_class_select: bool = True) -> None:
        self.wave_idx = 0
        self.turn_num = 1
        self.forged_count = 0
        self.forge_charge = 0
        self.max_energy = 3
        self.energy = 3
        self.combo_mult = 1.0
        self.combo_flash = 0.0
        self.temper_mult = 1.0
        self.reaction_refunds = 0
        self.last_turn_elements = []
        self.d2_previous_element = ""
        self.bonus_card_dmg = 0
        self.boss_enraged = False
        self.boss_blood_moon_active = False
        self.boss_blood_moon_suppressed = False
        self.phase6_fire_refund_used = False
        self.phase6_woodwater_proc_used = False
        self.phase7_metal_procs_this_turn = 0
        self.phase7_build_telemetry: dict[str, int] = {"metal_shatter": 0, "fire_refund": 0, "woodwater_sustain": 0, "blood_moon_suppressed": 0, "earth_thorns_proc": 0}
        self.phase6_route_history: list[dict[str, Any]] = []
        self.dev_overlay_enabled: bool = False
        self.current_bgm_track: str = "BGM_LanruoTemple"
        self.audio_event_log: list[dict[str, Any]] = []
        self.earth_thorns_vfx: list[dict[str, Any]] = []
        self.anim_mid_cache: dict[int, Any] = {}
        self.anim_state_telemetry: dict[str, list[int]] = {"hero": [], "treedemon": [], "boss": []}
        self._load_phase10_audio_assets()
        try:
            _mf = unreal.load_asset(f"{TEX_PKG}/T_ENV_DeepMountain_MidFrame")
            if _mf is not None:
                self.ui_tex_cache["ENV_DeepMountain_MidFrame"] = _mf
        except Exception:
            pass
        self.director_scale = 1.00
        self.hero_level = 1
        self.hero_xp = 0
        self.hero_xp_next = 60
        self.hex_augments = []
        self.hex_choices = []
        self.hex_return_phase = "PLAYER_TURN"
        self.weapon_level = 0
        self.forge_ore = 2
        self.stolen_skin = None
        self.skin_used_this_turn = False
        self.bagua_chain = []
        self.bagua_barrage_queue = []
        self.bagua_barrage_timer = 0.0
        self.slash_vfx = []
        self.vfx_rings = []
        self.vfx_sparks = []
        self.map_preview_open = False
        self.bag_view_open = False
        self.bag_items_used_this_run = 0
        self.boss_enraged = False
        self.boss_blood_moon_active = False
        self.boss_blood_moon_suppressed = False
        self.phase6_fire_refund_used = False
        self.phase6_woodwater_proc_used = False
        self.phase7_metal_procs_this_turn = 0
        self.phase7_build_telemetry: dict[str, int] = {"metal_shatter": 0, "fire_refund": 0, "woodwater_sustain": 0, "blood_moon_suppressed": 0, "earth_thorns_proc": 0}
        self.phase6_route_history: list[dict[str, Any]] = []
        self.dev_overlay_enabled: bool = False
        self.current_bgm_track: str = "BGM_LanruoTemple"
        self.audio_event_log: list[dict[str, Any]] = []
        self.earth_thorns_vfx: list[dict[str, Any]] = []
        self.anim_mid_cache: dict[int, Any] = {}
        self.anim_state_telemetry: dict[str, list[int]] = {"hero": [], "treedemon": [], "boss": []}
        self._load_phase10_audio_assets()
        try:
            _mf = unreal.load_asset(f"{TEX_PKG}/T_ENV_DeepMountain_MidFrame")
            if _mf is not None:
                self.ui_tex_cache["ENV_DeepMountain_MidFrame"] = _mf
        except Exception:
            pass
        # Phase 9: Hide out-of-style low-poly gold chest during combat & switch 3 unified ink-wash chapter backdrops!
        if self.reward_altar_actor is not None:
            try:
                self.reward_altar_actor.set_actor_hidden_in_game(True)
            except Exception:
                pass
        is_nether = (self.wave_idx >= 3) and (not self.tutorial.is_active)
        is_mist = (self.wave_idx == 2) and (not self.tutorial.is_active)
        is_boss_wave = any("BOSS" in str(e.get("name", "")) for e in self.enemies)
        # Clear any lingering celebration/level-up banners from prior wave so new combat opens clean!
        self.banner_active = None
        self.banner_timer = 0.0
        self.cutin_anim = None
        if hasattr(self, "_switch_bgm_state"):
            bgm_key = (
                "BOSS_P2" if self.boss_blood_moon_active
                else ("BOSS_P1" if is_boss_wave else ("ELITE" if is_mist else "NORMAL"))
            )
            self._switch_bgm_state(bgm_key)
        if getattr(self, "p13_stage", None) is not None:
            self.p13_stage.setup_camera_and_stage()
            self.p13_stage.rebuild_enemies(self.enemies)
        bg_act = self.actors.get("BG_LiaozhaiLanruoTemple") or self.actors.get("BG_LanruoCourtyardWall")
        if bg_act is not None:
            mc_bg = self._mesh_comp(bg_act)
            bg_mat_path = (
                f"{MAT_PKG}/MI_BG_BlackMountainShrine" if is_nether
                else (f"{MAT_PKG}/MI_BG_DeepMountainMist" if is_mist else f"{MAT_PKG}/MI_BG_LiaozhaiLanruoTemple")
            )
            target_bg_mat = self._get_mat(bg_mat_path) or self._get_mat(f"{MAT_PKG}/MI_BG_LiaozhaiLanruoTemple")
            if mc_bg and target_bg_mat and mc_bg.get_num_materials() > 0:
                try:
                    mc_bg.set_material(0, target_bg_mat)
                except Exception:
                    pass
        for cl in getattr(self, "candle_lights", []):
            if cl is not None:
                try:
                    plc = cl.point_light_component
                    plc.set_light_color(
                        unreal.LinearColor(0.95, 0.28, 0.24, 1.0) if is_nether else unreal.LinearColor(1.0, 0.78, 0.42, 1.0)
                    )
                except Exception:
                    pass
        self.fusion_used_this_combat = False
        self.fusion_preview_pair = None
        self.bag_items = [
            {"id": "ITEM_HEAL_PILL", "name": "九转回春丹", "qty": 1, "kind": "HEAL", "val": 25, "desc": "立即恢复 +25 点生命值"},
            {"id": "ITEM_SHIELD_TALISMAN", "name": "玄铁护心符", "qty": 1, "kind": "SHIELD", "val": 14, "desc": "立即展开 +14 点护盾"},
            {"id": "ITEM_SPIRIT_POWDER", "name": "五行引灵散", "qty": 1, "kind": "ENERGY_DRAW", "val": 1, "desc": "本回合 +1 能量并抽 2 张牌"},
        ]
        self.mulligan_used_this_turn = False
        self.sword_flight = None
        self.flying_card = None
        self.hero_dash = None
        self.hitstop_timer = 0.0
        self.vfx_burst_timer = 0.0
        self.demon_taunt_text = ""
        self.demon_taunt_timer = 0.0
        self.card_hover_lerp = [0.0] * 7
        self.card_draw_anim = [1.0] * 7
        self.cast_card_anim = None
        self.cutin_anim = None
        self.companions = []
        self.current_event = None
        self.seen_event_ids = set()
        self.judge_mark_turns = 0
        self.entangled_card_idx = None
        self.wallwalk_used_this_turn = False
        self.hero_shield = 0
        self.hero_thorns = 0
        self.first_strike_used_this_turn = False
        self.shift_weak_next = False
        self.shift_used_this_turn = False
        self.manual_retain_idx = None
        self.card_elem_overrides = {}
        self.selected_hand_idx = None
        self.hovered_card_idx = None
        self.hovered_reward_idx = None
        self.hovered_enemy_slot = None
        self.dragging_card_idx = None
        self.drag_moved = False
        self.fusion_mode = False
        self.fusion_first_idx = None
        self.pile_view_mode = None
        self.action_queue = []
        self.action_queue_timer = 0.0
        self.enemy_turn_queue = []
        self.enemy_turn_timer = 0.0
        self.deck_pick_mode = None
        self.master_deck = []
        self.draw_pile = []
        self.hand = []
        self.discard_pile = []
        self.enemies = []
        self.reward_choices = []
        self.relics = []
        self.combat_event_seq = 0
        self.combat_events = []
        base_arch = ARCHETYPES[max(0, min(len(ARCHETYPES) - 1, int(self.archetype_idx)))]
        self.hero_max_hp = int(base_arch["hp"])
        self.hero_hp = self.hero_max_hp
        self.hero_display_hp = float(self.hero_max_hp)
        self.gold = int(base_arch["gold"])
        self.act_map = generate_10_layer_act_map()
        self.current_node_id = None
        self.current_layer = -1
        self.stats = {
            "max_single_dmg": 0,
            "bagua_triggers": 0,
            "skins_stolen": 0,
            "enemies_slain": 0,
            "cards_played": 0,
        }
        self._sync_bagua_orbs()
        self._sync_hero_weapon_visuals()
        self.banner_active = None
        self.banner_timer = 0.0
        self._play_char_anim(self.hero_actor, self.anim_idle, True)
        if open_class_select:
            self.phase = "CLASS_SELECT"
            self.hand = []
            self.enemies = []
            for e_act in self.enemy_actors.values():
                if e_act:
                    e_act.set_actor_location(unreal.Vector(340.0, 0.0, -520.0), False, False)
        else:
            self.select_archetype(self.archetype_idx)

    def select_archetype(self, idx: int) -> None:
        """Start a 10-Layer Golden Roguelike Run with the chosen Daoist Archetype & Calamity Tier!"""
        idx = max(0, min(len(ARCHETYPES) - 1, int(idx)))
        self.archetype_idx = idx
        arch = ARCHETYPES[idx]
        self.hero_max_hp = int(arch["hp"])
        self.initial_max_hp = int(arch["hp"])
        self.hero_hp = self.hero_max_hp
        self.hero_display_hp = float(self.hero_max_hp)
        self.hero_shield = 0
        self.gold = int(arch["gold"])
        self.relics = [dict(arch["relic"])]
        self.master_deck = list(arch["deck"])
        # Phase D5: Initialize Four-Slot Sword Forge for chosen archetype
        from apps.liaozhai_combat_kernel.sword_forge import SwordForgeState
        self.sword_forge = SwordForgeState.for_archetype(str(arch.get("id") or arch.get("name") or "SWORD"))
        self.sword_ult_flash_timer = 0.0
        self.sword_slot_rects = {}
        self.hovered_sword_slot = None
        self.tutorial_step = 0 if self.calamity_tier == 0 else 3
        self.d2_guide_step = 3 if not self.d2_balance or getattr(self, "d2_guide_done", False) or self.tutorial.is_active else 0
        self._play_sfx("SFX_ComboCrit", pitch=1.05, vol=0.90)
        self._trigger_cutin(f"{arch['name']} · 启程除魔！", f"{arch['badge']} · {CALAMITY_TIERS[self.calamity_tier]['name']}", (1.0, 0.86, 0.34, 1.0), "CHAR_Hero", 0.90)
        # Enter Layer 0 starting combat node!
        self.enter_act_node(self.act_map[0][0]["id"])

    def _find_act_node(self, node_id: str) -> dict[str, Any] | None:
        for row in self.act_map:
            for nd in row:
                if nd["id"] == node_id:
                    return nd
        return None

    def get_reachable_node_ids(self) -> set[str]:
        if self.current_node_id is None:
            return {self.act_map[0][0]["id"]} if self.act_map else set()
        cur = self._find_act_node(self.current_node_id)
        return set(cur["next_ids"]) if cur else set()

    def enter_act_node(self, node_id: str) -> None:
        nd = self._find_act_node(node_id)
        if nd is None:
            return
        nd["visited"] = True
        self.current_node_id = node_id
        self.current_layer = int(nd["layer"])
        ntype = nd["type"]
        self.banner_active = None
        if ntype in {"COMBAT", "ELITE", "BOSS"}:
            self._start_wave(int(nd["wave_ref"]))
        elif ntype == "EVENT":
            self._open_liaozhai_event()
        elif ntype == "SHOP":
            owned = {r["id"] for r in self.relics}
            self.shop_stock = generate_shop_stock(self.catalog, owned)
            self.phase = "SHOP"
            self._play_sfx("SFX_CardHover", pitch=1.02, vol=0.8)
        elif ntype == "REST":
            self.phase = "REST"
            self._play_sfx("SFX_ShieldClang", pitch=1.05, vol=0.75)

    def _register_upgraded_card(self, cid: str) -> str:
        if cid.endswith("+") and cid in self.catalog:
            return cid
        base_def = self.catalog.get(cid)
        if not base_def:
            return cid
        up_def = make_upgraded_card(base_def)
        up_id = up_def["card_id"]
        self.catalog[up_id] = up_def
        if cid in self.card_tex_cache and up_id not in self.card_tex_cache:
            self.card_tex_cache[up_id] = self.card_tex_cache[cid]
        return up_id

    def handle_shop_action(self, action_key: str) -> None:
        if self.phase != "SHOP":
            return
        st = self.shop_stock
        if action_key == "LEAVE":
            self.phase = "ACT_MAP"
            return
        if action_key.startswith("CARD_"):
            ci = int(action_key.split("_")[1])
            item = st["cards"][ci]
            if not item["sold"] and self.gold >= item["price"]:
                self.gold -= item["price"]
                item["sold"] = True
                self.master_deck.append(item["card_id"])
                self._play_sfx("SFX_CardPlay", pitch=1.05, vol=0.85)
                self._add_float_text(self.hero_base_loc, f"购得【{item['name_zh']}】!", (1.0, 0.88, 0.34, 1.0), 2.8)
        elif action_key == "RELIC" and st.get("relic") and not st["relic"]["sold"]:
            rel = st["relic"]
            if self.gold >= rel["price"]:
                self.gold -= rel["price"]
                rel["sold"] = True
                self.relics.append({"id": rel["id"], "name": rel["name"], "flash": 1.6})
                self._play_sfx("SFX_ComboCrit", pitch=1.08, vol=0.85)
                self._add_float_text(self.hero_base_loc, f"获秘宝: {rel['name'][:8]}!", (1.0, 0.88, 0.34, 1.0), 2.8)
        elif action_key == "ORE" and not st.get("ore_sold"):
            if self.gold >= st["ore_price"]:
                self.gold -= st["ore_price"]
                st["ore_sold"] = True
                self.forge_ore += 2
                self._play_sfx("SFX_AnvilForge", pitch=1.02, vol=0.85)
        elif action_key == "REMOVE" and not st.get("remove_used") and len(self.master_deck) > 4:
            if self.gold >= st["remove_price"]:
                self.deck_pick_mode = "REMOVE"
                self.deck_pick_return_phase = "SHOP"
                self.phase = "DECK_PICK"
        elif action_key == "UPGRADE" and not st.get("upgrade_used"):
            if self.gold >= st["upgrade_price"]:
                self.deck_pick_mode = "UPGRADE"
                self.deck_pick_return_phase = "SHOP"
                self.phase = "DECK_PICK"

    def handle_deck_pick(self, deck_idx: int) -> None:
        if self.phase != "DECK_PICK" or deck_idx < 0 or deck_idx >= len(self.master_deck):
            return
        cid = self.master_deck[deck_idx]
        if self.deck_pick_mode == "REMOVE":
            self.gold -= self.shop_stock.get("remove_price", 50)
            self.shop_stock["remove_used"] = True
            self.master_deck.pop(deck_idx)
            self._play_sfx("SFX_FireExplosion", pitch=0.95, vol=0.8)
            self._add_float_text(self.hero_base_loc, "已焚毁精简卡组!", (1.0, 0.65, 0.32, 1.0), 2.8)
        elif self.deck_pick_mode in {"UPGRADE", "UPGRADE_FREE"}:
            if cid.endswith("+"):
                self._add_float_text(self.hero_base_loc, "此牌已精炼至+1!", (1.0, 0.72, 0.32, 1.0), 2.5)
                return
            if self.deck_pick_mode == "UPGRADE":
                self.gold -= self.shop_stock.get("upgrade_price", 60)
                self.shop_stock["upgrade_used"] = True
            self.master_deck[deck_idx] = self._register_upgraded_card(cid)
            self._play_sfx("SFX_AnvilForge", pitch=1.10, vol=0.92)
            self._add_float_text(self.hero_base_loc, f"精炼成功: {self.catalog[self.master_deck[deck_idx]]['name_zh']}!", (1.0, 0.90, 0.35, 1.0), 3.0)
        self.deck_pick_mode = None
        self.phase = self.deck_pick_return_phase

    def handle_rest_choice(self, idx: int) -> None:
        if self.phase != "REST":
            return
        if idx == 0:
            if self._is_p14_balanced_release():
                heal_pct = 0.20 if self.calamity_tier >= 2 else 0.28
            else:
                heal_pct = 0.25 if self.calamity_tier >= 2 else 0.42
            heal = int(round(self.hero_max_hp * heal_pct))
            self.hero_hp = min(self.hero_max_hp, self.hero_hp + heal)
            self.hero_display_hp = float(self.hero_hp)
            self._play_sfx("SFX_ShieldClang", pitch=1.06, vol=0.85)
            self._add_float_text(self.hero_base_loc, f"灵泉回春 +{heal}生命!", (0.45, 0.98, 0.68, 1.0), 3.0)
            self.phase = "ACT_MAP"
        else:
            self.deck_pick_mode = "UPGRADE_FREE"
            self.deck_pick_return_phase = "ACT_MAP"
            self.phase = "DECK_PICK"

    def shift_card_element(self) -> None:
        """[X] 五行转象 (1费): Cycle hovered/selected hand card element along 木→火→土→金→水 once per turn!"""
        if self.phase != "PLAYER_TURN" or not self.hand:
            return
        if self.shift_used_this_turn:
            self._add_float_text(self.hero_base_loc, "本回合已转行!", (1.0, 0.62, 0.34, 1.0), 2.5)
            return
        if self.energy < 1:
            self._add_float_text(self.hero_base_loc, "转行需1点能量!", (1.0, 0.42, 0.32, 1.0), 2.5)
            return
        idx = self.selected_hand_idx if self.selected_hand_idx is not None else (self.hovered_card_idx if self.hovered_card_idx is not None else 0)
        if idx >= len(self.hand):
            return
        seq = ["WOOD", "FIRE", "EARTH", "METAL", "WATER"]
        cur_el = self.card_elem_overrides.get(idx, self.catalog[self.hand[idx]]["element"])
        nxt_el = seq[(seq.index(cur_el) + 1) % len(seq)] if cur_el in seq else "FIRE"
        self.energy -= 1
        self.shift_used_this_turn = True
        self.card_elem_overrides[idx] = nxt_el
        self._play_sfx("SFX_FrostShatter", pitch=1.08, vol=0.8)
        self._add_float_text(self.hero_base_loc, f"五行转象 -> 【{ELEM_ZH[nxt_el]}行】!", (0.52, 0.96, 1.0, 1.0), 2.8)

    def _has_hex(self, hex_id: str) -> bool:
        return any(h["id"] == hex_id for h in self.hex_augments)

    def _has_relic(self, relic_id: str) -> bool:
        return any(r["id"] == relic_id for r in self.relics)

    def _is_modern_balanced_release(self) -> bool:
        return self.active_release_id.startswith(("rel_p4", "rel_p14", "rel_p15"))

    def _is_p14_balanced_release(self) -> bool:
        return self.active_release_id.startswith(("rel_p14", "rel_p15"))

    def _is_p15_product_release(self) -> bool:
        return self.active_release_id.startswith("rel_p15")

    def _add_max_hp_capped(self, delta: int) -> int:
        """Increase hero_max_hp while enforcing a +25 MaxHP cap in rel_p14* releases."""
        if delta <= 0:
            return 0
        if self._is_p14_balanced_release():
            base_hp = int(getattr(self, "initial_max_hp", 85))
            cap = base_hp + 25
            actual = max(0, min(delta, cap - int(self.hero_max_hp)))
            self.hero_max_hp += actual
            return actual
        self.hero_max_hp += delta
        return delta

    def _trigger_cutin(
        self,
        title: str,
        subtitle: str,
        accent: tuple[float, float, float, float] = (1.0, 0.84, 0.28, 1.0),
        portrait_key: str = "CHAR_Hero",
        duration: float = 0.88,
    ) -> None:
        """Persona / Star Rail-style diagonal character portrait Cut-In flash for big ultimates & combos!"""
        self.cutin_anim = {
            "title": title,
            "subtitle": subtitle,
            "accent": unreal.LinearColor(*accent),
            "portrait": portrait_key,
            "t": 0.0,
            "duration": duration,
        }

    def run_live_500_balance_audit(self) -> None:
        """Call live FastAPI 500-Run CRN Balance Auditor [B] and update the AI Agent Pipeline HUD!"""
        try:
            data = self._post_local_json(BACKEND_AUDIT_URL, {"runs": 500, "seed": 2026}, timeout=8.0)
        except Exception as exc:
            self._add_float_text(self.hero_base_loc, f"审计连接失败({type(exc).__name__})", (1.0, 0.42, 0.32, 1.0), 2.5)
            return
        wr = float(data.get("baseline_win_rate", 0.0))
        score = int(data.get("difficulty_curve_score", 0))
        top_p = (data.get("ai_patch_proposals") or [{}])[0]
        self.agent_telemetry["crn"] = f"500局CRN实测: 通关率{wr:.1%} · 曲线分{score}/100 (SHA {data.get('audit_sha256','')[:8]})"
        self.agent_telemetry["director"] = f"AI策划建议: {top_p.get('action', '数值平衡健康')}"
        self.show_agent_hud = True
        self._play_sfx("SFX_ComboCrit", pitch=1.06, vol=0.85)
        self._add_float_text(self.hero_base_loc, f"500局CRN审计完成! 曲线{score}/100", (0.48, 0.98, 0.76, 1.0), 3.0)

    def _sync_hero_weapon_visuals(self) -> None:
        """Transform Hero's 3D socketed sword scale & glowing blade material as Forge Master tier rises (+0..+5)!"""
        tier = WEAPON_TIERS[min(self.weapon_level, len(WEAPON_TIERS) - 1)]
        if self.hero_sword_actor:
            sc = float(tier["scale"])
            self.hero_sword_actor.set_actor_scale3d(unreal.Vector(sc, sc, sc))
            smc = self._mesh_comp(self.hero_sword_actor)
            m = self._get_mat(tier["mat"])
            if smc and m and smc.get_num_materials() >= 3:
                smc.set_material(2, m)
                if self.weapon_level >= 4:
                    smc.set_material(1, m)

    def upgrade_hero_weapon(self) -> None:
        """Forge Master Anvil Upgrade (+0 -> +5): consumes Rift Ore, evolves 3D sword glow/scale, 20% Crit +2 Jump!"""
        if self.phase != "PLAYER_TURN":
            return
        if self.weapon_level >= len(WEAPON_TIERS) - 1:
            self._add_float_text(self.hero_base_loc, "神兵已达镇岳满阶!", (1.0, 0.88, 0.30, 1.0), 3.0)
            return
        nxt = WEAPON_TIERS[self.weapon_level + 1]
        cost = int(nxt["ore_cost"])
        if self.forge_ore < cost:
            self._play_sfx("SFX_ShieldClang", pitch=0.55, vol=0.7)
            self._add_float_text(self.hero_base_loc, f"矿石不足! 需要{cost}枚", (1.0, 0.42, 0.32, 1.0), 3.0)
            return
        self.forge_ore -= cost
        # 20% Forge Master Critical Success -> Double Upgrade +2 tiers at once!
        is_crit_forge = (random.random() < 0.20) and (self.weapon_level + 2 < len(WEAPON_TIERS))
        jump = 2 if is_crit_forge else 1
        old_lv = self.weapon_level
        self.weapon_level = min(len(WEAPON_TIERS) - 1, self.weapon_level + jump)
        cur_tier = WEAPON_TIERS[self.weapon_level]
        if old_lv < 4 <= self.weapon_level:
            self.max_energy = min(5, self.max_energy + 1)
            self.energy = min(self.max_energy, self.energy + 1)
            self._sync_crystals()
        self._sync_hero_weapon_visuals()

        # High-craft Forging Juice: Anvil hammer pitch scales with tier + molten explosion + shockwave + camera zoom!
        self._play_sfx("SFX_AnvilForge", pitch=0.92 + self.weapon_level * 0.08, vol=1.0)
        self._play_sfx("SFX_ComboCrit", pitch=1.05 + self.weapon_level * 0.06, vol=0.95)
        self.cam_zoom_timer = 0.45
        self.shake_timer = 0.24
        self.shake_strength = 22.0 if is_crit_forge else 15.0
        anvil_loc = self.anvil_actor.get_actor_location() if self.anvil_actor else self.hero_base_loc
        self._spawn_impact_fx(self.hero_base_loc, "PACT_GOLD", big=True)
        self._spawn_impact_fx(anvil_loc, "FIRE", big=is_crit_forge)
        self._trigger_screen_flash(1.0, 0.84, 0.24, 0.32 if is_crit_forge else 0.24)
        self._show_banner("UI_Banner_WeaponForge", 2.4)
        msg = f"神匠大成功连跳+2! {cur_tier['name']}!!" if is_crit_forge else f"锻造进阶! {cur_tier['name']}!"
        self._add_float_text(self.hero_base_loc, msg, (1.0, 0.90, 0.30, 1.0), 3.6 if is_crit_forge else 3.2)

    def tribulation_forge_weapon(self) -> None:
        """引雷渡劫打铁 [T]: High-risk High-reward Tribulation Lightning Forge!
        55% SUCCESS -> +2 weapon tiers & '万剑归宗' 36-dmg all-enemy flying-sword storm!
        45% BACKLASH -> Absorbs lightning wrath: next attack deals x2.5 MEGA CRIT!
        """
        if self.phase != "PLAYER_TURN":
            return
        if self.forge_ore < 2:
            self._play_sfx("SFX_ShieldClang", pitch=0.55, vol=0.7)
            self._add_float_text(self.hero_base_loc, "引雷渡劫需 2 枚矿石!", (1.0, 0.42, 0.32, 1.0), 3.0)
            return
        self.forge_ore -= 2
        anvil_loc = self.anvil_actor.get_actor_location() if self.anvil_actor else self.hero_base_loc
        sky_pt = unreal.Vector(anvil_loc.x, anvil_loc.y, anvil_loc.z + 520.0)
        self._add_lightning_bolt(sky_pt, anvil_loc, (0.82, 0.42, 1.0, 1.0))
        self._add_lightning_bolt(sky_pt, self.hero_base_loc, (1.0, 0.88, 0.35, 1.0))
        self._play_sfx("SFX_ElectroZap", pitch=0.78, vol=1.0)
        self._play_sfx("SFX_AnvilForge", pitch=1.18, vol=1.0)
        self.cam_zoom_timer = 0.50
        self.shake_timer = 0.30
        self.shake_strength = 28.0

        if random.random() < 0.55:
            old_lv = self.weapon_level
            self.weapon_level = min(len(WEAPON_TIERS) - 1, self.weapon_level + 2)
            cur_tier = WEAPON_TIERS[self.weapon_level]
            if old_lv < 4 <= self.weapon_level:
                self.max_energy = min(5, self.max_energy + 1)
                self.energy = min(self.max_energy, self.energy + 1)
                self._sync_crystals()
            self._sync_hero_weapon_visuals()
            self._trigger_screen_flash(0.92, 0.72, 1.0, 0.36)
            self._show_banner("UI_Banner_WeaponForge", 2.8)
            self._trigger_cutin("引雷渡劫大成 · 万剑归宗！", f"神兵连升两阶至 {cur_tier['name']} · 剑雨涤荡全场！", (0.90, 0.56, 1.0, 1.0), "CHAR_Hero", 0.92)
            self._add_float_text(self.hero_base_loc, f"渡劫大成连升+2!! 万剑归宗!!", (1.0, 0.90, 0.28, 1.0), 3.8)
            for enm in self._living_enemies():
                self._add_slash_vfx(enm["base_pos"], "METAL")
                self._add_lightning_bolt(self.hero_base_loc, enm["base_pos"], (1.0, 0.92, 0.38, 1.0))
                self._damage_enemy(enm, 36, "METAL", " 万剑归宗!!", big=True)
            if self.phase != "HEX_CHOICE" and not self._living_enemies():
                self._on_wave_cleared()
        else:
            self.temper_mult = max(self.temper_mult, 2.5)
            self._trigger_screen_flash(0.68, 0.32, 1.0, 0.28)
            self._add_float_text(self.hero_base_loc, "天雷淬心! 下次攻击 ×2.5 暴击!!", (0.86, 0.56, 1.0, 1.0), 3.5)

    def unleash_stolen_skin(self) -> None:
        """画皮夺舍 [Q]: Unleash the stolen Liaozhai demon's signature cursed art once per turn for 0 Energy!"""
        if self.phase != "PLAYER_TURN" or self.stolen_skin is None or self.skin_used_this_turn:
            return
        living = self._living_enemies()
        if not living:
            return
        self.skin_used_this_turn = True
        sk = self.stolen_skin
        sid = sk["id"]
        self._play_sfx("SFX_ComboCrit", pitch=0.88, vol=1.0)
        self._trigger_screen_flash(0.24, 0.92, 0.72, 0.30)
        self._trigger_cutin(f"画皮夺舍 · {sk['name']}！", sk.get("desc", "以妖制妖 · 零费施放妖魔绝技！"), (0.34, 0.98, 0.78, 1.0), "CHAR_PaintedSkin", 0.86)
        self._add_float_text(self.hero_base_loc, f"画皮夺舍: {sk['name']}!!", (0.42, 1.0, 0.80, 1.0), 3.6)

        if sid == "SKIN_PAINTED":
            stolen_shd = sum(e["shield"] for e in living)
            for e in living:
                e["shield"] = 0
            self.hero_shield += max(12, stolen_shd + 8)
            tgt = living[0]
            self._add_slash_vfx(tgt["base_pos"], "WOOD")
            self._damage_enemy(tgt, 18, "WOOD", " 画皮窃盾!!", big=True)
        elif sid == "SKIN_JIANGSHI":
            self.hero_shield += 22
            for e in living:
                self._add_slash_vfx(e["base_pos"], "EARTH")
                self._damage_enemy(e, 14, "EARTH", " 镇尸铁壁!", big=True)
        elif sid == "SKIN_JUDGELU":
            tgt = max(living, key=lambda x: x["hp"])
            cut = max(18, int(round(tgt["hp"] * 0.32)))
            self._add_slash_vfx(tgt["base_pos"], "WATER")
            self._damage_enemy(tgt, cut, "WATER", " 生死簿勾魂!!", big=True)
        elif sid == "SKIN_TREE":
            total_drain = 0
            for e in living:
                self._add_slash_vfx(e["base_pos"], "WOOD")
                self._damage_enemy(e, 18, "WOOD", " 万藤汲魂!", big=True)
                total_drain += 12
            self.hero_hp = min(self.hero_max_hp, self.hero_hp + total_drain)
            self._add_float_text(self.hero_base_loc, f"+{total_drain} 妖藤回春!", (0.42, 1.0, 0.62, 1.0), 3.2)
        else:
            for e in living:
                self._add_slash_vfx(e["base_pos"], "FIRE")
                self._damage_enemy(e, 45, "PACT_GOLD", " 幽冥万魂锤!!", big=True)
        if self.phase != "HEX_CHOICE" and not self._living_enemies():
            self._on_wave_cleared()

    def _add_slash_vfx(self, world_loc: unreal.Vector, element: str) -> None:
        self.slash_vfx.append({"loc": unreal.Vector(world_loc.x, world_loc.y, world_loc.z), "elem": element, "life": 0.42, "max_life": 0.42})
        # Also burst the 3D Nano Banana Additive VFX Plane right in front of the struck target!
        if self.vfx_burst_plane:
            if element == "SHIELD":
                mi_path = f"{MAT_PKG}/MI_VFX_BaguaShield"
            elif element == "FIRE":
                mi_path = f"{MAT_PKG}/MI_VFX_SlashFire"
            elif element in {"WOOD", "WATER", "FROST"}:
                mi_path = f"{MAT_PKG}/MI_VFX_SlashWoodWater"
            else:
                mi_path = f"{MAT_PKG}/MI_VFX_SlashMetal"
            m = self._get_mat(mi_path)
            if m:
                self.vfx_burst_plane.static_mesh_component.set_material(0, m)
            self.vfx_burst_loc = unreal.Vector(world_loc.x, world_loc.y + 52.0, max(165.0, world_loc.z + 24.0))
            self.vfx_burst_plane.set_actor_location(self.vfx_burst_loc, False, False)
            self.vfx_burst_timer = 0.40

    def toggle_bgm(self) -> None:
        """Toggle looping Lanruo Temple Guqin & Xiao BGM [M]."""
        self.bgm_muted = not self.bgm_muted
        if self.bgm_comp:
            try:
                self.bgm_comp.set_volume_multiplier(0.0 if self.bgm_muted else 0.26)
            except Exception:
                pass
        self._add_float_text(
            self.hero_base_loc,
            "古琴配乐: 已静音 [M]" if self.bgm_muted else "古琴配乐: 已开启 [M]",
            (0.92, 0.86, 0.62, 1.0),
            2.4,
        )

    def bagua_mulligan_hand(self) -> None:
        """Once-per-turn Bagua Hand Mulligan [V]: redraw entire hand to smoothly chase Wu Xing Sheng combos + gain +5 Bagua Shield!"""
        if self.phase != "PLAYER_TURN" or self.flying_card is not None:
            return
        if self.mulligan_used_this_turn:
            self._play_sfx("SFX_ShieldClang", pitch=0.58, vol=0.65)
            self._add_float_text(self.hero_base_loc, "本回合已换牌!", (1.0, 0.56, 0.32, 1.0), 2.8)
            return
        self.mulligan_used_this_turn = True
        self.entangled_card_idx = None  # Bagua Mulligan cleanly cuts away Tree Demon vine entanglement!
        self.selected_hand_idx = None
        self.fusion_mode = False
        self.fusion_first_idx = None
        draw_n = max(5, len(self.hand))
        self.discard_pile.extend(self.hand)
        self.hand = []
        self._draw_cards(draw_n)
        self.hero_shield += 5 + (6 if self._has_relic("BRONZE_BAGUA") else 0)
        self.manual_retain_idx = None
        self.card_elem_overrides = {}
        self._play_sfx("SFX_CardHover", pitch=1.18, vol=0.95)
        self._play_sfx("SFX_ShieldClang", pitch=1.22, vol=0.75)
        self._add_slash_vfx(self.hero_base_loc, "SHIELD")
        self._add_float_text(self.hero_base_loc, "八卦易位换牌! +5护盾", (0.45, 0.96, 0.88, 1.0), 3.0)

    def _sync_bagua_orbs(self) -> None:
        """Light up & raise the 5 real 3D Wu Xing Altar Orbs on the Bagua playmat according to self.bagua_chain!"""
        orb_mats = {
            "WOOD": f"{MAT_PKG}/MI_JadeWood",
            "FIRE": f"{MAT_PKG}/MI_GlowMolten",
            "EARTH": f"{MAT_PKG}/MI_GlowAmber",
            "METAL": f"{MAT_PKG}/MI_ForgeDivine",
            "WATER": f"{MAT_PKG}/MI_CrystalOn",
        }
        off_mat = self._get_mat(f"{MAT_PKG}/MI_CrystalOff")
        lit_set = set(self.bagua_chain)
        for el, orb in self.wx_orbs.items():
            if not orb:
                continue
            loc = orb.get_actor_location()
            if el in lit_set:
                m = self._get_mat(orb_mats[el])
                if m:
                    orb.static_mesh_component.set_material(0, m)
                orb.set_actor_location(unreal.Vector(loc.x, loc.y, 44.0), False, False)
                orb.set_actor_scale3d(unreal.Vector(0.58, 0.58, 0.58))
            else:
                if off_mat:
                    orb.static_mesh_component.set_material(0, off_mat)
                orb.set_actor_location(unreal.Vector(loc.x, loc.y, 14.0), False, False)
                orb.set_actor_scale3d(unreal.Vector(0.32, 0.32, 0.32))

    def _advance_bagua_chain(self, elem: str) -> None:
        """Advance the Bagua Pentagram Wu Xing Chain!
        Hit 3 consecutive Sheng nodes (三才生生阵) -> 3-stage Balatro-style escalating lightning barrage (25 -> 55 -> 110)!
        Hit 5 (五行圆满大阵) -> 5-stage full-screen Annihilation (50 -> 100 -> 180 -> 300 -> 500)!
        """
        if elem == "PACT_GOLD":
            # Wildcard Taiji automatically advances the Sheng chain by 1!
            next_el = WX_SHENG[self.bagua_chain[-1]][0] if self.bagua_chain else "WOOD"
            self.bagua_chain.append(next_el)
        elif elem in {"WOOD", "FIRE", "EARTH", "METAL", "WATER"}:
            if not self.bagua_chain:
                self.bagua_chain = [elem]
            elif WX_SHENG[self.bagua_chain[-1]][0] == elem:
                self.bagua_chain.append(elem)
            elif elem not in self.bagua_chain:
                # Forgiving combo start: reset to new element unless it extends Sheng
                self.bagua_chain = [elem]
        self._sync_bagua_orbs()

        n = len(self.bagua_chain)
        is_p4 = self._is_modern_balanced_release()
        if n == 3:
            self.stats["bagua_triggers"] += 1
            if not is_p4:
                self.energy = min(self.max_energy + 1, self.energy + 1)
                self._sync_crystals()
            self._trigger_cutin("三才生生大阵 · 天雷连爆！", "木→火→土→金→水 顺生三连引发天地共鸣", (1.0, 0.86, 0.28, 1.0), "CHAR_Hero", 0.85)
            self._add_float_text(unreal.Vector(0, 0, 120), "三才生生大阵!! 连爆启动!!", (1.0, 0.88, 0.25, 1.0), 3.8)
            dmg_seq3 = [5, 7, 9] if is_p4 else [14, 22, 34]
            for idx, (dmg_v, el_k) in enumerate(zip(dmg_seq3, self.bagua_chain)):
                self.bagua_barrage_queue.append({"dmg": dmg_v, "elem": el_k, "step": idx + 1, "label": f"三才连爆 #{idx+1}!!"})
            self.bagua_barrage_timer = 0.05
        elif n >= 5:
            self.stats["bagua_triggers"] += 1
            self.energy = min(self.max_energy + (1 if is_p4 else 2), self.energy + (1 if is_p4 else 2))
            self._sync_crystals()
            self._trigger_cutin("五行圆满大阵 · 诛邪灭世！", "五德终始圆融归一 · 五段毁灭天雷齐发！", (1.0, 0.92, 0.36, 1.0), "CHAR_Hero", 0.96)
            self._add_float_text(unreal.Vector(0, 0, 140), "五行圆满大阵!! 天地灭杀!!", (1.0, 0.94, 0.42, 1.0), 4.2)
            dmg_seq5 = [7, 9, 11, 13, 15] if is_p4 else [22, 34, 48, 65, 85]
            for idx, (dmg_v, el_k) in enumerate(zip(dmg_seq5, self.bagua_chain[:5])):
                self.bagua_barrage_queue.append({"dmg": dmg_v, "elem": el_k, "step": idx + 1, "label": f"五行圆满 #{idx+1}!!"})
            self.bagua_barrage_timer = 0.05
            self.bagua_chain = []
            self._sync_bagua_orbs()

    def _step_bagua_barrage(self, dt: float) -> None:
        if self.phase in {"DEFEAT", "VICTORY"}:
            self.bagua_barrage_queue = []
            return
        if not self.bagua_barrage_queue:
            return
        self.bagua_barrage_timer -= dt
        if self.bagua_barrage_timer > 0.0:
            return
        living = self._living_enemies()
        if not living:
            self.bagua_barrage_queue = []
            # An early barrage hit can defeat the last enemy before the queue ends.
            if self.phase == "HEX_CHOICE":
                self.hex_return_phase = "WAVE_CLEAR"
            elif self.phase not in {"VICTORY", "DEFEAT", "REWARD"}:
                self._on_wave_cleared()
            return
        hit = self.bagua_barrage_queue.pop(0)
        orb = self.wx_orbs.get(hit["elem"])
        src_loc = orb.get_actor_location() if orb else unreal.Vector(0, 0, 120)
        self._play_sfx("SFX_ComboCrit", pitch=0.92 + hit["step"] * 0.14, vol=1.0)
        self._trigger_screen_flash(1.0, 0.82, 0.28, 0.20)
        for enm in living:
            self._add_lightning_bolt(src_loc, enm["base_pos"], (1.0, 0.86, 0.28, 1.0))
            self._add_slash_vfx(enm["base_pos"], hit["elem"])
            self._damage_enemy(enm, hit["dmg"], hit["elem"], f" {hit['label']}", big=True)
        self.bagua_barrage_timer = 0.22
        if not self.bagua_barrage_queue and self.phase != "HEX_CHOICE" and not self._living_enemies():
            self._on_wave_cleared()

    def _trigger_hex_choice(self, reason: str, return_phase: str) -> bool:
        """Open LOL Hextech ARAM style 3-choice augment selector (weighted Silver/Gold/Prismatic)."""
        owned_ids = {h["id"] for h in self.hex_augments}
        pool = [h for h in HEXTECH_AUGMENTS if h["id"] not in owned_ids]
        if len(pool) < 3:
            return False
        # Ensure thrilling rarity variety (guarantee at least 1 Gold or Prismatic option!)
        hi_pool = [h for h in pool if h["tier"] in {"PRISMATIC", "GOLD"}]
        picks: list[dict[str, Any]] = []
        if hi_pool:
            p0 = random.choice(hi_pool)
            picks.append(p0)
            rem = [h for h in pool if h["id"] != p0["id"]]
            picks.extend(random.sample(rem, 2))
        else:
            picks = random.sample(pool, 3)
        random.shuffle(picks)
        self.hex_choices = picks
        self.hex_trigger_reason = reason
        self.hex_return_phase = return_phase
        self.phase = "HEX_CHOICE"
        self.hovered_hex_idx = None
        self._play_sfx("SFX_ComboCrit", pitch=1.18, vol=1.0)
        self._trigger_screen_flash(0.72, 0.42, 1.0, 0.30)
        self._show_banner("UI_Banner_HexDrop", 999.0)
        return True

    def _pick_hex_augment(self, idx: int) -> None:
        if self.phase != "HEX_CHOICE" or idx < 0 or idx >= len(self.hex_choices):
            return
        aug = self.hex_choices[idx]
        self.hex_augments.append(aug)
        self.hex_choices = []
        self.banner_active = None
        self._play_sfx("SFX_AnvilForge", pitch=1.16, vol=1.0)
        self._play_sfx("SFX_ComboCrit", pitch=1.24, vol=0.9)
        self._spawn_impact_fx(self.hero_base_loc, "PACT_GOLD", big=True)
        self._trigger_screen_flash(0.88, 0.65, 1.0, 0.26)
        self._add_float_text(self.hero_base_loc, f"获得剑铭: {aug['name']}!", (0.95, 0.78, 1.0, 1.0), 3.4)

        # Immediate passive effects
        if aug["id"] == "HEX_GOLDEN_START":
            self.max_energy = min(5, self.max_energy + 1)
            self.energy = min(self.max_energy, self.energy + 1)
            self._sync_crystals()
            self._draw_cards(1)
        elif aug["id"] == "HEX_IRON_WALL":
            self.hero_shield += 12

        # Resume seamlessly!
        if self.hex_return_phase == "WAVE_CLEAR":
            self._finish_wave_clear_transition()
        else:
            self.phase = self.hex_return_phase

    def _grant_xp_and_loot(self, enm: dict[str, Any]) -> bool:
        """Grant XP, Rift Ore & roll LOL Hextech drop on enemy kill; returns True if HEX_CHOICE opened."""
        xp_gain = int(enm.get("xp", 35))
        ore_gain = int(enm.get("ore", 1))
        self.forge_ore += ore_gain
        self.hero_xp += xp_gain
        self._add_float_text(
            unreal.Vector(enm["base_pos"].x, enm["base_pos"].y, enm["base_pos"].z + 95.0),
            f"+{xp_gain}经验  +{ore_gain}矿石",
            (0.68, 0.94, 1.0, 1.0),
            2.8,
        )
        if enm.get("skin_skill"):
            self.stolen_skin = dict(enm["skin_skill"])
            self.skin_used_this_turn = False
            self.stats["skins_stolen"] += 1
            self._add_float_text(self.hero_base_loc, f"剥获妖皮: {self.stolen_skin['name']} [Q]!", (0.42, 1.0, 0.80, 1.0), 3.0)
        self.stats["enemies_slain"] += 1
        is_p4 = self._is_modern_balanced_release()
        is_p14 = self._is_p14_balanced_release()
        leveled_up = False
        while self.hero_xp >= self.hero_xp_next:
            self.hero_xp -= self.hero_xp_next
            self.hero_level += 1
            xp_mult = 1.85 if is_p14 else (1.75 if is_p4 else 1.45)
            self.hero_xp_next = int(self.hero_xp_next * xp_mult)
            mhp_inc = 3 if is_p14 else (4 if is_p4 else 10)
            self._add_max_hp_capped(mhp_inc)
            heal_inc = 4 if is_p14 else (6 if is_p4 else 20)
            self.hero_hp = min(self.hero_max_hp, self.hero_hp + heal_inc)
            leveled_up = True

        # Determine return phase: if all enemies dead -> WAVE_CLEAR, else stay in PLAYER_TURN!
        ret_phase = "WAVE_CLEAR" if not self._living_enemies() else "PLAYER_TURN"
        if self.tutorial.is_active:
            return False
        allow_hex = bool(((self.level_spec or {}).get("reward_config") or {}).get("grant_hex_on_level_up", True))
        if leveled_up and allow_hex and (not is_p4 or len(self.hex_augments) < 2):
            heal_lbl = "+6生命!" if is_p4 else "+20生命!"
            self._add_float_text(self.hero_base_loc, f"英雄升级 Lv.{self.hero_level}! {heal_lbl}", (1.0, 0.92, 0.35, 1.0), 3.6)
            return self._trigger_hex_choice(f"英雄升至 Lv.{self.hero_level} · 必选剑铭强化！", ret_phase)

        # Small惊喜概率 drop on kill (in Phase 4B: only elites drop Hextech, capped at 2 total)
        drop_chance = (0.35 if enm.get("elite") else 0.0) if is_p4 else (0.65 if enm.get("elite") else 0.28)
        if (not is_p4 or len(self.hex_augments) < 2) and random.random() < drop_chance:
            return self._trigger_hex_choice(f"击败【{enm['name']}】惊喜掉落剑铭棱彩球！", ret_phase)
        return False

    def _start_wave(self, idx: int) -> None:
        self.wave_idx = idx
        self.turn_num = 1
        self.phase = "PLAYER_TURN"
        self.selected_hand_idx = None
        self.flying_card = None
        self.hero_dash = None
        self.enemy_turn_queue = []
        self.judge_mark_turns = 0
        self.entangled_card_idx = None
        if self._has_relic("THUNDER_SEAL"):
            self.forge_charge = 3

        # Bounded AI Director [0.80, 1.25] adapts Wave 2 & 3 based on remaining Hero HP!
        if idx > 0:
            hp_ratio = self.hero_hp / max(1, self.hero_max_hp)
            self.director_scale = max(0.85, min(1.25, round(0.88 + hp_ratio * 0.34, 2)))
            self.agent_telemetry["director"] = (
                f"有界DDA [0.80..1.25] -> 第{idx+1}波难度 {self.director_scale:.2f}x (英雄血量 {int(hp_ratio*100)}%)"
            )

        for slot_k, e_act in self.enemy_actors.items():
            if e_act:
                e_act.set_actor_location(unreal.Vector(340.0, 0.0, -520.0), False, False)
            ped = self.enemy_pedestals.get(slot_k)
            if ped:
                ped.set_actor_location(unreal.Vector(340.0, 0.0, -520.0), False, False)

        waves_src = self.active_waves or WAVES_CONFIG
        wave_cfg = waves_src[min(max(0, idx), len(waves_src) - 1)]
        spec_enemy_pos: dict[int, tuple[float, float, float]] = {}
        for esp in (self.level_spec or {}).get("enemy_spawns") or []:
            pos_d = esp.get("position") or {}
            if esp.get("enemy_slot") is not None and all(k in pos_d for k in ("x", "y", "z")):
                spec_enemy_pos[int(esp["enemy_slot"])] = (
                    float(pos_d["x"]),
                    float(pos_d["y"]),
                    float(pos_d["z"]),
                )
        self.wave_quote = str(wave_cfg.get("lore_quote", ""))
        self.wave_quote_timer = 7.5 if self.wave_quote else 0.0
        self.wave_unlock_hint = str(wave_cfg.get("unlock_hint", ""))
        self.wave_unlock_timer = 8.5 if (idx > 0 and self.wave_unlock_hint) else 0.0
        self.enemies = []
        wave_specs = list(wave_cfg["enemies"])
        # Phase 13: In real UE 5.9 2.5D runtime (or explicit Phase 13 test flag), Wave 1 Slot 0 is our benchmark ordinary demon 「荒祠狐魅」!
        if idx == 0 and (not self.tutorial.is_active) and (getattr(self, "enable_phase13_fox", False) or (getattr(self, "p13_stage", None) is not None and getattr(self.p13_stage, "has_fox_rig", False))):
            fox_spec = {
                "slot": 0,
                "name": "荒祠狐魅",
                "story": "《荒祠》",
                "mat": f"{MAT_PKG}/MI_P13_FoxSpirit_Anim",
                "sprite_mi": f"{MAT_PKG}/MI_P13_FoxSpirit_Anim",
                "hp": 38,
                "shield": 0,
                "atk": 8,
                "element": "FIRE",
                "weakness": "WATER",
                "initial_statuses": ["FIRE"],
                "stagger": 2,
                "xp": 38,
                "ore": 2,
                "skin_skill": {"id": "SKIN_FOX_FIRE", "name": "狐魅·青灯妖火", "desc": "召青白狐火焚敌18火伤并叠灼烧+6!"},
                "base_pos": [126.0, 10.0, 174.0],
            }
            if wave_specs:
                wave_specs[0] = fox_spec
            else:
                wave_specs = [fox_spec]
            self.wave_quote = "荒祠夜冷残灯青，一缕狐火照孤庭。"
        for spec in wave_specs:
            slot = spec["slot"]
            e_act = self.enemy_actors.get(slot)
            ped = self.enemy_pedestals.get(slot)
            bx, by, bz = spec_enemy_pos.get(slot, tuple(spec["base_pos"]))
            is_hd25d = bool(e_act and not hasattr(e_act, "skeletal_mesh_component"))
            is_boss = ("BOSS" in spec["name"])
            stand_z = (232.0 if is_boss else 176.0) if is_hd25d else bz
            base_sc = (4.45 if is_boss else 3.30) if is_hd25d else 1.35
            cal = CALAMITY_TIERS[min(self.calamity_tier, len(CALAMITY_TIERS) - 1)]
            scaled_hp = int(round(spec["hp"] * self.director_scale * float(cal["hp_mul"])))
            threat_scale = 1.35 if self.d2_balance and not self.tutorial.is_active else 1.0
            scaled_atk = int(round(spec["atk"] * float(cal["atk_mul"]) * threat_scale))
            scaled_shd = int(spec["shield"]) + int(cal["extra_shield"])
            scaled_stag = int(spec.get("stagger", 2)) + int(cal["extra_stagger"])
            if ped:
                ped.set_actor_location(unreal.Vector(bx, by, 0.5), False, False)
            if e_act:
                mc = self._mesh_comp(e_act)
                mat_path = spec.get("sprite_mi") if is_hd25d and spec.get("sprite_mi") else spec["mat"]
                mat = self._get_mat(mat_path)
                if mc and mat and mc.get_num_materials() > 0:
                    mc.set_material(0, mat)
                if is_hd25d:
                    e_act.set_actor_location(unreal.Vector(bx, by, stand_z), False, False)
                    e_act.set_actor_rotation(unreal.Rotator(roll=76.0, pitch=0.0, yaw=0.0), False)
                    e_act.set_actor_scale3d(unreal.Vector(base_sc, base_sc, 1.0))
                else:
                    brass_m = self._get_mat(f"{MAT_PKG}/MI_GlowMolten" if is_boss else f"{MAT_PKG}/MI_BurnishedBrass")
                    if mc and brass_m and mc.get_num_materials() > 1:
                        mc.set_material(1, brass_m)
                    e_act.set_actor_location(unreal.Vector(bx, by, bz), False, False)
                    e_act.set_actor_rotation(unreal.Rotator(0.0, 0.0, 90.0), False)
                    self._play_char_anim(e_act, self.anim_idle, True)
            self.enemies.append(
                {
                    "slot": slot,
                    "label": f"ENEMY_SLOT_{slot}",
                    "name": spec["name"],
                    "story": spec.get("story", ""),
                    "skin_skill": spec.get("skin_skill"),
                    "is_hd25d": is_hd25d,
                    "base_scale": base_sc,
                    "base_mat": spec.get("sprite_mi") if is_hd25d and spec.get("sprite_mi") else spec["mat"],
                    "hp": scaled_hp,
                    "display_hp": float(scaled_hp),
                    "max_hp": scaled_hp,
                    "shield": scaled_shd,
                    "atk": scaled_atk,
                    "element": spec.get("element", "WOOD"),
                    "weakness": spec.get("weakness", "METAL"),
                    "stagger": scaled_stag,
                    "max_stagger": scaled_stag,
                    "elite": bool(spec.get("elite", False)),
                    "xp": int(spec.get("xp", 35)),
                    "ore": int(spec.get("ore", 1)),
                    "broken": False,
                    "burn_stacks": 0,
                    "statuses": list(spec.get("initial_statuses", [])),
                    "base_pos": unreal.Vector(bx, by, stand_z),
                    "recoil": 0.0,
                    "lunge": 0.0,
                    "anim_timer": 0.0,
                    "death_timer": 0.0,
                    "intent_type": "ATK",
                    "intent_val": scaled_atk,
                }
            )

        self.draw_pile = list(self.master_deck)
        random.shuffle(self.draw_pile)
        # Wave 1 Turn 1 Onboarding Guarantee (respecting LevelSpec encounter_config)
        guar_w1 = bool(((self.level_spec or {}).get("encounter_config") or {}).get("guaranteed_wave1_shield_and_attack", True))
        if idx == 0 and guar_w1:
            self.draw_pile = select_wave1_guaranteed_cards(self.draw_pile)
        self.hand = []
        self.discard_pile = []
        self.boss_enraged = False
        self.boss_blood_moon_active = False
        self.boss_blood_moon_suppressed = False
        self.phase6_fire_refund_used = False
        self.phase6_woodwater_proc_used = False
        self.phase7_metal_procs_this_turn = 0
        self.phase7_build_telemetry: dict[str, int] = {"metal_shatter": 0, "fire_refund": 0, "woodwater_sustain": 0, "blood_moon_suppressed": 0, "earth_thorns_proc": 0}
        self.phase6_route_history: list[dict[str, Any]] = []
        self.dev_overlay_enabled: bool = False
        self.current_bgm_track: str = "BGM_LanruoTemple"
        self.audio_event_log: list[dict[str, Any]] = []
        self.earth_thorns_vfx: list[dict[str, Any]] = []
        self.anim_mid_cache: dict[int, Any] = {}
        self.anim_state_telemetry: dict[str, list[int]] = {"hero": [], "treedemon": [], "boss": []}
        self._load_phase10_audio_assets()
        try:
            _mf = unreal.load_asset(f"{TEX_PKG}/T_ENV_DeepMountain_MidFrame")
            if _mf is not None:
                self.ui_tex_cache["ENV_DeepMountain_MidFrame"] = _mf
        except Exception:
            pass
        # Phase 9: Hide out-of-style low-poly gold chest during combat & switch 3 unified ink-wash chapter backdrops!
        if self.reward_altar_actor is not None:
            try:
                self.reward_altar_actor.set_actor_hidden_in_game(True)
            except Exception:
                pass
        is_nether = (self.wave_idx >= 3) and (not self.tutorial.is_active)
        is_mist = (self.wave_idx == 2) and (not self.tutorial.is_active)
        is_boss_wave = any("BOSS" in str(e.get("name", "")) for e in self.enemies)
        # Clear any lingering celebration/level-up banners from prior wave so new combat opens clean!
        self.banner_active = None
        self.banner_timer = 0.0
        self.cutin_anim = None
        if hasattr(self, "_switch_bgm_state"):
            bgm_key = (
                "BOSS_P2" if self.boss_blood_moon_active
                else ("BOSS_P1" if is_boss_wave else ("ELITE" if is_mist else "NORMAL"))
            )
            self._switch_bgm_state(bgm_key)
        if getattr(self, "p13_stage", None) is not None:
            self.p13_stage.setup_camera_and_stage()
            self.p13_stage.rebuild_enemies(self.enemies)
        bg_act = self.actors.get("BG_LiaozhaiLanruoTemple") or self.actors.get("BG_LanruoCourtyardWall")
        if bg_act is not None:
            mc_bg = self._mesh_comp(bg_act)
            bg_mat_path = (
                f"{MAT_PKG}/MI_BG_BlackMountainShrine" if is_nether
                else (f"{MAT_PKG}/MI_BG_DeepMountainMist" if is_mist else f"{MAT_PKG}/MI_BG_LiaozhaiLanruoTemple")
            )
            target_bg_mat = self._get_mat(bg_mat_path) or self._get_mat(f"{MAT_PKG}/MI_BG_LiaozhaiLanruoTemple")
            if mc_bg and target_bg_mat and mc_bg.get_num_materials() > 0:
                try:
                    mc_bg.set_material(0, target_bg_mat)
                except Exception:
                    pass
        for cl in getattr(self, "candle_lights", []):
            if cl is not None:
                try:
                    plc = cl.point_light_component
                    plc.set_light_color(
                        unreal.LinearColor(0.95, 0.28, 0.24, 1.0) if is_nether else unreal.LinearColor(1.0, 0.78, 0.42, 1.0)
                    )
                except Exception:
                    pass
        self._apply_phase12_stage_atmosphere(boss_phase2=False)
        self.fusion_used_this_combat = False
        self.fusion_preview_pair = None
        self._begin_player_turn()

    def _roll_enemy_intents(self) -> None:
        is_p4 = self._is_modern_balanced_release() and (not self.tutorial.is_active)
        is_p15 = self._is_p15_product_release() and (not self.tutorial.is_active)
        for enm in self.enemies:
            if enm["hp"] <= 0:
                continue
            if getattr(self, "d2_balance", False) and "黑山" in enm["name"]:
                cycle = (self.turn_num - 1) % 3
                enm["intent_type"] = ("GUARD", "HEAVY", "ATTACK")[cycle]
                enm["intent_val"] = (10, max(30, enm["atk"] + 12), max(8, enm["atk"] - 5))[cycle]
                enm["boss_charge_window"] = cycle == 1
                if cycle == 1 and not enm.get("broken"):
                    enm["stagger"] = min(int(enm.get("max_stagger", 2)), 2)
            elif is_p15 and "BOSS" in enm["name"]:
                cycle = self.turn_num % 3
                p2 = bool(enm.get("phase2_triggered", enm["hp"] < enm["max_hp"] * 0.5))
                if cycle == 2:
                    enm["intent_type"] = "HEAVY"
                    enm["intent_val"] = enm["atk"] + (16 if p2 else 12)
                    enm["boss_charge_window"] = True
                elif cycle == 0 and p2:
                    enm["intent_type"] = "MULTI_HIT"
                    enm["intent_val"] = max(12, int(round(enm["atk"] * 0.55)))
                    enm["boss_charge_window"] = False
                else:
                    enm["intent_type"] = "ATTACK"
                    enm["intent_val"] = enm["atk"]
                    enm["boss_charge_window"] = False
            elif ("BOSS" in enm["name"] or enm.get("elite")) and self.turn_num % 2 == 0:
                enm["intent_type"] = "HEAVY"
                enm["intent_val"] = enm["atk"] + (12 if "BOSS" in enm["name"] else 7)
            elif is_p4 and "镜妖" in enm["name"] and self.turn_num % 2 == 0:
                enm["intent_type"] = "MIRROR_WARD"
                enm["intent_val"] = 6
            elif is_p4 and "画皮" in enm["name"] and self.turn_num % 3 == 2:
                enm["intent_type"] = "HEAVY"
                enm["intent_val"] = enm["atk"] + 6
            elif is_p4 and "纸人" in enm["name"] and self.turn_num % 3 == 2:
                enm["intent_type"] = "CURSE_PAPER"
                enm["intent_val"] = 4
            elif "狐魅" in enm["name"]:
                enm["intent_type"] = "FOX_FIRE"
                enm["intent_val"] = enm["atk"] + (2 if self.turn_num % 2 == 0 else 0)
                if getattr(self, "p13_stage", None) is not None:
                    self.p13_stage.set_fox_observe(enm["slot"], trigger_audio=(self.turn_num > 1))
            elif (self.turn_num + enm["slot"]) % 3 == 0:
                enm["intent_type"] = "GUARD"
                enm["intent_val"] = 14 if enm.get("elite") else 10
            else:
                enm["intent_type"] = "ATK"
                enm["intent_val"] = enm["atk"]

    def resolve_map_route_node(self, node_type: str) -> dict[str, Any]:
        """Phase 6 Stage C: Real gameplay consequences for 10-layer Roguelike map nodes."""
        nt = str(node_type).upper()
        outcome: dict[str, Any] = {"node_type": nt}
        if nt == "ELITE":
            self.gold += 25
            self.hero_max_hp += 4
            self.hero_hp = min(self.hero_max_hp, self.hero_hp + 4)
            outcome.update({"gold_gain": 25, "max_hp_gain": 4})
        elif nt == "EVENT":
            # Blood-Pact Risk/Reward: sacrifice 6 HP for +18 gold and +1 weapon forge level!
            self.hero_hp = max(1, self.hero_hp - 6)
            self.gold += 18
            self.forge_level += 1
            outcome.update({"hp_cost": 6, "gold_gain": 18, "forge_level": self.forge_level})
        elif nt == "SPRING":
            before = self.hero_hp
            self.hero_hp = min(self.hero_max_hp, self.hero_hp + 22)
            pill_qty = 0
            if isinstance(self.bag_items, list):
                for it in self.bag_items:
                    if isinstance(it, dict) and ("HEAL" in str(it.get("id", "")).upper() or "回春" in str(it.get("name", ""))):
                        it["qty"] = int(it.get("qty", 0)) + 1
                        pill_qty = it["qty"]
                        break
            elif isinstance(self.bag_items, dict):
                self.bag_items["HEAL_PILL"] = self.bag_items.get("HEAL_PILL", 0) + 1
                pill_qty = self.bag_items["HEAL_PILL"]
            outcome.update({"healed": self.hero_hp - before, "heal_pill_count": pill_qty})
        elif nt == "SHOP":
            if self.gold >= 15:
                self.gold -= 15
                self.forge_level += 1
                outcome.update({"gold_spent": 15, "forge_level": self.forge_level})
            else:
                outcome.update({"gold_spent": 0, "note": "INSUFFICIENT_GOLD"})
        self.phase6_route_history.append(outcome)
        self._emit_combat_event("PHASE6_MAP_NODE_RESOLVED", **outcome)
        return outcome

    def _begin_player_turn(self) -> None:
        if getattr(self, "d2_balance", False):
            self.d2_previous_element = ""
            self.d2_last_element = ""
        self.phase = "PLAYER_TURN"
        self.boss_blood_moon_suppressed = False
        self.phase6_fire_refund_used = False
        self.phase6_woodwater_proc_used = False
        self.phase7_metal_procs_this_turn = 0
        has_xiaoqian = any(c["id"] == "XIAOQIAN" for c in self.companions)
        if self._is_p14_balanced_release():
            bonus_en = 1 if (has_xiaoqian and self.turn_num == 1) else 0
        else:
            bonus_en = 1 if has_xiaoqian else 0
        self.energy = self.max_energy + bonus_en
        self.hero_shield = 10 if (self._has_relic("TAIJI_MIRROR") and self.turn_num == 1) else 0
        self.hero_thorns = 0
        self.first_strike_used_this_turn = False
        self.shift_weak_next = False
        self.shift_used_this_turn = False
        self.card_elem_overrides = {}
        self.manual_retain_idx = None
        self.combo_mult = 1.0
        self.temper_mult = 1.0
        self.reaction_refunds = 0
        self.fire_played_this_turn = False
        self.skin_used_this_turn = False
        self.mulligan_used_this_turn = False
        self.wallwalk_used_this_turn = False
        self.cards_played_this_turn = 0
        self.echo_used_this_turn = False
        self.selected_hand_idx = None
        self.fusion_mode = False
        self.fusion_first_idx = None
        self.last_turn_elements = []
        # Judge Lu Death Ledger countdown (破防陆判即可撕毁生死簿!)
        if self.judge_mark_turns > 0:
            self.judge_mark_turns -= 1
            if self.judge_mark_turns == 0:
                self.hero_hp = max(1, self.hero_hp - 16)
                self.hero_recoil = 1.0
                if getattr(self, "p13_stage", None) is not None:
                    self.p13_stage.trigger_hero_action("HIT_REACT")
                self._play_sfx("SFX_EnemyHit", pitch=0.88, vol=0.95)
                self._add_float_text(self.hero_base_loc, "生死簿勾魂 -16命!!", (0.95, 0.25, 0.35, 1.0), 3.4)
        # Recover any broken enemies into fresh stagger diamonds at start of new turn!
        for enm in self.enemies:
            if enm["hp"] > 0 and enm.get("broken"):
                enm["broken"] = False
                enm["stagger"] = enm["max_stagger"]
        if self._has_hex("HEX_IRON_WALL"):
            self.hero_shield += 12
            self._add_float_text(self.hero_base_loc, "剑铭重甲 +12护盾!", (0.52, 0.90, 1.0, 1.0), 2.8)
        for rel in self.relics:
            if rel["id"] == "FROST_AEGIS":
                self.hero_shield += 6
                rel["flash"] = 1.3
                self._add_float_text(self.hero_base_loc, "遗物触发 +6护盾!", (0.45, 0.92, 1.0, 1.0), 2.8)
            elif rel["id"] == "JADE_URN":
                urn_shd = 5 if self._is_p14_balanced_release() else 10
                self.hero_shield += urn_shd
                rel["flash"] = 1.3
                self._add_float_text(self.hero_base_loc, f"白玉骨灰坛 +{urn_shd}护盾!", (0.48, 0.98, 0.82, 1.0), 2.8)
        self._roll_enemy_intents()
        draw_n = 5 + (1 if self._has_hex("HEX_GOLDEN_START") else 0) + (1 if self._has_relic("LINGLONG_HEART") else 0)
        # Keep retained cards already in self.hand and top up to draw_n!
        need_draw = max(1, draw_n - len(self.hand))
        self._draw_cards(need_draw)
        # If Tree Demon entangled Hero last turn, lock 1 random card with vine tangle (+1 cost until played or [V]!)
        if self.entangled_card_idx == -1 and self.hand:
            self.entangled_card_idx = random.randrange(len(self.hand))
            self._add_float_text(self.hero_base_loc, "老槐藤蔓缠绕手牌(+1费,按[V]可解)!", (0.35, 0.92, 0.50, 1.0), 2.7)
        else:
            self.entangled_card_idx = None
        self._sync_crystals()

    def _draw_cards(self, count: int) -> None:
        for _ in range(count):
            if len(self.hand) >= 7:
                break
            if not self.draw_pile:
                if not self.discard_pile:
                    break
                self.draw_pile = list(self.discard_pile)
                self.discard_pile = []
                random.shuffle(self.draw_pile)
            idx_new = len(self.hand)
            self.hand.append(self.draw_pile.pop())
            while len(self.card_draw_anim) <= idx_new:
                self.card_draw_anim.append(1.0)
            self.card_draw_anim[idx_new] = 0.0  # Triggers smooth draw slide-in animation!

    def _sync_crystals(self) -> None:
        mi_on = self._get_mat(f"{MAT_PKG}/MI_CrystalOn")
        mi_off = self._get_mat(f"{MAT_PKG}/MI_CrystalOff")
        for i, cr in enumerate(self.crystal_actors):
            if not cr:
                continue
            if i < self.energy and mi_on:
                cr.static_mesh_component.set_material(0, mi_on)
                cr.set_actor_scale3d(unreal.Vector(1.18, 1.18, 1.32))
            elif mi_off:
                cr.static_mesh_component.set_material(0, mi_off)
                cr.set_actor_scale3d(unreal.Vector(0.85, 0.85, 0.65))

    def _sync_enemy_tint(self, enm: dict[str, Any]) -> None:
        if enm.get("is_hd25d"):
            # Preserve the crisp HD-2.5D Gongbi ink sprite material (status badges show on plaque + slash VFX!)
            return
        mc = self._mesh_comp(self.enemy_actors.get(enm["slot"]))
        if not mc:
            return
        if "WATER" in enm["statuses"] or "FROST" in enm["statuses"]:
            m = self._get_mat(f"{MAT_PKG}/MI_EnemyFrostTint")
        elif "FIRE" in enm["statuses"] or "BURNING" in enm["statuses"]:
            m = self._get_mat(f"{MAT_PKG}/MI_EnemyBurnTint")
        elif "WOOD" in enm["statuses"]:
            m = self._get_mat(f"{MAT_PKG}/MI_JadeWood")
        else:
            m = self._get_mat(enm["base_mat"])
        if m:
            mc.set_material(0, m)

    def _living_enemies(self) -> list[dict[str, Any]]:
        return [e for e in self.enemies if e["hp"] > 0]

    def _post_local_json(self, url: str, payload: dict[str, Any], timeout: float = 6.0) -> dict[str, Any]:
        """POST JSON directly to 127.0.0.1 bypassing Windows system HTTP proxies."""
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _load_runtime_card_texture(self, png_path: str) -> unreal.Texture | None:
        """Load a freshly generated AIGC PNG directly into a runtime Texture2D on GPU.

        NEVER calls Editor AssetTools/InterchangeEngine during PIE tick (which causes
        TaskGraph RecursionGuard assertion crash in UE 5.9). Uses native runtime
        RenderingLibrary.import_file_as_texture2d instead (< 5ms, crash-free in PIE & packaged builds).
        """
        try:
            if png_path and os.path.exists(png_path):
                tex = unreal.RenderingLibrary.import_file_as_texture2d(self.world, png_path)
                if tex:
                    return tex
        except Exception as exc:
            unreal.log_warning(f"[RiftTable] Runtime PNG load fallback for {png_path}: {exc}")
        return self.card_tex_cache.get("CARD_PACT_FORGED")

    def trigger_live_aigc_card_forge(self, allow_outside_combat: bool = False) -> None:
        """LIVE 2026 AI Agent / AIGC Pipeline inside UE 5.9 PIE:
        Calls FastAPI (:8080) -> Constrained DSL -> 4-Layer Validator -> 100-Run CRN SimCore ->
        Live 512x768 Card PNG Renderer -> Runtime GPU Texture2D -> Deals straight to Hand/Deck!
        """
        if not allow_outside_combat and self.phase != "PLAYER_TURN":
            return
        prompt = AIGC_FORGE_PROMPTS[self.forged_count % len(AIGC_FORGE_PROMPTS)]
        try:
            data = self._post_local_json(
                BACKEND_AIGC_URL,
                {"utterance": prompt, "crn_runs": 100, "slot_index": self.forged_count},
                timeout=6.0,
            )
        except Exception as exc:
            self._add_float_text(self.hero_base_loc, f"本地AI后端离线 ({type(exc).__name__})", (1.0, 0.4, 0.3, 1.0), 2.4)
            return

        card_def = data["card"]
        if self._has_hex("HEX_AI_GENIUS"):
            card_def["cost"] = max(0, int(card_def.get("cost", 1)) - 1)
            card_def["damage"] = int(card_def.get("damage", 0)) + 8
        cid = card_def["card_id"]
        png_path = data["png_path"]

        tex = self._load_runtime_card_texture(png_path)
        if tex:
            self.card_tex_cache[cid] = tex

        self.catalog[cid] = card_def
        if self.phase == "PLAYER_TURN":
            if len(self.hand) >= 7:
                self.discard_pile.append(self.hand.pop(0))
            self.hand.append(cid)
        self.master_deck.append(cid)
        self.forged_count += 1

        # Update live AI Agent Telemetry HUD!
        dsl = data["dsl_ast"]
        self.agent_telemetry["dsl"] = f"已锻造【{card_def['name_zh']}】 [{data['share_code']}]"
        self.agent_telemetry["validator"] = f"4层防死循环DAG校验: {'通过' if data['validation_passed'] else '已自动限幅'}"
        bl_str = f"自动注入反噬({data['drawback']})" if data["backlash_applied"] else "数值平衡通过"
        self.agent_telemetry["crn"] = f"100局CRN仿真: 胜率差{data['crn_delta_win_rate']:+.1%} -> {bl_str}"

        # Celebratory Anvil Forge Audio + Gold Niagara Explosion + Banner!
        self._play_sfx("SFX_AnvilForge", pitch=1.02, vol=1.0)
        self._play_sfx("SFX_ComboCrit", pitch=1.1, vol=0.75)
        anvil_loc = self.anvil_actor.get_actor_location() if self.anvil_actor else unreal.Vector(355, 215, 40)
        self._spawn_impact_fx(anvil_loc, "PACT_GOLD", big=True)
        self._trigger_screen_flash(1.0, 0.82, 0.24, 0.28)
        self._show_banner("UI_Banner_AIGC_Forged", 2.8)
        self._add_float_text(self.hero_base_loc, f"AI锻造: {card_def['name_zh']}!", (1.0, 0.88, 0.30, 1.0), 3.2)

    def use_bag_item(self, item_idx: int) -> bool:
        """Consume a Liaozhai pill/talisman from the player's Backpack during combat (strict rule guards)."""
        if self.phase != "PLAYER_TURN" or self.flying_card is not None or not (0 <= item_idx < len(self.bag_items)):
            return False
        it = self.bag_items[item_idx]
        if int(it.get("qty", 0)) <= 0:
            return False
        kind = it.get("kind")
        val = int(it.get("val", 0))
        if kind == "HEAL":
            if self.hero_hp >= self.hero_max_hp:
                self._add_float_text(self.hero_base_loc, "生命已满，无需服用回春丹！", (1.0, 0.85, 0.45, 1.0), 2.4)
                return False
            before = self.hero_hp
            self.hero_hp = min(self.hero_max_hp, self.hero_hp + val)
            healed = self.hero_hp - before
            self._spawn_impact_fx(self.hero_base_loc, "WOOD", big=True)
            self._add_float_text(self.hero_base_loc, f"服用{it['name']} +{healed}生命!", (0.35, 1.0, 0.60, 1.0), 3.0)
        elif kind == "SHIELD":
            self.hero_shield += val
            self._add_slash_vfx(self.hero_base_loc, "SHIELD")
            self._spawn_impact_fx(self.hero_base_loc, "EARTH", big=True)
            self._add_float_text(self.hero_base_loc, f"祭出{it['name']} +{val}护盾!", (0.45, 0.96, 1.0, 1.0), 3.0)
        elif kind == "ENERGY_DRAW":
            self.energy = min(self.max_energy + 1, self.energy + val)
            self._draw_cards(2)
            self._sync_crystals()
            self._spawn_impact_fx(self.hero_base_loc, "PACT_GOLD", big=True)
            self._add_float_text(self.hero_base_loc, f"燃点{it['name']} +{val}能量 抽2牌!", (1.0, 0.90, 0.36, 1.0), 3.0)
        else:
            return False
        it["qty"] = int(it["qty"]) - 1
        self.bag_items_used_this_run += 1
        self._play_sfx("SFX_ComboCrit", pitch=1.08, vol=0.90)
        self.bag_view_open = False
        return True

    def preview_dual_card_fusion(self, idx_a: int, idx_b: int) -> tuple[bool, str, dict[str, Any] | None]:
        """Validate & deterministically preview balanced dual-card fusion before committing."""
        if self.phase != "PLAYER_TURN" or self.flying_card is not None:
            return False, "仅可在己方回合空闲时熔炼", None
        if self.fusion_used_this_combat:
            return False, "本场战斗已熔炼过 1 次（每战限 1 次）", None
        if self.energy < 1:
            return False, "双卡熔炼需要消耗 1 点能量", None
        if idx_a == idx_b or not (0 <= idx_a < len(self.hand)) or not (0 <= idx_b < len(self.hand)):
            return False, "请选择两张不同的手牌", None
        cid_a, cid_b = self.hand[idx_a], self.hand[idx_b]
        card_a, card_b = self.catalog[cid_a], self.catalog[cid_b]
        if card_a.get("is_fused") or card_b.get("is_fused") or cid_a.startswith("CARD_Fused_") or cid_b.startswith("CARD_Fused_"):
            return False, "已熔炼神卡不可再次熔炼（防止数值失控）", None
        if cid_a == "CARD_CursedPaper" or cid_b == "CARD_CursedPaper":
            return False, "阴司冥纸不可作为熔炼素材", None

        el_a = str(card_a.get("element", "FIRE"))
        el_b = str(card_b.get("element", "METAL"))
        el_main = el_a if int(card_a.get("damage", 0)) >= int(card_b.get("damage", 0)) else el_b
        el_zh_a, el_zh_b = ELEM_ZH.get(el_a, "金"), ELEM_ZH.get(el_b, "火")
        sheng_pairs = {("WOOD", "FIRE"), ("FIRE", "EARTH"), ("EARTH", "METAL"), ("METAL", "WATER"), ("WATER", "WOOD")}
        is_sheng_fusion = (el_a, el_b) in sheng_pairs or (el_b, el_a) in sheng_pairs
        raw_dmg = int(card_a.get("damage", 0)) + int(card_b.get("damage", 0))
        raw_shd = int(card_a.get("shield", 0)) + int(card_b.get("shield", 0))
        bonus_s = 3 if is_sheng_fusion else 0
        dmg_cap = min(22, int(round(raw_dmg * 0.85)) + (2 + bonus_s if raw_dmg > 0 else 0))
        shd_cap = min(18, int(round(raw_shd * 0.85)) + (2 + bonus_s if raw_shd > 0 else 0))
        draw_cap = min(1, int(card_a.get("draw", 0)) + int(card_b.get("draw", 0)) + (1 if is_sheng_fusion else 0))
        cost_val = max(1, min(3, int(card_a.get("cost", 1)) + int(card_b.get("cost", 1))))
        cid = f"CARD_Fused_{self.fusion_count + 1}_{el_main}"
        name_zh = (f"相生·{el_zh_a}{el_zh_b}灵斩" if is_sheng_fusion else f"{el_zh_a}{el_zh_b}灵合斩") if dmg_cap >= shd_cap else (f"相生·{el_zh_a}{el_zh_b}玄盾" if is_sheng_fusion else f"{el_zh_a}{el_zh_b}太极盾")
        tgt = "ALL_ENEMIES" if (card_a.get("target") == "ALL_ENEMIES" or card_b.get("target") == "ALL_ENEMIES") else ("SINGLE_ENEMY" if dmg_cap > 0 else "SELF")
        status_cmd = card_a.get("apply_status") if card_a.get("apply_status") not in {None, "NONE"} else card_b.get("apply_status", "NONE")
        desc_parts = []
        if dmg_cap > 0:
            desc_parts.append(f"造成{dmg_cap}点{ELEM_ZH.get(el_main, '')}伤")
        if shd_cap > 0:
            desc_parts.append(f"获{shd_cap}盾")
        if draw_cap > 0:
            desc_parts.append(f"抽{draw_cap}牌")
        fused = {
            "card_id": cid,
            "name_zh": name_zh,
            "element": el_main,
            "cost": cost_val,
            "damage": dmg_cap,
            "shield": shd_cap,
            "draw": draw_cap,
            "hits": 1,
            "target": tgt,
            "apply_status": status_cmd or "NONE",
            "is_fused": True,
            "tag_zh": f"本战熔炼 · {el_zh_a}{el_zh_b}合一",
            "desc_zh": "，".join(desc_parts) + "。（本战限定，不可再熔炼）",
        }
        return True, "", fused

    def fuse_two_hand_cards(self, idx_a: int, idx_b: int) -> bool:
        """Execute balanced, combat-scoped dual-card fusion (1 energy, max 1/combat, no deck duplication)."""
        ok, reason, fused = self.preview_dual_card_fusion(idx_a, idx_b)
        if not ok or fused is None:
            self._add_float_text(self.hero_base_loc, reason or "无法熔炼", (1.0, 0.55, 0.35, 1.0), 2.6)
            self.fusion_mode = False
            self.fusion_first_idx = None
            self.fusion_preview_pair = None
            return False

        cid_a, cid_b = self.hand[idx_a], self.hand[idx_b]
        card_a, card_b = self.catalog[cid_a], self.catalog[cid_b]
        cid = fused["card_id"]
        base_tex = self.card_tex_cache.get(cid_a) or self.card_tex_cache.get(cid_b)
        if base_tex is not None:
            self.card_tex_cache[cid] = base_tex

        if self._has_hex("HEX_AI_GENIUS"):
            fused["cost"] = max(0, int(fused.get("cost", 1)) - 1)
            fused["damage"] = min(24, int(fused.get("damage", 0)) + 4)

        self.energy = max(0, self.energy - 1)
        for hi in sorted([idx_a, idx_b], reverse=True):
            self.hand.pop(hi)
        self.catalog[cid] = fused
        self.hand.append(cid)  # Combat-scoped only: does NOT illegally duplicate into master_deck!
        self.fusion_count += 1
        self.fusion_used_this_combat = True
        self.fusion_mode = False
        self.fusion_first_idx = None
        self.fusion_preview_pair = None
        self._sync_crystals()

        self.agent_telemetry["dsl"] = f"双卡熔炼: {card_a['name_zh']}+{card_b['name_zh']} -> {fused['name_zh']}"
        self.agent_telemetry["crn"] = "平衡熔炼校验: 消耗1费/每战限1次/封顶防膨胀"
        self._play_sfx("SFX_AnvilForge", pitch=1.12, vol=1.0)
        self._play_sfx("SFX_ComboCrit", pitch=1.18, vol=0.95)
        self._spawn_impact_fx(self.hero_base_loc, "PACT_GOLD", big=True)
        self._trigger_screen_flash(0.95, 0.72, 1.0, 0.24)
        self._show_banner("UI_Banner_Fusion", 2.2)
        self._add_float_text(self.hero_base_loc, f"熔炼成功: {fused['name_zh']} (-1能量)!", (1.0, 0.88, 0.35, 1.0), 3.2)
        return True

    def unleash_forge_ultimate(self) -> None:
        """Consume 3/3 Forge Anvil Charge to unleash a massive full-board Rift Overdrive blast!"""
        if self.phase != "PLAYER_TURN" or self.forge_charge < 3:
            return
        living = self._living_enemies()
        if not living:
            return
        self.forge_charge = 0
        self._play_sfx("SFX_AnvilForge", pitch=0.88, vol=1.0)
        self._play_sfx("SFX_FireExplosion", pitch=0.82, vol=1.0)
        self._play_sfx("SFX_ComboCrit", pitch=1.0, vol=0.95)
        self._play_char_anim(self.hero_actor, self.anim_attack, False, 1.4)
        self.hero_anim_timer = 0.65
        self.hitstop_timer = 0.08
        self.shake_timer = 0.28
        self.shake_strength = 28.0
        self._trigger_screen_flash(1.0, 0.64, 0.16, 0.32)
        self._show_banner("UI_Banner_Overdrive", 2.0)
        self._trigger_cutin("万剑归宗 · 八卦天罚！", f"连击倍率 ×{self.combo_mult:.2f} · 全体妖魔毁灭清屏！", (1.0, 0.78, 0.24, 1.0), "CHAR_Hero", 0.92)

        ult_base = 24 + WEAPON_TIERS[self.weapon_level]["dmg"]
        if self._has_hex("HEX_FORGE_OVERCLOCK"):
            ult_base = int(round(ult_base * 1.6))
        ult_dmg = int(round(ult_base * self.combo_mult))
        for enm in living:
            self._add_lightning_bolt(self.hero_base_loc, enm["base_pos"], (1.0, 0.78, 0.20, 1.0))
            self._damage_enemy(enm, ult_dmg, "PACT_GOLD", f" 超载大招×{self.combo_mult:.1f}!!", big=True)
        self._draw_cards(2)
        if self.phase != "HEX_CHOICE" and not self._living_enemies():
            self._on_wave_cleared()

    def _play_card(self, hand_idx: int, target_enemy: dict[str, Any] | None = None) -> None:
        if self.phase != "PLAYER_TURN" or self.flying_card is not None:
            return
        if hand_idx < 0 or hand_idx >= len(self.hand):
            return
        cid = self.hand[hand_idx]
        card = dict(self.catalog[cid])
        if self.tutorial.is_active:
            ok_act, msg_act = self.tutorial.is_action_allowed(
                "PLAY_CARD", card_def=card, hand=self.hand, catalog=self.catalog, energy=self.energy
            )
            if not ok_act:
                self._add_float_text(self.hero_base_loc, msg_act, (1.0, 0.86, 0.36, 1.0), 2.6)
                return
        if hand_idx in self.card_elem_overrides:
            card["element"] = self.card_elem_overrides[hand_idx]
        cost = int(card["cost"])
        if self.entangled_card_idx == hand_idx:
            cost += 1
        if self._has_relic("WALLWALK") and not self.wallwalk_used_this_turn:
            cost = 0
        if cost > self.energy:
            self._play_sfx("SFX_ShieldClang", pitch=0.86, vol=0.6)
            self._add_float_text(self.hero_base_loc, "能量不足!", (1.0, 0.35, 0.28, 1.0), 3.0)
            return
        if self._has_relic("WALLWALK") and not self.wallwalk_used_this_turn:
            self.wallwalk_used_this_turn = True
            self._add_float_text(self.hero_base_loc, "穿墙玄符 · 0费出牌!", (0.45, 0.98, 0.86, 1.0), 2.8)
        if self.entangled_card_idx is not None:
            if self.entangled_card_idx == hand_idx:
                self.entangled_card_idx = None
            elif self.entangled_card_idx > hand_idx:
                self.entangled_card_idx -= 1
        if self.manual_retain_idx is not None:
            if self.manual_retain_idx == hand_idx:
                self.manual_retain_idx = None
            elif self.manual_retain_idx > hand_idx:
                self.manual_retain_idx -= 1
        new_ov: dict[int, str] = {}
        for k_i, v_el in self.card_elem_overrides.items():
            if k_i < hand_idx:
                new_ov[k_i] = v_el
            elif k_i > hand_idx:
                new_ov[k_i - 1] = v_el
        self.card_elem_overrides = new_ov
        if cost == 0 and self._has_relic("FOX_TAIL") and self.cards_played_this_turn == 0:
            self._draw_cards(1)
            self._add_float_text(self.hero_base_loc, "九尾灵狐尾 +1抽牌!", (1.0, 0.86, 0.44, 1.0), 2.6)
        # Spawn cast card fly-out ghost animation from hand slot!
        if hand_idx < len(self.hand_rects):
            rx, ry, rw, rh = self.hand_rects[hand_idx]
            self.cast_card_anim = {"cid": cid, "x": rx, "y": ry, "w": rw, "h": rh, "t": 0.0, "duration": 0.24}

        living = self._living_enemies()
        if card["target"] == "SINGLE_ENEMY":
            if target_enemy is None or target_enemy["hp"] <= 0:
                if not living:
                    return
                target_enemy = living[0]

        self.energy -= cost
        self.selected_hand_idx = None
        self.cards_played_this_turn += 1
        self.stats["cards_played"] += 1
        # Flying Spirit Longquan Sword Strike when weapon >= +2!
        if self.weapon_level >= 2 and self.hero_sword_actor and (target_enemy is not None or (card["target"] == "ALL_ENEMIES" and living)):
            sw_tgt = target_enemy["base_pos"] if target_enemy is not None else living[0]["base_pos"]
            self.sword_flight = {
                "start": unreal.Vector(self.hero_base_loc.x + 115.0, self.hero_base_loc.y - 45.0, 195.0),
                "target": unreal.Vector(sw_tgt.x, sw_tgt.y + 25.0, max(175.0, sw_tgt.z)),
                "t": 0.0,
                "duration": 0.44,
            }
        charge_step = 2 if self._has_hex("HEX_FORGE_OVERCLOCK") else 1
        self.forge_charge = min(3, self.forge_charge + charge_step)
        if self._has_hex("HEX_MANA_FLOW") and self.cards_played_this_turn % 2 == 0:
            self.energy = min(self.max_energy + 1, self.energy + 1)
            self._add_float_text(self.hero_base_loc, "法力涌动 +1能量!", (0.35, 0.96, 1.0, 1.0), 2.8)
        self.last_turn_elements.append(card["element"])
        if card["target"] == "SINGLE_ENEMY" or card["target"] == "ALL_ENEMIES":
            self.cam_zoom_timer = 0.42
        self.hand.pop(hand_idx)
        self.discard_pile.append(cid)
        self._sync_crystals()
        self._play_sfx("SFX_CardPlay", pitch=1.1, vol=0.9)

        # Hero Dash-Strike across table for Sword/Metal/Fire attacks, Cast pose for Wood/Water/Earth!
        dash_elements = {"FIRE", "METAL", "PACT_GOLD"}
        if getattr(self, "d2_balance", False):
            dash_elements.add("WATER")
        is_dash_strike = (card["target"] == "SINGLE_ENEMY" and target_enemy is not None and card["element"] in dash_elements)
        if getattr(self, "p13_stage", None) is not None:
            if int(card.get("shield", 0)) > 0 and int(card.get("damage", 0)) <= 0:
                self.p13_stage.trigger_hero_action("GUARD")
            else:
                self.p13_stage.trigger_hero_action("ATTACK")
        if is_dash_strike and target_enemy is not None:
            self._play_char_anim(self.hero_actor, self.anim_attack, False, 1.45)
            self.hero_anim_timer = 0.65
            self.hero_dash = {
                "target_pos": unreal.Vector(target_enemy["base_pos"].x - 135.0, target_enemy["base_pos"].y, 1.0),
                "t": 0.0,
                "duration": 0.47,
            }
        else:
            self._play_char_anim(self.hero_actor, self.anim_cast or self.anim_attack, False, 1.35)
            self.hero_anim_timer = 0.55

        start_loc = unreal.Vector(self.hero_base_loc.x + 40.0, self.hero_base_loc.y, 135.0)
        if target_enemy is not None:
            end_loc = unreal.Vector(target_enemy["base_pos"].x, target_enemy["base_pos"].y, 110.0)
        elif card["target"] == "ALL_ENEMIES" and living:
            end_loc = unreal.Vector(285.0, -20.0, 120.0)
        else:
            end_loc = unreal.Vector(self.hero_base_loc.x, self.hero_base_loc.y, 145.0)

        if self.projectile_orb:
            orb_mat = self._get_mat(
                f"{MAT_PKG}/MI_CrystalOn" if card["element"] in {"WATER", "FROST"}
                else f"{MAT_PKG}/MI_JadeWood" if card["element"] == "WOOD"
                else f"{MAT_PKG}/MI_GlowMolten" if card["element"] == "FIRE"
                else f"{MAT_PKG}/MI_GlowAmber"
            )
            if orb_mat:
                self.projectile_orb.static_mesh_component.set_material(0, orb_mat)

        self.flying_card = {
            "card": card,
            "target": target_enemy,
            "start": start_loc,
            "end": end_loc,
            "t": 0.0,
            "duration": (0.21 if getattr(self, "d2_balance", False) else 0.16) if is_dash_strike else 0.20,
        }

    def _resolve_card_impact(self, card: dict[str, Any], target_enemy: dict[str, Any] | None) -> None:
        elem = card["element"]
        self.d2_last_element = elem
        if getattr(self, "d2_guide_step", 3) == 0 and int(card.get("damage", 0)) > 0:
            self.d2_guide_step = 1
        elif getattr(self, "d2_guide_step", 3) == 1:
            from aegis_tools.rift_game.presentation import next_element
            if next_element(getattr(self, "_d2_guide_previous", "")) == elem:
                self.d2_guide_step = 2
        self._d2_guide_previous = elem
        status_cmd = card.get("apply_status", "NONE")
        dmg_base = int(card.get("damage", 0))
        shield_gain = int(card.get("shield", 0))
        draw_cnt = int(card.get("draw", 0))
        energy_gain = int(card.get("energy_gain", 0))
        self_hp_cost = int(card.get("self_cost_hp", 0))

        if getattr(self, "d2_balance", False):
            # Reward ordered elemental play. Repeated attacks do not build a free multiplier.
            from aegis_tools.rift_game.presentation import next_element
            previous = getattr(self, "d2_previous_element", "")
            ordered = next_element(previous) == elem
            self.combo_mult = 1.20 if ordered and not self.tutorial.is_active else 1.0
            self.d2_previous_element = elem
            self.combo_flash = 0.45 if ordered else 0.0
        else:
            # Combo multiplier: disabled in T0-T5 tutorial, tightened in Phase 4B rebalance release
            if self.tutorial.is_active:
                self.combo_mult = 1.0
            elif self._is_modern_balanced_release():
                max_combo = 2.0 if self._has_hex("HEX_LETHAL_TEMPO") else 1.50
                combo_step = 0.10 if self._has_hex("HEX_LETHAL_TEMPO") else 0.06
                self.combo_mult = round(min(max_combo, self.combo_mult + combo_step), 2)
                self.combo_flash = 0.45
            else:
                max_combo = 3.0 if self._has_hex("HEX_LETHAL_TEMPO") else 2.2
                combo_step = 0.20 if self._has_hex("HEX_LETHAL_TEMPO") else 0.12
                self.combo_mult = round(min(max_combo, self.combo_mult + combo_step), 2)
                self.combo_flash = 0.55
        if not self.tutorial.is_active:
            self._advance_bagua_chain(elem)

        if shield_gain > 0:
            if self._has_relic("IRON_LOTUS"):
                shield_gain += 4
            self.hero_shield += shield_gain
            # Phase 4C Wu Xing Earth Identity: Earth defense grants +3 Thorns (厚土反震)
            if self._is_modern_balanced_release() and elem == "EARTH":
                self.hero_thorns += 3
                self._add_float_text(self.hero_base_loc, "厚土反震 +3反伤!", (0.96, 0.78, 0.30, 1.0), 2.5)
            self._play_sfx("SFX_ShieldClang", pitch=1.05, vol=0.95)
            self._spawn_impact_fx(self.hero_base_loc, "BRASS")
            self._add_slash_vfx(self.hero_base_loc, "SHIELD")
            self._add_float_text(self.hero_base_loc, f"+{shield_gain} 护盾!", (0.45, 0.88, 1.0, 1.0), 3.0)
            if self.tutorial_step == 1:
                self.tutorial_step = 2
        if status_cmd == "THORNS_12":
            self.hero_thorns += 12
            self._add_float_text(self.hero_base_loc, "八门金锁: 本回合受击反伤12!", (1.0, 0.88, 0.36, 1.0), 2.8)
        elif status_cmd == "SHIFT_WEAK":
            self.shift_weak_next = True
            self._add_float_text(self.hero_base_loc, "五行易象: 下击必定破防弱点!", (0.50, 0.96, 1.0, 1.0), 2.8)
        elif status_cmd == "FLOW_DRAW" and self.cards_played_this_turn >= 3:
            energy_gain += 1
            self._add_float_text(self.hero_base_loc, "行云流水 +1能量!", (0.42, 0.96, 1.0, 1.0), 2.8)
        if status_cmd == "SHIELD_SLAM":
            dmg_base = max(6, self.hero_shield)
        if dmg_base > 0 and self.tutorial_step == 0:
            self.tutorial_step = 1
        if self.tutorial_step < 2 and self.energy <= 0:
            self.tutorial_step = 2
        if energy_gain > 0:
            self.energy = min(5, self.energy + energy_gain)
            self._sync_crystals()
            self._add_float_text(self.hero_base_loc, f"+{energy_gain} 能量!", (0.30, 0.94, 1.0, 1.0), 3.0)
        if status_cmd == "SELF_BURN_3":
            self.hero_hp = max(1, self.hero_hp - 3)
            self._add_float_text(self.hero_base_loc, "-3 过载反噬", (1.0, 0.5, 0.22, 1.0), 2.6)
        if self_hp_cost > 0:
            self.hero_hp = max(1, self.hero_hp - self_hp_cost)
            self._add_float_text(self.hero_base_loc, f"-{self_hp_cost} 契约反噬", (1.0, 0.28, 0.26, 1.0), 2.8)

        targets: list[dict[str, Any]] = []
        if card["target"] == "ALL_ENEMIES" or status_cmd == "FROST_ALL":
            targets = self._living_enemies()
        elif target_enemy is not None and target_enemy["hp"] > 0:
            targets = [target_enemy]

        is_first_strike = False
        if dmg_base > 0:
            dmg_base += self.bonus_card_dmg
            if not self.first_strike_used_this_turn:
                self.first_strike_used_this_turn = True
                is_first_strike = True
                w_bonus = int(FIRST_STRIKE_WEAPON_BONUS[min(self.weapon_level, 5)])
                if w_bonus > 0:
                    dmg_base += w_bonus
                    self._add_float_text(self.hero_base_loc, f"剑意首斩 +{w_bonus}!", (1.0, 0.90, 0.36, 1.0), 2.8)
            if self._has_hex("HEX_SHARP_BLADE"):
                dmg_base += 5

        if elem in {"FIRE", "METAL"} and dmg_base > 0 and not self.fire_played_this_turn:
            self.fire_played_this_turn = True
            rel_bonus = 2 if self._is_modern_balanced_release() else 4
            for rel in self.relics:
                if rel["id"] in {"EMBER_CORE", "SWORD_MIND"}:
                    dmg_base += rel_bonus
                    rel["flash"] = 1.2
                    self._add_float_text(self.hero_base_loc, f"{rel['name'][:4]} +{rel_bonus}伤!", (1.0, 0.78, 0.28, 1.0), 2.6)

        # Element-specific punchy audio!
        if dmg_base > 0:
            if elem == "FIRE":
                self._play_sfx("SFX_FireExplosion", pitch=random.uniform(0.94, 1.08), vol=1.0)
            elif elem in {"METAL", "ELECTRO"}:
                self._play_sfx("SFX_ElectroZap", pitch=random.uniform(0.95, 1.12), vol=1.0)
            elif elem in {"WATER", "FROST"}:
                self._play_sfx("SFX_FrostShatter", pitch=random.uniform(0.96, 1.08), vol=1.0)
            elif elem == "WOOD":
                self._play_sfx("SFX_CardPlay", pitch=1.22, vol=1.0)
            else:
                self._play_sfx("SFX_AnvilForge", pitch=1.05, vol=0.95)

        used_temper = False
        combo_triggered = False
        crit_chance = 0.30 if self._has_hex("HEX_JEWELED") else 0.0
        has_cinnabar = self._has_relic("CINNABAR_PEN")
        has_exec = self._has_hex("HEX_EXECUTIONER")
        resolved_targets_meta: list[dict[str, Any]] = []
        is_p4_wuxing = self._is_modern_balanced_release()
        for enm in targets:
            # Phase 4C Tactical Counterplay: Mirror Demon MIRROR_WARD (金系破镜重击 vs 其他属性反伤6!)
            hit_dmg_base = dmg_base
            if hit_dmg_base > 0 and enm.get("mirror_ward"):
                enm["mirror_ward"] = False
                if elem == "METAL":
                    hit_dmg_base += 5
                    self._spawn_impact_fx(enm["base_pos"], "METAL", big=True)
                    self._add_float_text(enm["base_pos"], "金破照妖镜! +5破镜重击!", (1.0, 0.94, 0.42, 1.0), 3.1)
                else:
                    hit_dmg_base = max(1, hit_dmg_base // 2)
                    abs_r = min(self.hero_shield, 6)
                    self.hero_shield -= abs_r
                    hp_r = 6 - abs_r
                    self.hero_hp = max(0, self.hero_hp - hp_r)
                    self._spawn_impact_fx(self.hero_base_loc, "WATER", big=True)
                    self._add_float_text(self.hero_base_loc, f"镜影反照! 反伤-{hp_r} (盾挡{abs_r})", (0.52, 0.94, 1.0, 1.0), 3.0)
                    if self.hero_hp <= 0:
                        self._enter_defeat(killer_name=enm["name"])
                        return
            # Phase 4C Wu Xing Metal Identity: Armor Pierce (+3 vs enemy shield) + Vulnerable bonus (+20%)
            if is_p4_wuxing and hit_dmg_base > 0:
                if "VULNERABLE" in enm["statuses"]:
                    hit_dmg_base = int(round(hit_dmg_base * 1.20))
                    enm["statuses"].remove("VULNERABLE")
                if elem == "METAL":
                    if int(enm.get("shield", 0)) > 0:
                        pierce = min(int(enm["shield"]), max(3, int(enm["shield"]) // 2))
                        enm["shield"] -= pierce
                        self._add_float_text(enm["base_pos"], f"金行破甲 -{pierce}盾!", (1.0, 0.90, 0.46, 1.0), 2.5)
                    if "VULNERABLE" not in enm["statuses"]:
                        enm["statuses"].append("VULNERABLE")
                elif elem == "WOOD" and any(m in enm["statuses"] for m in ("WOOD", "WATER")):
                    if self.hero_hp < self.hero_max_hp:
                        self.hero_hp = min(self.hero_max_hp, self.hero_hp + 2)
                        self._add_float_text(self.hero_base_loc, "青木滋养 +2生命!", (0.36, 0.98, 0.56, 1.0), 2.4)
            if elem in {"METAL", "ELECTRO"}:
                self._add_lightning_bolt(self.hero_base_loc, enm["base_pos"], (1.0, 0.90, 0.42, 1.0))
            elif elem == "WOOD":
                self._add_lightning_bolt(self.hero_base_loc, enm["base_pos"], (0.30, 0.96, 0.52, 1.0))

            # Track per-target damage hits while delegating exact combat math to shared kernel (zero AoE dmg_base pollution!)
            queued_hits: list[tuple[int, str, int, bool]] = []
            hit_tag_holder: list[str] = [""]

            def _sink(amt: int, d_elem: str, hit_idx: int, is_big: bool, _enm: dict[str, Any] = enm) -> None:
                if hit_idx == -1:
                    self._damage_enemy(_enm, amt, d_elem, f" 火上浇油({amt}层)!!", big=True)
                else:
                    queued_hits.append((amt, d_elem, hit_idx, is_big))
                    self._damage_enemy(_enm, amt, d_elem, hit_tag_holder[0] if hit_idx == 0 else "", big=is_big)

            # Build suffix after resolving reaction/weakness/break via shared kernel
            _hp_before = int(enm["hp"])
            _shd_before = int(enm["shield"])
            kres = resolve_card_on_target(
                card,
                enm,
                combo_mult=self.combo_mult,
                temper_mult=self.temper_mult,
                base_dmg=hit_dmg_base,
                weapon_level=self.weapon_level,
                is_first_strike=is_first_strike,
                shift_weak_next=self.shift_weak_next,
                has_cinnabar_pen=has_cinnabar,
                has_hex_executioner=has_exec,
                crit_roll=random.random(),
                crit_chance=crit_chance,
                damage_sink=_sink,
            )
            if self.vertical_slice_card is not None and card.get("card_id") == self.vertical_slice_card.card_id:
                unreal.log(
                    f"[AegisForgeRelease] Vertical slice card executed in gameplay: "
                    f"card_id={card['card_id']} release_id={self.active_release_id} "
                    f"manifest_sha256={self.active_manifest_sha256[:16]} "
                    f"target={enm.get('name', '?')} hp={_hp_before}->{enm['hp']} "
                    f"shield={_shd_before}->{enm['shield']} reaction={kres.get('reaction_kind')}"
                )
            self.shift_weak_next = False
            if kres["burn_added"] > 0:
                self._add_float_text(enm["base_pos"], f"+{kres['burn_added']}层业火灼烧!", (1.0, 0.52, 0.16, 1.0), 2.8)
            if kres["used_temper"]:
                used_temper = True
            if kres["combo_triggered"]:
                combo_triggered = True
                if kres["reaction_kind"] == "SHENG":
                    from aegis_tools.rift_game.juice_audio import pentatonic_pitch_multiplier
                    self._play_sfx("SFX_ComboCrit", pitch=pentatonic_pitch_multiplier(len(self.bagua_chain)), vol=.9)
                    self._show_banner("UI_Banner_Quench", 1.7)
                    self._trigger_screen_flash(1.0, 0.72, 0.20, 0.24)
                    if is_p4_wuxing and elem == "WATER" and self.energy < self.max_energy + 1:
                        self.energy += 1
                        self._sync_crystals()
                        self._add_float_text(self.hero_base_loc, "金生水回能 +1能量!", (0.34, 0.94, 1.0, 1.0), 2.7)
                    elif is_p4_wuxing and elem == "FIRE" and int(enm.get("burn_stacks", 0)) > 0:
                        enm["burn_stacks"] = int(enm["burn_stacks"]) + 2
                        self._add_float_text(enm["base_pos"], "业火连燃 +2层灼烧!", (1.0, 0.48, 0.14, 1.0), 2.6)
                    if kres["reaction_mark"] == "FIRE":
                        self._add_float_text(self.hero_base_loc, "火生土 +8护盾!", (0.96, 0.78, 0.36, 1.0), 2.6)
                    elif kres["reaction_mark"] == "EARTH":
                        self._add_float_text(enm["base_pos"], "土生金 · 碎盾!", (1.0, 0.94, 0.50, 1.0), 2.6)
                    elif kres["reaction_mark"] == "WATER":
                        self._add_float_text(self.hero_base_loc, "水生木 +6生命 +1抽牌!", (0.38, 1.0, 0.62, 1.0), 2.6)
                elif kres["reaction_kind"] == "KE":
                    self._show_banner("UI_Banner_Superconduct", 1.7)
                    self._trigger_screen_flash(0.32, 0.86, 1.0, 0.24)
            if kres["hero_shield_delta"] > 0:
                self.hero_shield += kres["hero_shield_delta"]
            if kres["max_hp_delta"] > 0:
                self._add_max_hp_capped(kres["max_hp_delta"])
                self._add_float_text(self.hero_base_loc, f"摄魂斩杀! 生命上限+{kres['max_hp_delta']}!", (0.45, 0.96, 1.0, 1.0), 3.2)
            if kres["hero_heal_delta"] > 0:
                self.hero_hp = min(self.hero_max_hp, self.hero_hp + kres["hero_heal_delta"])
            if kres["draw_delta"] > 0:
                draw_cnt += kres["draw_delta"]
            if kres["broke_now"]:
                enm["intent_type"] = "STUNNED"
                enm["intent_val"] = 0
                self.energy = min(self.max_energy + 1, self.energy + kres["energy_delta"])
                self.forge_ore += kres["ore_delta"]
                self._sync_crystals()
                self._play_sfx("SFX_ComboCrit", pitch=1.12, vol=0.95)
                self._trigger_screen_flash(1.0, 0.78, 0.20, 0.26)
                self._show_banner("UI_Banner_Break", 2.0)
                self._add_float_text(enm["base_pos"], "五行破防!! +1能量 +1矿石", (1.0, 0.88, 0.22, 1.0), 3.4)
                if "判官" in enm["name"] and self.judge_mark_turns > 0:
                    self.judge_mark_turns = 0
                    self._add_float_text(self.hero_base_loc, "破防撕毁生死簿!! 勾魂解除!", (0.42, 1.0, 0.72, 1.0), 3.2)
                if kres["executioner_bonus_applied"]:
                    self._add_float_text(enm["base_pos"], "剑铭处决 +18真伤!", (1.0, 0.42, 0.82, 1.0), 3.2)
            resolved_targets_meta.append(
                {
                    "slot": enm["slot"],
                    "label": enm.get("label", f"ENEMY_SLOT_{enm['slot']}"),
                    "name": enm.get("name", ""),
                    "hp_before": _hp_before,
                    "hp_after": int(enm["hp"]),
                    "shield_before": _shd_before,
                    "shield_after": int(enm["shield"]),
                    "burn_stacks": int(enm.get("burn_stacks", 0)),
                    "reaction_kind": kres.get("reaction_kind"),
                    "killed": int(enm["hp"]) <= 0,
                }
            )
            if enm["hp"] > 0:
                self._sync_enemy_tint(enm)

        if combo_triggered:
            max_combo = 3.0 if self._has_hex("HEX_LETHAL_TEMPO") else 2.2
            self.combo_mult = round(min(max_combo, self.combo_mult + 0.20), 2)
            self.combo_flash = 0.8
            self._play_sfx("SFX_ComboCrit", pitch=1.04, vol=0.92)
            if self._has_relic("SOUL_LANTERN"):
                self.hero_hp = min(self.hero_max_hp, self.hero_hp + 4)
            if self.reaction_refunds < 1:
                self.reaction_refunds += 1
                self.energy = min(self.max_energy + 1, self.energy + 1)
                self._sync_crystals()
                self._add_float_text(self.hero_base_loc, "+1 反应回能!", (0.35, 0.96, 1.0, 1.0), 2.8)
            if self._has_hex("HEX_ELEMENTAL_STORM"):
                for e_all in self._living_enemies():
                    self._damage_enemy(e_all, 10, "PACT_GOLD", " 元素风暴!", big=True)
            for rel in self.relics:
                if rel["id"] == "ARC_COIL":
                    draw_cnt += 1
                    rel["flash"] = 1.3
                    self._add_float_text(self.hero_base_loc, "遗物触发 +1抽牌!", (0.38, 0.92, 1.0, 1.0), 2.6)

        # Electro chain bounce with jagged lightning bolt between enemies!
        if status_cmd == "CHAIN_6" and target_enemy is not None:
            for other in self._living_enemies():
                if other["slot"] != target_enemy["slot"]:
                    self._add_lightning_bolt(target_enemy["base_pos"], other["base_pos"], (0.45, 0.94, 1.0, 1.0))
                    self._damage_enemy(other, int(round(6 * self.combo_mult)), "ELECTRO", " 连锁电弧!")

        if used_temper:
            self.temper_mult = 1.0
        if status_cmd == "TEMPER":
            self.temper_mult = float(card.get("temper_mult", 1.5))

        # Phase D5: Four-Slot Sword Forge deterministic triggers + Sword Intent + Boss lock purification + tiered Hitstop!
        sf = getattr(self, "sword_forge", None)
        if sf is not None:
            hero_st = {"hp": self.hero_hp, "max_hp": self.hero_max_hp, "shield": self.hero_shield}
            first_rx = next((m.get("reaction_kind") for m in resolved_targets_meta if m.get("reaction_kind")), None)
            any_broke = any(m.get("reaction_kind") == "KE" for m in resolved_targets_meta) or (self.banner_active == "UI_Banner_Break")
            sf_res = sf.on_card_played(
                card, target_enemy, self._living_enemies(), hero_st,
                reaction_kind=first_rx, broke_enemy=any_broke,
            )
            self.hero_hp = int(hero_st["hp"])
            self.hero_shield = int(hero_st["shield"])
            draw_cnt += int(sf_res.get("extra_draw", 0))
            for ev_txt in sf_res.get("events", []):
                self._add_float_text(self.hero_base_loc, ev_txt, (1.0, 0.88, 0.42, 1.0), 2.7)
            if sf_res.get("purified"):
                self._play_sfx("SFX_ComboCrit", pitch=1.18, vol=0.95)
            # Tiered 4-beat Hitstop (40ms normal / 65ms synergy / 90ms break) + directional micro-shake
            if any_broke:
                self.hit_stop_timer = max(float(getattr(self, "hit_stop_timer", 0.0)), 0.065)
                self.screen_shake = max(float(getattr(self, "screen_shake", 0.0)), 4.0)
            elif combo_triggered:
                self.hit_stop_timer = max(float(getattr(self, "hit_stop_timer", 0.0)), 0.065)
                self.screen_shake = max(float(getattr(self, "screen_shake", 0.0)), 4.0)
            elif int(card.get("damage", 0)) > 0:
                self.hit_stop_timer = max(float(getattr(self, "hit_stop_timer", 0.0)), 0.040)
                self.screen_shake = max(float(getattr(self, "screen_shake", 0.0)), 1.5)
            if status_cmd == "TEMPER" and float(self.temper_mult) > 1.05:
                self._play_sfx("SFX_AnvilForge", pitch=1.22, vol=0.9)
                self._add_float_text(self.hero_base_loc, f"下次攻击 ×{self.temper_mult:.1f}!", (1.0, 0.88, 0.30, 1.0), 3.2)

        if draw_cnt > 0:
            self._draw_cards(draw_cnt)

        # Hextech Prismatic Echo: First card each turn automatically casts a FREE second time!
        if (
            self._has_hex("HEX_ECHO")
            and not self.echo_used_this_turn
            and self.phase == "PLAYER_TURN"
            and self._living_enemies()
        ):
            self.echo_used_this_turn = True
            self._emit_combat_event(
                "CARD_IMPACT_RESOLVED",
                card_id=str(card.get("card_id", "")),
                targets=resolved_targets_meta,
                hero_hp=self.hero_hp,
                hero_shield=self.hero_shield,
                energy=self.energy,
                combo_mult=self.combo_mult,
                echo_cast=False,
            )
            self._add_float_text(self.hero_base_loc, "裂隙回响 · 双重施法!!", (0.86, 0.58, 1.0, 1.0), 3.4)
            self._resolve_card_impact(card, target_enemy if (target_enemy and target_enemy["hp"] > 0) else self._living_enemies()[0])
            return

        impact_ev = self._emit_combat_event(
            "CARD_IMPACT_RESOLVED",
            card_id=str(card.get("card_id", "")),
            targets=resolved_targets_meta,
            hero_hp=self.hero_hp,
            hero_shield=self.hero_shield,
            energy=self.energy,
            combo_mult=self.combo_mult,
            echo_cast=bool(self.echo_used_this_turn),
        )
        if self.tutorial.is_active:
            prev_stage = self.tutorial.stage
            self.tutorial.on_card_resolved(impact_ev, card)
            if self.tutorial.stage != prev_stage:
                self._load_tutorial_stage_encounter()
                return

        if self.phase != "HEX_CHOICE" and not self._living_enemies():
            self._on_wave_cleared()

    def _damage_enemy(self, enm: dict[str, Any], amount: int, elem: str, suffix: str = "", big: bool = False) -> None:
        if amount > self.stats["max_single_dmg"]:
            self.stats["max_single_dmg"] = int(amount)
        absorbed = min(enm["shield"], amount)
        prev_shd = enm["shield"]
        enm["shield"] -= absorbed
        hp_loss = amount - absorbed
        enm["hp"] = max(0, enm["hp"] - hp_loss)
        # Phase 6/7: Build Archetype Deepening with per-turn anti-snowball cap (Metal <=2/turn, Fire/WoodWater <=1/turn)
        if prev_shd > 0 and enm["shield"] == 0 and elem == "METAL" and enm["hp"] > 0 and getattr(self, "phase7_metal_procs_this_turn", 0) < 2:
            self.phase7_metal_procs_this_turn = getattr(self, "phase7_metal_procs_this_turn", 0) + 1
            if hasattr(self, "phase7_build_telemetry"):
                self.phase7_build_telemetry["metal_shatter"] += 1
            enm["hp"] = max(0, enm["hp"] - 8)
            self.hero_shield += 4
            self._add_float_text(enm["base_pos"], "金系碎甲追击! +8穿甲 / +4盾", (1.0, 0.88, 0.42, 1.0), scale=3.1)
            self._emit_combat_event("PHASE6_METAL_SHATTER_COUNTER", enemy=enm["name"], bonus_dmg=8, shield_gain=4)
        if elem == "FIRE" and "BURN" in enm.get("statuses", set()) and not self.phase6_fire_refund_used:
            self.phase6_fire_refund_used = True
            if hasattr(self, "phase7_build_telemetry"):
                self.phase7_build_telemetry["fire_refund"] += 1
            self.energy = min(self.max_energy + 2, self.energy + 1)
            self._add_float_text(self.hero_base_loc, "火系离火丹炉! +1能量", (1.0, 0.52, 0.22, 1.0), scale=2.9)
            self._emit_combat_event("PHASE6_FIRE_BURN_REFUND", enemy=enm["name"], energy_after=self.energy)
        if elem in {"WOOD", "WATER"} and not self.phase6_woodwater_proc_used and ("WOOD" in enm.get("statuses", set()) or "FROST" in enm.get("statuses", set())):
            self.phase6_woodwater_proc_used = True
            if hasattr(self, "phase7_build_telemetry"):
                self.phase7_build_telemetry["woodwater_sustain"] += 1
            self.hero_hp = min(self.hero_max_hp, self.hero_hp + 4)
            self._draw_cards(1)
            self._add_float_text(self.hero_base_loc, "木水青莲玉露! +4血 / +1牌", (0.35, 0.96, 0.80, 1.0), scale=2.9)
            self._emit_combat_event("PHASE6_WOODWATER_SUSTAIN", hero_hp=self.hero_hp, hand_size=len(self.hand))
        if elem == "EARTH" and self.hero_shield >= 8:
            self.hero_thorns = min(18, getattr(self, "hero_thorns", 0) + 4)
            if hasattr(self, "phase7_build_telemetry"):
                self.phase7_build_telemetry["earth_thorns_proc"] = self.phase7_build_telemetry.get("earth_thorns_proc", 0) + 1
            if hasattr(self, "earth_thorns_vfx"):
                self.earth_thorns_vfx.append({"src": self.hero_base_loc, "dst": enm["base_pos"], "life": 0.65, "max_life": 0.65})
            self._add_float_text(self.hero_base_loc, "玄土厚载! +4荆棘反伤", (0.90, 0.76, 0.42, 1.0), scale=2.8)
            self._emit_combat_event("PHASE9_EARTH_THORNS_PROC", hero_thorns=self.hero_thorns, hero_shield=self.hero_shield)
        if prev_shd > 0 and enm["shield"] == 0:
            self._play_sfx("SFX_ShieldBreak", pitch=1.0, vol=0.90)
        if hasattr(self, "_play_element_sfx"):
            self._play_element_sfx(elem)
        if getattr(self, "p13_stage", None) is not None:
            self.p13_stage.trigger_enemy_hit_or_death(enm["slot"], killed=(enm["hp"] <= 0), elem=elem)
        if self.boss_blood_moon_active and "BOSS" in enm["name"] and elem == "WATER":
            self.boss_blood_moon_suppressed = True
            if hasattr(self, "phase7_build_telemetry"):
                self.phase7_build_telemetry["blood_moon_suppressed"] += 1
            self._add_float_text(enm["base_pos"], "寒水镇压血月! 本回合回血中断!", (0.40, 0.88, 1.0, 1.0), scale=3.0)
            self._emit_combat_event("PHASE6_BLOOD_MOON_SUPPRESSED", by_element="WATER")

        # Painted Skin Demon active mechanic: shattering her disguised skin shield triggers +15 bonus True Damage!
        if prev_shd > 0 and enm["shield"] == 0 and enm.get("disguised") and enm["hp"] > 0:
            enm["disguised"] = False
            enm["hp"] = max(0, enm["hp"] - 15)
            self._add_float_text(enm["base_pos"], "破皮显形!! +15真伤!", (1.0, 0.90, 0.30, 1.0), scale=3.5)
        enm["recoil"] = 1.35 if big else 1.0
        self.hitstop_timer = 0.065 if big else 0.032
        self.shake_timer = 0.22 if big else 0.14
        self.shake_strength = 26.0 if big else 13.0
        self._spawn_impact_fx(enm["base_pos"], elem, big=big)
        self._add_slash_vfx(enm["base_pos"], elem)

        col = (1.0, 0.88, 0.22, 1.0) if big else (1.0, 0.44, 0.30, 1.0)
        self._add_float_text(enm["base_pos"], f"-{amount}{suffix}", col, scale=(4.0 if big else 3.2))

        # Hextech Crimson Siphon: 18% Omnivamp lifesteal!
        if self._has_hex("HEX_VAMP") and amount > 0:
            heal = max(1, int(round(amount * 0.18)))
            self.hero_hp = min(self.hero_max_hp, self.hero_hp + heal)
            self._add_float_text(self.hero_base_loc, f"+{heal} 吸血", (0.42, 1.0, 0.62, 1.0), 2.5)

        # BOSS PHASE 2 MOLTEN ENRAGE (triggers once when Boss drops below 50% HP!)
        if (
            "BOSS" in enm["name"]
            and enm["hp"] > 0
            and not self.boss_enraged
            and enm["hp"] <= enm["max_hp"] * 0.5
        ):
            self.boss_enraged = True
            self.boss_blood_moon_active = True
            if hasattr(self, "_switch_bgm_state"):
                self._switch_bgm_state("BOSS_P2")
            if hasattr(self, "_apply_phase12_stage_atmosphere"):
                self._apply_phase12_stage_atmosphere(boss_phase2=True)
            if getattr(self, "p121_stage", None) is not None:
                self.p121_stage.trigger_boss_phase2_3d_transform(enm["slot"])
            self._play_sfx("SFX_BossHeavySlam", pitch=0.92, vol=1.0)
            enm["base_scale"] = float(enm.get("base_scale", 4.45)) * 1.18
            enm["shield"] += 30
            enm["atk"] += 6
            enm["intent_type"] = "HEAVY"
            enm["intent_val"] = enm["atk"] + 10
            self._play_sfx("SFX_FireExplosion", pitch=0.72, vol=1.0)
            self._play_sfx("SFX_AnvilForge", pitch=0.78, vol=1.0)
            self._spawn_impact_fx(enm["base_pos"], "FIRE", big=True)
            self._trigger_screen_flash(1.0, 0.25, 0.08, 0.35)
            self._trigger_cutin("黑山老妖 · 百鬼迎亲狂暴！", "幽冥鬼火护盾+30 · 招魂幡动鬼将复生！", (1.0, 0.32, 0.18, 1.0), "CHAR_BlackMountainBoss", 2.4)
            self._add_float_text(enm["base_pos"], "BOSS 二阶段狂暴!! +30护盾", (1.0, 0.48, 0.14, 1.0), scale=3.6)
            # Phase D5: Black Mountain Boss 「污秽锁槽」 seals player's GUARD/BLADE slot with yin-earth chains!
            sf_b = getattr(self, "sword_forge", None)
            if sf_b is not None:
                lk = sf_b.lock_slot("GUARD", counter_element="WOOD")
                if lk:
                    self._add_float_text(self.hero_base_loc, lk["label"], (0.98, 0.30, 0.24, 1.0), scale=3.0)
            self._emit_combat_event(
                "BOSS_PHASE_2_TRIGGERED",
                boss_name=enm["name"],
                boss_hp=enm["hp"],
                boss_shield=enm["shield"],
                boss_atk=enm["atk"],
            )
            # Revive fallen guard OR summon a fresh 36-HP Wraith for true Boss Phase 2 tension!
            revived_any = False
            for ally in self.enemies:
                if ally["slot"] != enm["slot"] and ally["hp"] <= 0:
                    ally["hp"] = max(24, ally["max_hp"] // 2)
                    ally["display_hp"] = float(ally["hp"])
                    ally["shield"] = 12
                    ally["death_timer"] = 0.0
                    a_act = self.enemy_actors.get(ally["slot"])
                    if a_act:
                        a_act.set_actor_location(ally["base_pos"], False, False)
                    self._add_float_text(ally["base_pos"], "百鬼迎亲 · 鬼将复生!!", (0.95, 0.35, 0.85, 1.0), scale=3.2)
                    revived_any = True
            if not revived_any and len(self._living_enemies()) < 2:
                used_slots = {int(e["slot"]) for e in self.enemies}
                open_slot = next((s for s in (0, 1, 2) if s not in used_slots), 0)
                wraith = {
                    "slot": open_slot, "label": f"ENEMY_SLOT_{open_slot}", "name": "幽冥鬼卒 [召唤]",
                    "story": "《黑山》", "skin_skill": None, "is_hd25d": True, "base_scale": 3.0,
                    "base_mat": f"{MAT_PKG}/MI_CHAR_Jiangshi", "hp": 36, "display_hp": 36.0, "max_hp": 36,
                    "shield": 8, "atk": 12, "element": "WATER", "weakness": "EARTH", "stagger": 1, "max_stagger": 1,
                    "elite": False, "xp": 15, "ore": 0, "broken": False, "burn_stacks": 0, "statuses": [],
                    "base_pos": unreal.Vector(240.0, -140.0, 176.0), "recoil": 0.0, "lunge": 0.0,
                    "anim_timer": 0.0, "death_timer": 0.0, "intent_type": "ATK", "intent_val": 12,
                }
                self.enemies.append(wraith)
                self._add_float_text(wraith["base_pos"], "百鬼召唤 · 幽冥鬼卒!!", (0.95, 0.35, 0.85, 1.0), scale=3.2)

        if enm["hp"] == 0:
            enm["death_timer"] = 1.35
            self._play_char_anim(self.enemy_actors.get(enm["slot"]), self.anim_death, False, 1.1)
            self._add_float_text(
                unreal.Vector(enm["base_pos"].x, enm["base_pos"].y, enm["base_pos"].z + 55.0),
                "已击败!",
                (0.48, 1.0, 0.62, 1.0),
                scale=3.4,
            )
            self._grant_xp_and_loot(enm)

    def _on_wave_cleared(self) -> None:
        self.selected_hand_idx = None
        if self.tutorial.is_active:
            outcome = self.tutorial.on_encounter_cleared()
            if outcome == "NEXT_TUTORIAL_STAGE":
                self._load_tutorial_stage_encounter()
                return
            if outcome == "TUTORIAL_COMPLETED":
                self._tutorial_encounter_title = ""
                self.start_new_run(open_class_select=True)
                return
        if self.phase == "HEX_CHOICE":
            self.hex_return_phase = "WAVE_CLEAR"
            return
        self._finish_wave_clear_transition()

    def _finish_wave_clear_transition(self) -> None:
        if self.phase in {"VICTORY", "DEFEAT", "REWARD"}:
            return
        rew_cfg = (self.level_spec or {}).get("reward_config") or {}
        ore_bonus = int(rew_cfg.get("bonus_ore", 2))
        self.forge_ore += ore_bonus
        waves_total = len(self.active_waves or WAVES_CONFIG)
        is_final_boss = (self.current_layer >= len(self.act_map) - 1) if self.act_map else (self.wave_idx >= waves_total - 1)
        if is_final_boss:
            self.phase = "VICTORY"
            self.max_calamity_unlocked = min(len(CALAMITY_TIERS) - 1, max(self.max_calamity_unlocked, self.calamity_tier + 1))
            self._show_banner("UI_Banner_Victory", 999.0)
            self._play_sfx("SFX_ComboCrit", pitch=1.12, vol=1.0)
            self._emit_combat_event(
                "RUN_VICTORY",
                hero_hp=self.hero_hp,
                gold=self.gold,
                forge_ore=self.forge_ore,
                ore_bonus=ore_bonus,
            )
            return

        cur_nd = self._find_act_node(self.current_node_id) if self.current_node_id else None
        normal_gold = int(rew_cfg.get("victory_gold", 38))
        gold_gain = max(65, normal_gold + 20) if (cur_nd and cur_nd["type"] == "ELITE") else normal_gold
        self.gold += gold_gain
        self._add_float_text(self.hero_base_loc, f"+{gold_gain} 铜钱!", (1.0, 0.88, 0.34, 1.0), 3.0)

        self.phase = "REWARD"
        self.hand = []
        self._show_banner("UI_Banner_Reward", 999.0)
        self._play_sfx("SFX_ComboCrit", pitch=1.04, vol=0.90)
        n_picks = max(1, min(len(REWARD_POOL), int(rew_cfg.get("grant_card_reward_choices", 3))))
        if self._is_modern_balanced_release():
            # Stage C Build-Aware Growth: slot 0 favors player's dominant Wu Xing element or its Sheng partner!
            el_cnt: dict[str, int] = {}
            for dcid in self.master_deck:
                delm = self.catalog.get(dcid, {}).get("element", "METAL")
                el_cnt[delm] = el_cnt.get(delm, 0) + 1
            dom_el = max(el_cnt.items(), key=lambda kv: kv[1])[0] if el_cnt else "FIRE"
            sheng_nxt = WX_SHENG.get(dom_el, ("FIRE", ""))[0]
            syn_pool = [c for c in REWARD_POOL if self.catalog.get(c, {}).get("element") in {dom_el, sheng_nxt}]
            picks = [random.choice(syn_pool)] if syn_pool else []
            rem_pool = [c for c in REWARD_POOL if c not in picks]
            picks += random.sample(rem_pool, min(len(rem_pool), max(0, n_picks - len(picks))))
            extra_pool = [c for c in REWARD_POOL if c not in picks]
            self.reward_choices = picks + ([random.choice(extra_pool)] if extra_pool else [])
        else:
            picks = random.sample(REWARD_POOL, n_picks)
            pact_cid = PACT_FORGE_POOL[self.forged_count % len(PACT_FORGE_POOL)]
            self.reward_choices = picks + [pact_cid]
        self._emit_combat_event(
            "WAVE_CLEARED",
            gold_gain=gold_gain,
            gold_after=self.gold,
            ore_bonus=ore_bonus,
            forge_ore_after=self.forge_ore,
            reward_choices=list(self.reward_choices),
        )

    def _pick_reward(self, reward_idx: int) -> None:
        if self.phase != "REWARD":
            return
        if reward_idx == -1:
            self.gold += 25
            # Stage C Growth Tradeoff: skipping card grants +25 gold + 1 random backpack pill refill!
            if self.bag_items:
                refill = random.choice(self.bag_items)
                refill["qty"] = int(refill.get("qty", 0)) + 1
                self._add_float_text(self.hero_base_loc, f"跳过选牌 +25铜钱 +1{refill['name']}!", (1.0, 0.88, 0.36, 1.0), 2.8)
            else:
                self._add_float_text(self.hero_base_loc, "跳过选牌 +25铜钱!", (1.0, 0.88, 0.36, 1.0), 2.8)
        elif 0 <= reward_idx < len(self.reward_choices):
            cid = self.reward_choices[reward_idx]
            self.master_deck.append(cid)
            if reward_idx == 3:
                self.forged_count += 1
                self._play_sfx("SFX_AnvilForge", pitch=1.0, vol=0.95)
            else:
                self._play_sfx("SFX_CardPlay", pitch=1.10, vol=0.88)
        if self._is_modern_balanced_release():
            heal_amt = 3 if self._is_p14_balanced_release() else 4
        else:
            heal_amt = 6 if self.calamity_tier >= 2 else 12
        self.hero_hp = min(self.hero_max_hp, self.hero_hp + heal_amt)
        self.banner_active = None
        if self.act_map and self.current_layer < len(self.act_map) - 1:
            self.phase = "ACT_MAP"
        else:
            self._open_liaozhai_event()

    def _open_liaozhai_event(self) -> None:
        """Pick an unseen Liaozhai narrative event (Wave 1 clear prioritizes Xiaoqian / Yingning companion recruit!)."""
        pool = [e for e in self.events_pool if e["id"] not in self.seen_event_ids]
        if not pool:
            pool = list(self.events_pool)
        if not pool:
            self.phase = "MAP_CHOICE"
            self._show_banner("UI_Banner_MapChoice", 999.0)
            return
        if self.wave_idx == 0:
            evt = next((e for e in pool if e["id"] == "EVT_XIAOQIAN"), pool[0])
        elif self.wave_idx == 1:
            evt = next((e for e in pool if e["id"] == "EVT_YINGNING"), pool[0])
        else:
            evt = pool[0]
        self.seen_event_ids.add(evt["id"])
        self.current_event = evt
        self.hovered_event_idx = None
        self.banner_active = None
        self.phase = "EVENT_CHOICE"
        self._play_sfx("SFX_ComboCrit", pitch=1.02, vol=0.85)

    def _pick_event_option(self, opt_idx: int) -> None:
        if self.phase != "EVENT_CHOICE" or not self.current_event:
            return
        opts = self.current_event.get("options", [])
        if opt_idx < 0 or opt_idx >= len(opts):
            return
        act = opts[opt_idx]["action"]
        self.current_event = None
        self._play_sfx("SFX_AnvilForge", pitch=1.04, vol=0.9)

        is_p14 = self._is_p14_balanced_release()
        if act == "RECRUIT_XIAOQIAN":
            if is_p14:
                self.hero_hp = max(1, self.hero_hp - 12)
            if not any(c["id"] == "XIAOQIAN" for c in self.companions):
                desc_xq = "血契代价-12命 · 回合末全体5伤 + 首回合+1能" if is_p14 else "回合末全体9伤 + 下回合+1能"
                self.companions.append({"id": "XIAOQIAN", "name": "灵侍·聂小倩", "desc": desc_xq})
            self._trigger_cutin("结契灵侍 · 聂小倩！", "每回合末自动施放【幽兰摄魂】" + ("（首回合赐+1能）" if is_p14 else "并赐予 +1 能量！"), (0.38, 0.96, 0.88, 1.0), "CHAR_Hero", 0.92)
        elif act == "XIAOQIAN_TREASURE":
            if is_p14:
                if self.gold >= 35:
                    self.gold -= 35
                else:
                    self.hero_hp = max(1, self.hero_hp - 8)
                self.forge_ore += 2
            else:
                self.forge_ore += 4
            if not self._has_relic("JADE_URN"):
                self.relics.append({"id": "JADE_URN", "name": f"白玉骨灰坛 (每回合+{5 if is_p14 else 10}盾)", "flash": 1.6})
        elif act == "BLOOD_TEMPER":
            self.hero_hp = max(1, self.hero_hp - (14 if is_p14 else 12))
            self.weapon_level = min(len(WEAPON_TIERS) - 1, self.weapon_level + 1)
            self.bonus_card_dmg += 3 if is_p14 else 5
            self._sync_hero_weapon_visuals()
        elif act == "RECRUIT_YINGNING":
            if is_p14:
                self.hero_hp = max(1, self.hero_hp - 10)
            if not any(c["id"] == "YINGNING" for c in self.companions):
                desc_yn = "血契代价-10命 · 回合末全体6木伤+挂[木印]" if is_p14 else "回合末全体10木伤+挂[木印]"
                self.companions.append({"id": "YINGNING", "name": "灵侍·婴宁", "desc": desc_yn})
            self._trigger_cutin("结契灵侍 · 婴宁！", "每回合末自动洒下【曼陀罗花雨】全体挂[木印]！", (0.34, 0.98, 0.56, 1.0), "CHAR_Hero", 0.92)
        elif act == "FULL_HEAL_MAXHP":
            if is_p14:
                if self.gold >= 45:
                    self.gold -= 45
                    self._add_max_hp_capped(8)
                    self.hero_hp = min(self.hero_max_hp, self.hero_hp + int(round(self.hero_max_hp * 0.50)))
                else:
                    self._add_max_hp_capped(5)
                    self.hero_hp = min(self.hero_max_hp, self.hero_hp + int(round(self.hero_max_hp * 0.30)))
            else:
                self.hero_max_hp += 15
                self.hero_hp = self.hero_max_hp
            self.hero_display_hp = float(self.hero_hp)
        elif act == "TRIGGER_HEX":
            if is_p14 and len(self.hex_augments) >= 2:
                self.gold += 25
                self.forge_ore += 1
            else:
                if is_p14:
                    self.hero_hp = max(1, self.hero_hp - 8)
                self._trigger_hex_choice("婴宁赐福 · 狐仙剑铭三选一！", "ACT_MAP")
                return
        elif act == "RELIC_WALLWALK":
            if is_p14:
                self.hero_hp = max(1, self.hero_hp - 14)
            else:
                self.max_energy = min(5, self.max_energy + 1)
            if not self._has_relic("WALLWALK"):
                lbl_ww = "穿墙玄符 (首牌0费)" if is_p14 else "穿墙玄符 (首牌0费+1能上限)"
                self.relics.append({"id": "WALLWALK", "name": lbl_ww, "flash": 1.6})
        elif act == "RELIC_THUNDER_SEAL":
            if is_p14:
                if self.gold >= 30:
                    self.gold -= 30
                else:
                    self.hero_hp = max(1, self.hero_hp - 8)
                self.forge_ore += 2
            else:
                self.forge_ore += 3
            if not self._has_relic("THUNDER_SEAL"):
                self.relics.append({"id": "THUNDER_SEAL", "name": "天雷符箓 (开局满格大招)", "flash": 1.6})
        elif act == "REST_AND_EDGE":
            self.hero_hp = min(self.hero_max_hp, self.hero_hp + (18 if is_p14 else 35))
            self.bonus_card_dmg += 2 if is_p14 else 4
        elif act == "RELIC_LINGLONG_HEART":
            self.hero_hp = max(1, self.hero_hp - (16 if is_p14 else 14))
            self.bonus_card_dmg += 3 if is_p14 else 6
            if not self._has_relic("LINGLONG_HEART"):
                lbl_lh = "七窍玲珑心 (+1抽牌+3全攻)" if is_p14 else "七窍玲珑心 (+1抽牌+6全攻)"
                self.relics.append({"id": "LINGLONG_HEART", "name": lbl_lh, "flash": 1.6})
        elif act == "JUDGE_FORGE_BLESS":
            self.weapon_level = min(len(WEAPON_TIERS) - 1, self.weapon_level + 1)
            self._sync_hero_weapon_visuals()
            self.trigger_live_aigc_card_forge(allow_outside_combat=True)
            self.phase = "ACT_MAP" if self.act_map else "PLAYER_TURN"
            if is_p14:
                if self.gold >= 25:
                    self.gold -= 25
                else:
                    self.hero_hp = max(1, self.hero_hp - 8)
            return
        elif act == "SOUL_PILL":
            if is_p14:
                if self.gold >= 40:
                    self.gold -= 40
                    self._add_max_hp_capped(6)
                    self.hero_hp = min(self.hero_max_hp, self.hero_hp + 20)
                    self.forge_ore += 1
                else:
                    self._add_max_hp_capped(4)
                    self.hero_hp = min(self.hero_max_hp, self.hero_hp + 14)
            else:
                self.hero_max_hp += 20
                self.hero_hp = min(self.hero_max_hp, self.hero_hp + 40)
                self.forge_ore += 2

        self.phase = "ACT_MAP" if self.act_map else "PLAYER_TURN"

    def _trigger_companion_assists(self) -> None:
        """Execute end-of-turn automatic follow-up strikes from recruited Liaozhai Spirit Companions!"""
        if not self.companions or not self._living_enemies():
            return
        for comp in self.companions:
            living = self._living_enemies()
            if not living:
                break
            if comp["id"] == "XIAOQIAN":
                self._play_sfx("SFX_FrostShatter", pitch=1.04, vol=0.85)
                xq_dmg = 5 if self._is_p14_balanced_release() else 9
                for enm in living:
                    self._add_lightning_bolt(self.hero_base_loc, enm["base_pos"], (0.38, 0.96, 0.92, 1.0))
                    self._damage_enemy(enm, xq_dmg, "WATER", " 幽兰摄魂!")
            elif comp["id"] == "YINGNING":
                self._play_sfx("SFX_CardPlay", pitch=1.08, vol=0.85)
                yn_dmg = 6 if self._is_p14_balanced_release() else 10
                for enm in living:
                    self._add_lightning_bolt(self.hero_base_loc, enm["base_pos"], (0.32, 0.98, 0.56, 1.0))
                    if "WOOD" not in enm["statuses"]:
                        enm["statuses"].append("WOOD")
                    self._damage_enemy(enm, yn_dmg, "WOOD", " 曼陀罗花雨[木]!")

    def _pick_map_route(self, route_idx: int) -> None:
        if self.phase != "MAP_CHOICE":
            return
        if route_idx == 0:
            # Left Path: ELITE FORGE (+1 Max Energy permanently + Instant Live AI Forged Card!)
            self.max_energy = min(4, self.max_energy + 1)
            self.relics.append({"id": "RIFT_CORE", "name": "精英核心 (能量上限+1)", "flash": 1.8})
            self._play_sfx("SFX_AnvilForge", pitch=1.08, vol=1.0)
            self.banner_active = None
            self._start_wave(self.wave_idx + 1)
            self.trigger_live_aigc_card_forge()
        else:
            # Right Path: CAMPFIRE QUENCH (+35 HP Heal + Permanently +4 DMG to ALL attack cards!)
            self.hero_hp = min(self.hero_max_hp, self.hero_hp + 35)
            self.bonus_card_dmg += 4
            self.relics.append({"id": "QUENCH_EDGE", "name": f"淬火锋刃 (全攻击+{self.bonus_card_dmg}伤)", "flash": 1.8})
            self._play_sfx("SFX_ComboCrit", pitch=1.12, vol=0.95)
            self.banner_active = None
            self._start_wave(self.wave_idx + 1)

    def trigger_sword_ultimate(self) -> bool:
        """Phase D5: Cast zero-cost 【五行剑诀】 when Sword Intent reaches 100%."""
        sf = getattr(self, "sword_forge", None)
        if sf is None or not sf.is_ultimate_ready():
            return False
        living = self._living_enemies()
        if not living:
            return False
        hero_st = {"hp": self.hero_hp, "max_hp": self.hero_max_hp, "shield": self.hero_shield}
        res = sf.cast_sword_ultimate(living, hero_st)
        if not res.get("cast"):
            return False
        self.hero_hp = int(hero_st["hp"])
        self.hero_shield = int(hero_st["shield"])
        art = res["art"]
        self.sword_ult_flash_timer = 0.22
        self.hit_stop_timer = max(float(getattr(self, "hit_stop_timer", 0.0)), 0.090)
        self.screen_shake = max(float(getattr(self, "screen_shake", 0.0)), 8.0)
        self._play_sfx("SFX_ComboCrit", pitch=1.26, vol=1.0)
        self._play_sfx("SFX_AnvilForge", pitch=1.08, vol=0.95)
        for enm in living:
            self._d2_fx.append((enm["base_pos"], "ULTIMATE", self.elapsed_time))
            self._add_float_text(enm["base_pos"], f"-{art['damage']} 【{art['name']}】!!", (1.0, 0.88, 0.34, 1.0), 3.6)
        self._trigger_cutin(f"五行剑诀 · {art['name']}！", art["desc"], (1.0, 0.86, 0.32, 1.0), "CHAR_Hero", 1.35)
        return True

    def end_player_turn(self) -> None:
        if getattr(self, "d2_guide_step", 3) == 2:
            self._d2_finish_guide()
        if self.phase in {"VICTORY", "DEFEAT"}:
            if self.tutorial.is_active:
                self.retry_tutorial_stage()
            else:
                self.start_new_run(open_class_select=True)
            return
        if self.phase != "PLAYER_TURN" or self.flying_card is not None:
            return
        if self.tutorial.is_active:
            ok_act, msg_act = self.tutorial.is_action_allowed(
                "END_TURN", hand=self.hand, catalog=self.catalog, energy=self.energy
            )
            if not ok_act:
                self._add_float_text(self.hero_base_loc, msg_act, (1.0, 0.86, 0.36, 1.0), 2.6)
                return
        self.bell_wobble = 1.0
        if self.tutorial_step < 3:
            self.tutorial_step = 3
        self._play_sfx("SFX_ShieldClang", pitch=1.04, vol=0.78)
        # Phase D5: Execute TASSEL (剑穗) end-of-turn resource conversion
        sf_end = getattr(self, "sword_forge", None)
        if sf_end is not None:
            hero_st = {"hp": self.hero_hp, "max_hp": self.hero_max_hp, "shield": self.hero_shield}
            t_res = sf_end.on_turn_end(self.energy, self._living_enemies(), hero_st)
            self.hero_hp = int(hero_st["hp"])
            self.hero_shield = int(hero_st["shield"])
            for ev_txt in t_res.get("events", []):
                self._add_float_text(self.hero_base_loc, ev_txt, (0.58, 0.94, 0.86, 1.0), 2.6)

        kept_hand: list[str] = []
        for idx_h, cid in enumerate(self.hand):
            if self.catalog.get(cid, {}).get("retain") or idx_h == self.manual_retain_idx:
                kept_hand.append(cid)
            else:
                self.discard_pile.append(cid)
        self.hand = kept_hand
        self.manual_retain_idx = None
        self.selected_hand_idx = None
        self.dragging_card_idx = None

        self.action_queue = []
        for enm in self._living_enemies():
            if self._has_relic("GHOST_EMBER"):
                enm["burn_stacks"] = int(enm.get("burn_stacks", 0)) + 2
            if "BURNING" in enm["statuses"]:
                enm["burn_stacks"] = int(enm.get("burn_stacks", 0)) + 5
                enm["statuses"].remove("BURNING")
            if int(enm.get("burn_stacks", 0)) > 0:
                self.action_queue.append({"kind": "BURN", "enemy": enm})
        for comp in self.companions:
            self.action_queue.append({"kind": "COMPANION", "comp": comp})
        self.action_queue.append({"kind": "START_ENEMY_TURN"})
        self.action_queue_timer = 0.14
        self.phase = "END_RESOLVE"

    def _step_action_queue(self, dt: float) -> None:
        if self.phase != "END_RESOLVE":
            return
        self.action_queue_timer -= dt
        if self.action_queue_timer > 0.0:
            return
        if not self.action_queue:
            self.phase = "ENEMY_TURN"
            self.enemy_turn_queue = list(self._living_enemies())
            self.enemy_turn_timer = 0.24
            return
        ev = self.action_queue.pop(0)
        if ev["kind"] == "BURN":
            enm = ev["enemy"]
            if enm["hp"] > 0 and int(enm.get("burn_stacks", 0)) > 0:
                hp_b = int(enm["hp"])
                b_dmg = int(enm["burn_stacks"])
                enm["burn_stacks"] = max(0, int(b_dmg * 0.7))
                self._damage_enemy(enm, b_dmg, "FIRE", f" 业火灼烧({b_dmg})")
                self._emit_combat_event(
                    "BURN_DOT_RESOLVED",
                    enemy_slot=enm["slot"],
                    enemy_label=enm.get("label", f"ENEMY_SLOT_{enm['slot']}"),
                    enemy_name=enm.get("name", ""),
                    burn_dmg=b_dmg,
                    hp_before=hp_b,
                    hp_after=int(enm["hp"]),
                    burn_stacks_after=int(enm["burn_stacks"]),
                )
                self.action_queue_timer = 0.30
            else:
                self.action_queue_timer = 0.02
        elif ev["kind"] == "COMPANION":
            comp = ev["comp"]
            living = self._living_enemies()
            if living:
                if comp["id"] == "XIAOQIAN":
                    self._play_sfx("SFX_FrostShatter", pitch=1.04, vol=0.82)
                    for enm in living:
                        self._add_lightning_bolt(self.hero_base_loc, enm["base_pos"], (0.38, 0.96, 0.92, 1.0))
                        self._damage_enemy(enm, 8, "WATER", " 幽兰摄魂!")
                elif comp["id"] == "YINGNING":
                    self._play_sfx("SFX_CardPlay", pitch=1.06, vol=0.82)
                    for enm in living:
                        self._add_lightning_bolt(self.hero_base_loc, enm["base_pos"], (0.32, 0.98, 0.56, 1.0))
                        if "WOOD" not in enm["statuses"]:
                            enm["statuses"].append("WOOD")
                        self._damage_enemy(enm, 8, "WOOD", " 曼陀罗花雨[木]!")
                self.action_queue_timer = 0.34
            else:
                self.action_queue_timer = 0.02
        elif ev["kind"] == "START_ENEMY_TURN":
            if not self._living_enemies():
                self._on_wave_cleared()
                return
            self.phase = "ENEMY_TURN"
            self.enemy_turn_queue = list(self._living_enemies())
            self.enemy_turn_timer = 0.24
            return
        if self.phase == "END_RESOLVE" and not self._living_enemies():
            self.action_queue = []
            self._on_wave_cleared()

    def _step_enemy_turn(self, dt: float) -> None:
        if self.phase != "ENEMY_TURN":
            return
        self.enemy_turn_timer -= dt
        if self.enemy_turn_timer > 0.0:
            return
        if not self.enemy_turn_queue:
            if not self._living_enemies():
                self._on_wave_cleared()
                return
            self.turn_num += 1
            self._begin_player_turn()
            return

        enm = self.enemy_turn_queue.pop(0)
        if enm["hp"] <= 0:
            self.enemy_turn_timer = 0.05
            return

        # Broken / Stunned enemies SKIP their deadly attack!
        if enm.get("broken") or enm.get("intent_type") == "STUNNED":
            self._add_float_text(enm["base_pos"], "眩晕! 跳过本回合!", (1.0, 0.84, 0.30, 1.0), 3.0)
            self._emit_combat_event(
                "ENEMY_ACTION_RESOLVED",
                enemy_slot=enm["slot"],
                enemy_label=enm.get("label", f"ENEMY_SLOT_{enm['slot']}"),
                enemy_name=enm.get("name", ""),
                intent_type="STUNNED",
                raw_dmg=0,
                shield_absorbed=0,
                hp_loss=0,
                hero_hp_before=self.hero_hp,
                hero_hp_after=self.hero_hp,
                hero_shield_before=self.hero_shield,
                hero_shield_after=self.hero_shield,
            )
            self.enemy_turn_timer = 0.35
            return

        # Adaptive Boss Tactical AI: observes player's dominant Wu Xing element & shifts own element/weakness!
        if "BOSS" in enm["name"] and self.last_turn_elements:
            dom = max(set(self.last_turn_elements), key=self.last_turn_elements.count)
            if dom in WX_KE:
                # Shift Boss element to the one that counters player's spam, changing its weakness accordingly!
                new_boss_elem = WX_WEAK_TO.get(dom, "FIRE")
                new_weak = WX_WEAK_TO.get(new_boss_elem, "WATER")
                if enm.get("weakness") != new_weak:
                    enm["element"] = new_boss_elem
                    enm["weakness"] = new_weak
                    self.agent_telemetry["director"] = (
                        f"自适应BOSS AI: 识破【{ELEM_ZH.get(dom, dom)}】行 -> 切换【{ELEM_ZH.get(new_boss_elem, '')}体·怕{ELEM_ZH.get(new_weak, '')}】!"
                    )

        enm["lunge"] = 1.0
        enm["anim_timer"] = 0.65
        self._play_char_anim(self.enemy_actors.get(enm["slot"]), self.anim_attack, False, 1.3)
        if getattr(self, "p13_stage", None) is not None:
            if "狐魅" in enm["name"] or enm.get("intent_type") == "FOX_FIRE":
                self.p13_stage.trigger_fox_fire_skill(enm["slot"])
            elif enm.get("intent_type") not in {"GUARD", "MIRROR_WARD"}:
                self.p13_stage.spawn_hero_wuxing_burst(self.hero_base_loc, str(enm.get("element", "FIRE")))
        # Authentic Liaozhai Zhiyi demon battle cries!
        taunt_map = [
            ("狐魅", "荒祠狐魅：「荒祠夜冷，且借道长一缕阳火暖灯……」"),
            ("画皮", "画皮妖鬼：「借君好皮囊，换我画中颜！」"),
            ("陆判", "青面陆判：「生死簿上，汝阳寿已尽！」"),
            ("树妖", "千年树妖：「兰若孤魂，尽入老身槐根之下！」"),
            ("僵尸", "黄符僵尸：「百年尸煞冲霄，区区符咒安能镇我！」"),
            ("黑山", "黑山老妖：「百鬼迎亲，谁敢拦本王幽冥法驾！」"),
            ("纸人", "阴司纸人：「冥纸引路，魂归十殿！」"),
        ]
        for kw, line in taunt_map:
            if kw in enm["name"]:
                self.demon_taunt_text = line
                self.demon_taunt_timer = 2.4
                break
        if enm["intent_type"] == "MIRROR_WARD":
            enm["mirror_ward"] = True
            enm["shield"] += 8
            self._play_sfx("SFX_ShieldClang", pitch=1.18, vol=0.92)
            self._spawn_impact_fx(enm["base_pos"], "WATER", big=True)
            self._add_float_text(enm["base_pos"], "镜影反照! +8盾 下击反伤6 (金可碎镜!)", (0.55, 0.96, 1.0, 1.0), 2.9)
            self._emit_combat_event(
                "ENEMY_ACTION_RESOLVED",
                enemy_slot=enm["slot"], enemy_label=enm.get("label", f"ENEMY_SLOT_{enm['slot']}"),
                enemy_name=enm.get("name", ""), intent_type="MIRROR_WARD",
                raw_dmg=0, shield_absorbed=0, hp_loss=0,
                hero_hp_before=self.hero_hp, hero_hp_after=self.hero_hp,
                hero_shield_before=self.hero_shield, hero_shield_after=self.hero_shield,
                enemy_shield_after=int(enm["shield"]),
            )
        elif enm["intent_type"] == "GUARD":
            enm["shield"] += enm["intent_val"]
            # Painted Skin active skill: fake-skin disguise shield (+WOOD aura -> shatter for +15 bonus true dmg!)
            if "画皮" in enm["name"]:
                enm["disguised"] = True
                if "WOOD" not in enm["statuses"]:
                    enm["statuses"].append("WOOD")
                self._add_float_text(enm["base_pos"], f"画皮障眼 +{enm['intent_val']}盾 (破盾+15伤!)", (0.45, 0.98, 0.72, 1.0), 2.8)
            else:
                self._add_float_text(enm["base_pos"], f"+{enm['intent_val']} 护盾", (0.85, 0.85, 0.55, 1.0), 3.0)
            self._play_sfx("SFX_ShieldClang", pitch=0.92, vol=0.85)
            self._spawn_impact_fx(enm["base_pos"], "BRASS")
            self._emit_combat_event(
                "ENEMY_ACTION_RESOLVED",
                enemy_slot=enm["slot"],
                enemy_label=enm.get("label", f"ENEMY_SLOT_{enm['slot']}"),
                enemy_name=enm.get("name", ""),
                intent_type="GUARD",
                raw_dmg=0,
                shield_absorbed=0,
                hp_loss=0,
                hero_hp_before=self.hero_hp,
                hero_hp_after=self.hero_hp,
                hero_shield_before=self.hero_shield,
                hero_shield_after=self.hero_shield,
                enemy_shield_after=int(enm["shield"]),
            )
        else:
            # Unique Liaozhai Demon Active Mechanics on Attack!
            if "判官" in enm["name"] and self.judge_mark_turns == 0:
                self.judge_mark_turns = 2
                self._add_float_text(self.hero_base_loc, "生死簿勾名! 2回合内破防陆判可解!", (1.0, 0.42, 0.48, 1.0), 2.8)
            elif "树妖" in enm["name"] and self.entangled_card_idx is None:
                self.entangled_card_idx = -1  # Will entangle 1 card on next player draw!
                self._add_float_text(self.hero_base_loc, "老槐缠手! 下回合1张牌+1费!", (0.35, 0.94, 0.52, 1.0), 2.7)
            elif enm["intent_type"] == "CURSE_PAPER":
                if "CARD_CursedPaper" not in self.catalog:
                    self.catalog["CARD_CursedPaper"] = {
                        "card_id": "CARD_CursedPaper",
                        "name_zh": "阴司冥纸",
                        "element": "EARTH",
                        "cost": 1,
                        "damage": 0,
                        "shield": 0,
                        "draw": 0,
                        "hits": 1,
                        "target": "SELF",
                        "apply_status": "NONE",
                        "exhaust": True,
                        "tag_zh": "诅咒 · 焚毁消耗",
                        "desc_zh": "阴司诅咒牌：消耗1能量焚毁消除（不占牌库）。",
                    }
                self.discard_pile.append("CARD_CursedPaper")
                self._add_float_text(self.hero_base_loc, "冥纸缠手! 弃牌堆塞入1张【阴司冥纸】!", (0.85, 0.65, 1.0, 1.0), 2.8)
            # Phase 4D/6 Boss Blood-Moon Rule: living summoned Wraith heals Boss +8 HP unless suppressed by Water/Frost!
            if self.boss_blood_moon_active and "BOSS" not in enm["name"]:
                boss_e = next((b for b in self._living_enemies() if "BOSS" in b["name"]), None)
                if boss_e is not None and boss_e["hp"] < boss_e["max_hp"]:
                    if self.boss_blood_moon_suppressed or "FROST" in boss_e.get("statuses", set()):
                        self._add_float_text(boss_e["base_pos"], "血月受水系镇压! 回血失效!", (0.42, 0.90, 1.0, 1.0), 2.7)
                        self._emit_combat_event("PHASE6_BLOOD_MOON_HEAL_BLOCKED", boss_hp=boss_e["hp"])
                    else:
                        boss_e["hp"] = min(boss_e["max_hp"], boss_e["hp"] + 8)
                        self._spawn_impact_fx(boss_e["base_pos"], "WOOD")
                        self._add_float_text(boss_e["base_pos"], "血月献祭 +8生命! (用水系或先斩鬼卒!)", (1.0, 0.35, 0.45, 1.0), 2.7)
            dmg = int(enm["intent_val"])
            if "FROST" in enm["statuses"]:
                dmg = max(4, int(round(dmg * 0.7)))
            hp_before = int(self.hero_hp)
            shd_before = int(self.hero_shield)
            absorbed = min(self.hero_shield, max(0, dmg))
            self.hero_shield -= absorbed
            hp_loss = max(0, dmg) - absorbed
            self.hero_hp = max(0, self.hero_hp - hp_loss)
            self.hero_recoil = 1.0
            if getattr(self, "p13_stage", None) is not None:
                self.p13_stage.trigger_hero_action("HIT_REACT" if hp_loss > 0 else "GUARD")
            self.hitstop_timer = 0.05
            self.shake_timer = 0.20
            self.shake_strength = 18.0
            self._play_sfx("SFX_EnemyHit" if hp_loss > 0 else "SFX_ShieldClang", pitch=0.95, vol=1.0)
            if absorbed > 0:
                self._add_slash_vfx(self.hero_base_loc, "SHIELD")
            if hp_loss > 0:
                self._trigger_screen_flash(0.95, 0.14, 0.12, 0.22)
            self._spawn_impact_fx(self.hero_base_loc, "FIRE")
            self._add_float_text(
                self.hero_base_loc,
                f"-{hp_loss} 生命!" if hp_loss > 0 else "完全格挡!",
                (1.0, 0.26, 0.22, 1.0) if hp_loss > 0 else (0.45, 0.92, 1.0, 1.0),
                scale=3.4,
            )
            enm_ev = self._emit_combat_event(
                "ENEMY_ACTION_RESOLVED",
                enemy_slot=enm["slot"],
                enemy_label=enm.get("label", f"ENEMY_SLOT_{enm['slot']}"),
                enemy_name=enm.get("name", ""),
                intent_type=str(enm.get("intent_type", "ATK")),
                raw_dmg=dmg,
                shield_absorbed=absorbed,
                hp_loss=hp_loss,
                hero_hp_before=hp_before,
                hero_hp_after=int(self.hero_hp),
                hero_shield_before=shd_before,
                hero_shield_after=int(self.hero_shield),
            )
            if self.tutorial.is_active:
                self.tutorial.on_enemy_action(enm_ev)
            if self.hero_hp <= 0:
                self._enter_defeat(killer_name=str(enm.get("name", "")))
                return
            # Counter-damage only resolves if the Hero survived the strike!
            if absorbed > 0 and self._has_hex("HEX_IRON_WALL") and enm["hp"] > 0:
                self._damage_enemy(enm, 10, "FIRE", " 铁壁反伤!")
            if self.hero_thorns > 0 and enm["hp"] > 0:
                self._damage_enemy(enm, self.hero_thorns, "METAL", " 八门反震!")
            if self.phase == "ENEMY_TURN" and not self._living_enemies():
                self.enemy_turn_queue = []
                self._on_wave_cleared()
                return

        self.enemy_turn_timer = 0.46

    def tick(self, dt: float) -> None:
        self.elapsed_time += dt
        d2_state = ("EXPLORE" if self.phase in {"CLASS_SELECT", "ACT_MAP", "EVENT_CHOICE", "SHOP", "REST"}
                    else "BOSS" if any("BOSS" in e["name"] and e["hp"] > 0 for e in self.enemies)
                    else "COMBAT")
        if not hasattr(self, "flow_music"):
            try:
                from aegis_tools.rift_game.juice_audio import FlowMusicController, JuiceFeedbackController
                self.flow_music = FlowMusicController()
                self.juice_ctrl = JuiceFeedbackController()
            except Exception:
                self.flow_music = None
                self.juice_ctrl = None
        if getattr(self, "flow_music", None) is not None:
            self.flow_music.tick(dt)
            if getattr(self, "d2_balance", False):
                stable = self.flow_music.request_state(d2_state, dt)
                if stable:
                    self._d2_music(stable)
        if getattr(self, "juice_ctrl", None) is not None:
            self.juice_ctrl.tick(dt)

        # Crisp Hit-Stop freeze frame on big strikes!
        if self.hitstop_timer > 0.0:
            self.hitstop_timer = max(0.0, self.hitstop_timer - dt)
            return

        # Organic brazier/candle flicker
        for idx, bl in enumerate(self.brazier_lights):
            if bl:
                base_int = 14.0 if idx < 2 else 8.0
                flicker = math.sin(self.elapsed_time * (6.2 + idx * 1.3) + idx * 2.1) * 1.6 + math.sin(self.elapsed_time * 13.7 + idx) * 0.8
                bl.point_light_component.set_intensity(max(4.0, base_int + flicker))

        # Keep unused 3D card mesh pool hidden cleanly below tabletop
        for ca in self.hand_actors:
            if ca and ca.get_actor_location().z > -300.0:
                ca.set_actor_location(unreal.Vector(0.0, 0.0, -520.0), False, False)
        for ra in self.reward_actors:
            if ra and ra.get_actor_location().z > -300.0:
                ra.set_actor_location(unreal.Vector(0.0, 0.0, -520.0), False, False)

        # 1. Progressive Keyboard Shortcuts (gated by wave unlock or [F9] full-unlock mode!)
        if self.pc.was_input_key_just_pressed(_ue_key("F8")) and getattr(self, "d2_guide_step", 3) < 3:
            self._d2_finish_guide()
        if self.pc.was_input_key_just_pressed(_ue_key("F8")) and self.tutorial.is_active:
            self.skip_tutorial_to_full_mode()
            return
        if self.pc.was_input_key_just_pressed(_ue_key("R")):
            if self.tutorial.is_active:
                self.retry_tutorial_stage()
            else:
                self.start_new_run()
            return
        if self.pc.was_input_key_just_pressed(_ue_key("F9")):
            self.unlock_all_mode = not self.unlock_all_mode
            self.tutorial_step = 3
            self._add_float_text(
                self.hero_base_loc,
                "已开启全功能解锁模式 [F9]" if self.unlock_all_mode else "已恢复渐进式引导模式",
                (1.0, 0.88, 0.36, 1.0),
                2.8,
            )
        if self.pc.was_input_key_just_pressed(_ue_key("G")):
            self.show_agent_hud = not self.show_agent_hud
        if self.pc.was_input_key_just_pressed(_ue_key("B")):
            self.run_live_500_balance_audit()
        if self.pc.was_input_key_just_pressed(_ue_key("C")) and self.is_unlocked("fusion") and self.phase == "PLAYER_TURN" and len(self.hand) >= 2:
            self.fusion_mode = not self.fusion_mode
            self.fusion_first_idx = None
            self.selected_hand_idx = None
            self._play_sfx("SFX_CardHover", pitch=1.08, vol=0.8)
        if self.pc.was_input_key_just_pressed(_ue_key("F12")):
            self.dev_overlay_enabled = not getattr(self, "dev_overlay_enabled", False)
        if self.pc.was_input_key_just_pressed(_ue_key("F")) and self.is_unlocked("aigc_forge"):
            self.trigger_live_aigc_card_forge()
        if self.pc.was_input_key_just_pressed(_ue_key("U")) and self.is_unlocked("forge"):
            self.upgrade_hero_weapon()
        if self.pc.was_input_key_just_pressed(_ue_key("T")) and self.is_unlocked("tribulation"):
            self.tribulation_forge_weapon()
        if self.pc.was_input_key_just_pressed(_ue_key("Q")) and self.is_unlocked("skin"):
            self.unleash_stolen_skin()
        if self.pc.was_input_key_just_pressed(_ue_key("V")) and self.is_unlocked("mulligan"):
            self.bagua_mulligan_hand()
        if self.pc.was_input_key_just_pressed(_ue_key("X")):
            self.shift_card_element()
        if self.pc.was_input_key_just_pressed(_ue_key("D")) and self.phase in {"PLAYER_TURN", "ENEMY_TURN", "END_RESOLVE"}:
            self.pile_view_mode = "DRAW" if self.pile_view_mode is None else ("DISCARD" if self.pile_view_mode == "DRAW" else None)
        if self.pc.was_input_key_just_pressed(_ue_key("M")):
            self.toggle_bgm()
        if self.pc.was_input_key_just_pressed(_ue_key("E")) and self.is_unlocked("ultimate"):
            self.unleash_forge_ultimate()
        if self.pc.was_input_key_just_pressed(_ue_key("SpaceBar")):
            self.end_player_turn()
        if self.pc.was_input_key_just_pressed(_ue_key("RightMouseButton")):
            if self.phase == "PLAYER_TURN" and self.hovered_card_idx is not None:
                # Right-click toggles [保留] gold lock on 1 strategic card in hand!
                self.manual_retain_idx = None if self.manual_retain_idx == self.hovered_card_idx else self.hovered_card_idx
                self._play_sfx("SFX_CardHover", pitch=1.08, vol=0.8)
                self._add_float_text(
                    self.hero_base_loc,
                    "已锁定【保留】至下回合!" if self.manual_retain_idx is not None else "已取消保留",
                    (1.0, 0.88, 0.36, 1.0),
                    2.5,
                )
            else:
                self.selected_hand_idx = None
                self.fusion_mode = False
                self.fusion_first_idx = None
                self.dragging_card_idx = None
                self.pile_view_mode = None

        num_keys = ["One", "Two", "Three", "Four", "Five", "Six", "Seven"]
        if self.phase == "PLAYER_TURN":
            for idx, kname in enumerate(num_keys):
                if idx < len(self.hand) and self.pc.was_input_key_just_pressed(_ue_key(kname)):
                    self._play_card(idx, None)
                    break
        elif self.phase == "REWARD" and self.reward_choices:
            vis_n = min(3, len(self.reward_choices))
            for idx, kname in enumerate(num_keys[:vis_n]):
                if self.pc.was_input_key_just_pressed(_ue_key(kname)):
                    self._pick_reward(idx)
                    break

        # 2. Mouse Hover & Click Detection
        try:
            mx, my = self.pc.get_mouse_position()
            vx, vy = self.pc.get_viewport_size()
        except Exception:
            mx, my, vx, vy = -1.0, -1.0, 1280, 720

        if self.pc.was_input_key_just_pressed(_ue_key("Tab")) and not self.tutorial.is_active and self.phase in {"PLAYER_TURN", "ENEMY_TURN"}:
            self.map_preview_open = not self.map_preview_open
            if self.map_preview_open:
                self.bag_view_open = False
                self.pile_view_mode = None
            self._play_sfx("SFX_CardHover", pitch=1.05, vol=0.8)
        if self.pc.was_input_key_just_pressed(_ue_key("I")) and not self.tutorial.is_active and self.phase in {"PLAYER_TURN", "ENEMY_TURN"}:
            self.bag_view_open = not self.bag_view_open
            if self.bag_view_open:
                self.map_preview_open = False
                self.pile_view_mode = None
            self._play_sfx("SFX_CardHover", pitch=1.08, vol=0.8)
        if self.pc.was_input_key_just_pressed(_ue_key("Escape")):
            self.map_preview_open = False
            self.bag_view_open = False
            self.pile_view_mode = None
            self.fusion_mode = False
            self.fusion_first_idx = None
            self.fusion_preview_pair = None

        # Clickable Dynamic HUD Action Buttons (strictly matches currently unlocked & rendered buttons!)
        def _hit_btn(btn_key: str) -> bool:
            rect = self.hud_btn_rects.get(btn_key)
            if not rect:
                return False
            rx, ry, rw, rh = rect
            return (rx <= mx <= rx + rw) and (ry <= my <= ry + rh)

        self.hovered_hud_btn = None
        for bkey, (rx, ry, rw, rh) in self.hud_btn_rects.items():
            if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                self.hovered_hud_btn = bkey
                break
        self.hovered_relic_tip = None
        for (rx, ry, rw, rh), r_title, r_desc in getattr(self, "relic_badge_tips", []):
            if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                self.hovered_relic_tip = ((rx, ry, rw, rh), r_title, r_desc)
                break
        self.hovered_sword_slot = None
        for sk_sl, (rx, ry, rw, rh) in getattr(self, "sword_slot_rects", {}).items():
            if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                self.hovered_sword_slot = sk_sl
                break

        hud_end_btn = _hit_btn("end")
        hud_forge_btn = _hit_btn("aigc_forge")
        hud_fuse_btn = _hit_btn("fusion")
        hud_upg_btn = _hit_btn("forge")
        hud_trib_btn = _hit_btn("tribulation")
        hud_ult_btn = _hit_btn("ultimate")
        hud_agent_btn = _hit_btn("agent")
        hud_skin_btn = _hit_btn("skin")
        hud_mull_btn = _hit_btn("mulligan")
        hud_bgm_btn = _hit_btn("bgm")
        hud_d2_skip = _hit_btn("d2_skip")
        hud_unlock_btn = _hit_btn("unlock_all")
        hud_audit_btn = _hit_btn("audit_500")
        hud_shift_btn = _hit_btn("shift_elem")
        hud_draw_pile_btn = _hit_btn("pile_draw")
        hud_disc_pile_btn = _hit_btn("pile_discard")
        hud_skip_rew_btn = _hit_btn("skip_reward")
        hud_skip_tut_btn = _hit_btn("skip_tutorial")
        hud_replay_tut_btn = _hit_btn("replay_tutorial")
        hud_map_view_btn = _hit_btn("map_view")
        hud_bag_view_btn = _hit_btn("bag_view")

        prev_h_card = self.hovered_card_idx
        prev_h_rew = self.hovered_reward_idx
        self.hovered_card_idx = None
        self.hovered_reward_idx = None
        self.hovered_enemy_slot = None
        self.hovered_map_idx = None
        self.hovered_hex_idx = None
        self.hovered_event_idx = None
        self.hovered_class_idx = None
        self.hovered_act_node_id = None
        self.hovered_map_inspect_id = None

        if self.map_preview_open:
            for nid, (rx, ry, rw, rh) in self.map_node_rects.items():
                if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                    self.hovered_map_inspect_id = nid
                    break
        elif self.phase == "CLASS_SELECT":
            for i, (rx, ry, rw, rh) in enumerate(self.class_choice_rects):
                if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                    self.hovered_class_idx = i
                    break
        elif self.phase == "ACT_MAP":
            reach = self.get_reachable_node_ids()
            for nid, (rx, ry, rw, rh) in self.map_node_rects.items():
                if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                    self.hovered_map_inspect_id = nid
                    if nid in reach:
                        self.hovered_act_node_id = nid
                    break
        elif self.phase == "HEX_CHOICE":
            for i, (rx, ry, rw, rh) in enumerate(self.hex_choice_rects):
                if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                    self.hovered_hex_idx = i
                    break
        elif self.phase == "EVENT_CHOICE":
            for i, (rx, ry, rw, rh) in enumerate(self.event_option_rects):
                if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                    self.hovered_event_idx = i
                    break
        elif self.phase == "MAP_CHOICE":
            for i, (rx, ry, rw, rh) in enumerate(self.map_choice_rects):
                if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                    self.hovered_map_idx = i
                    break
        elif self.phase == "REWARD":
            for i, (rx, ry, rw, rh) in enumerate(self.reward_rects):
                if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                    self.hovered_reward_idx = i
                    break
        elif self.phase == "PLAYER_TURN" and self.pile_view_mode is None and (not self.map_preview_open) and (not self.bag_view_open):
            for i in range(len(self.hand_rects) - 1, -1, -1):
                cx, cy, cw, ch = self.hand_rects[i]
                if cx <= mx <= cx + cw and cy <= my <= cy + ch:
                    self.hovered_card_idx = i
                    break
            if self.hovered_card_idx is None or self.dragging_card_idx is not None:
                for enm in self._living_enemies():
                    sc = self.pc.project_world_location_to_screen(
                        unreal.Vector(enm["base_pos"].x, enm["base_pos"].y, 100.0), False
                    )
                    if sc and abs(mx - sc.x) < 120.0 and abs(my - sc.y) < 140.0:
                        self.hovered_enemy_slot = enm["slot"]
                        break

        # Track smooth Mouse Drag-and-Drop while LeftMouseButton is held on a hand card!
        if self.dragging_card_idx is not None:
            if self.pc.is_input_key_down(_ue_key("LeftMouseButton")):
                dx = mx - self.drag_start_pos[0]
                dy = my - self.drag_start_pos[1]
                if math.hypot(dx, dy) > 16.0:
                    self.drag_moved = True
            else:
                d_idx = self.dragging_card_idx
                moved = self.drag_moved
                self.dragging_card_idx = None
                self.drag_moved = False
                if moved and self.phase == "PLAYER_TURN" and d_idx < len(self.hand) and my < vy - 210.0:
                    tgt_e = None
                    if self.hovered_enemy_slot is not None:
                        tgt_e = next((e for e in self.enemies if e["slot"] == self.hovered_enemy_slot and e["hp"] > 0), None)
                    self._play_card(d_idx, tgt_e)

        if (self.hovered_card_idx is not None and self.hovered_card_idx != prev_h_card) or (
            self.hovered_reward_idx is not None and self.hovered_reward_idx != prev_h_rew
        ):
            self._play_sfx("SFX_CardHover", pitch=random.uniform(0.96, 1.12), vol=0.7)

        if self.pc.was_input_key_just_pressed(_ue_key("LeftMouseButton")):
            if hud_skip_tut_btn and self.tutorial.is_active:
                self.skip_tutorial_to_full_mode()
            elif hud_replay_tut_btn and self.phase == "CLASS_SELECT":
                self.start_tutorial(restart_from_t0=True)
            elif self.fusion_preview_pair is not None:
                if _hit_btn("fusion_confirm"):
                    ia, ib = self.fusion_preview_pair
                    self.fuse_two_hand_cards(ia, ib)
                elif _hit_btn("fusion_cancel"):
                    self.fusion_preview_pair = None
                    self.fusion_first_idx = None
                    self.fusion_mode = False
            elif self.bag_view_open:
                used = False
                for bi, (rx, ry, rw, rh) in enumerate(self.bag_item_rects):
                    if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                        used = self.use_bag_item(bi)
                        break
                if not used:
                    self.bag_view_open = False
            elif self.map_preview_open:
                self.map_preview_open = False
            elif self.pile_view_mode is not None:
                self.pile_view_mode = None
            elif hud_map_view_btn and not self.tutorial.is_active:
                self.map_preview_open = True
                self.bag_view_open = False
                self._play_sfx("SFX_CardHover", pitch=1.05, vol=0.8)
            elif hud_bag_view_btn and not self.tutorial.is_active:
                self.bag_view_open = True
                self.map_preview_open = False
                self._play_sfx("SFX_CardHover", pitch=1.08, vol=0.8)
            elif self.phase == "CLASS_SELECT":
                picked_cal = False
                for ci, (rx, ry, rw, rh) in enumerate(self.calamity_btn_rects):
                    if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                        self.calamity_tier = ci
                        self._play_sfx("SFX_CardHover", pitch=1.05, vol=0.8)
                        picked_cal = True
                        break
                if not picked_cal and self.hovered_class_idx is not None:
                    self.select_archetype(self.hovered_class_idx)
            elif self.phase == "ACT_MAP":
                if self.hovered_act_node_id is not None:
                    self.enter_act_node(self.hovered_act_node_id)
            elif self.phase == "SHOP":
                for skey, (rx, ry, rw, rh) in self.shop_item_rects.items():
                    if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                        self.handle_shop_action(skey)
                        break
            elif self.phase == "REST":
                for ri, (rx, ry, rw, rh) in enumerate(self.rest_choice_rects):
                    if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                        self.handle_rest_choice(ri)
                        break
            elif self.phase == "DECK_PICK":
                if _hit_btn("deck_cancel"):
                    self.deck_pick_mode = None
                    self.phase = self.deck_pick_return_phase
                else:
                    for di, (rx, ry, rw, rh) in enumerate(self.deck_pick_rects):
                        if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                            self.handle_deck_pick(di)
                            break
            elif self.phase == "HEX_CHOICE" and self.hovered_hex_idx is not None:
                self._pick_hex_augment(self.hovered_hex_idx)
            elif self.phase == "EVENT_CHOICE" and self.hovered_event_idx is not None:
                self._pick_event_option(self.hovered_event_idx)
            elif hud_skip_rew_btn and self.phase == "REWARD":
                self._pick_reward(-1)
            elif hud_draw_pile_btn:
                self.pile_view_mode = "DRAW"
            elif hud_disc_pile_btn:
                self.pile_view_mode = "DISCARD"
            elif hud_shift_btn:
                self.shift_card_element()
            elif hud_audit_btn:
                self.run_live_500_balance_audit()
            elif _hit_btn("sword_ult"):
                self.trigger_sword_ultimate()
            elif self.hovered_sword_slot is not None and self.phase == "PLAYER_TURN":
                sf_c = getattr(self, "sword_forge", None)
                if sf_c is not None and sf_c.rotate_slots_clockwise():
                    self._play_sfx("SFX_AnvilForge", pitch=1.12, vol=0.85)
                    self._add_float_text(self.hero_base_loc, "调换剑槽 · 同魄异位生效!", (1.0, 0.88, 0.42, 1.0), 2.7)
            elif hud_end_btn:
                self.end_player_turn()
            elif hud_forge_btn:
                self.trigger_live_aigc_card_forge()
            elif hud_upg_btn:
                self.upgrade_hero_weapon()
            elif hud_trib_btn:
                self.tribulation_forge_weapon()
            elif hud_skin_btn:
                self.unleash_stolen_skin()
            elif hud_mull_btn:
                self.bagua_mulligan_hand()
            elif hud_d2_skip and getattr(self, "d2_guide_step", 3) < 3:
                self._d2_finish_guide()
            elif hud_bgm_btn:
                self.toggle_bgm()
            elif hud_unlock_btn:
                self.unlock_all_mode = not self.unlock_all_mode
                self.tutorial_step = 3
                self._add_float_text(
                    self.hero_base_loc,
                    "已解锁全部系统按钮!" if self.unlock_all_mode else "已切换渐进式引导",
                    (1.0, 0.88, 0.36, 1.0),
                    2.6,
                )
            elif hud_fuse_btn and self.phase == "PLAYER_TURN" and len(self.hand) >= 2:
                self.fusion_mode = not self.fusion_mode
                self.fusion_first_idx = None
                self.selected_hand_idx = None
                self._play_sfx("SFX_CardHover", pitch=1.10, vol=0.8)
            elif hud_ult_btn and self.forge_charge >= 3:
                self.unleash_forge_ultimate()
            elif hud_agent_btn:
                self.show_agent_hud = not self.show_agent_hud
            elif self.phase == "MAP_CHOICE" and self.hovered_map_idx is not None:
                self._pick_map_route(self.hovered_map_idx)
            elif self.phase == "REWARD" and self.hovered_reward_idx is not None:
                self._pick_reward(self.hovered_reward_idx)
            elif self.phase == "PLAYER_TURN":
                if self.hovered_card_idx is not None:
                    idx = self.hovered_card_idx
                    if self.fusion_mode:
                        if self.fusion_first_idx is None:
                            self.fusion_first_idx = idx
                            self._play_sfx("SFX_CardHover", pitch=1.12, vol=0.9)
                        elif self.fusion_first_idx == idx:
                            self.fusion_first_idx = None
                        else:
                            ok_p, reason_p, _ = self.preview_dual_card_fusion(self.fusion_first_idx, idx)
                            if ok_p:
                                self.fusion_preview_pair = (self.fusion_first_idx, idx)
                                self._play_sfx("SFX_CardHover", pitch=1.16, vol=0.9)
                            else:
                                self._add_float_text(self.hero_base_loc, reason_p, (1.0, 0.55, 0.35, 1.0), 2.5)
                                self.fusion_first_idx = None
                    else:
                        # Begin drag-to-play OR click-to-select/cast seamlessly!
                        self.dragging_card_idx = idx
                        self.drag_start_pos = (mx, my)
                        self.drag_moved = False
                        card = self.catalog[self.hand[idx]]
                        if card["target"] != "SINGLE_ENEMY" or self.selected_hand_idx == idx:
                            self.dragging_card_idx = None
                            self._play_card(idx, None)
                        else:
                            self.selected_hand_idx = idx
                            self._play_sfx("SFX_CardHover", pitch=1.08, vol=0.8)
                elif self.selected_hand_idx is not None:
                    if self.hovered_enemy_slot is not None:
                        enm = next((e for e in self.enemies if e["slot"] == self.hovered_enemy_slot and e["hp"] > 0), None)
                    else:
                        enm = self._living_enemies()[0] if (mx > vx * 0.42 and self._living_enemies()) else None
                    if enm:
                        self._play_card(self.selected_hand_idx, enm)
                else:
                    for i_lbl, i_act in (
                        ("ACT_EndTurnBell", self.bell_actor),
                        ("ACT_ForgeAnvil", self.anvil_actor),
                        ("PROP_DeckStack", self.deck_stack_actor),
                    ):
                        if i_act is not None:
                            sc_i = self.pc.project_world_location_to_screen(i_act.get_actor_location(), False)
                            if sc_i and abs(mx - sc_i.x) < 74.0 and abs(my - sc_i.y) < 74.0:
                                if self.trigger_scene_interaction(i_lbl):
                                    break
            elif self.phase in {"REWARD", "ACT_MAP", "VICTORY", "DEFEAT"}:
                for i_lbl, i_act in (
                    ("ACT_RewardAltar", self.reward_altar_actor),
                    ("ACT_ExitGate", self.exit_gate_actor),
                    ("ACT_EndTurnBell", self.bell_actor),
                ):
                    if i_act is not None:
                        sc_i = self.pc.project_world_location_to_screen(i_act.get_actor_location(), False)
                        if sc_i and abs(mx - sc_i.x) < 78.0 and abs(my - sc_i.y) < 78.0:
                            if self.trigger_scene_interaction(i_lbl):
                                break

        # 3. Step Staged Action Queue, Enemy Turn & Bagua Auto-Barrage!
        if self.bagua_barrage_queue:
            self._step_bagua_barrage(dt)
        if self.phase == "END_RESOLVE":
            self._step_action_queue(dt)
        if self.phase == "ENEMY_TURN":
            self._step_enemy_turn(dt)

        # 4. Animate 3D Glowing Spell Orb -> Impact!
        if self.flying_card is not None:
            fc = self.flying_card
            fc["t"] += dt
            p = min(1.0, fc["t"] / fc["duration"])
            pos = _vlerp(fc["start"], fc["end"], p)
            pos.z += math.sin(p * math.pi) * 155.0
            if self.projectile_orb:
                self.projectile_orb.set_actor_location(pos, False, False)
            if p >= 1.0:
                if self.projectile_orb:
                    self.projectile_orb.set_actor_location(unreal.Vector(0, 0, -500), False, False)
                card_data, target_enm = fc["card"], fc["target"]
                self.flying_card = None
                self._resolve_card_impact(card_data, target_enm)

        # 5. Animate Expanding 3D Shockwave Ring!
        if self.shockwave_ring and self.shockwave_timer > 0.0:
            self.shockwave_timer = max(0.0, self.shockwave_timer - dt)
            prog = 1.0 - (self.shockwave_timer / 0.32)
            sc = 0.6 + prog * 6.2
            self.shockwave_ring.set_actor_scale3d(unreal.Vector(sc, sc, max(0.08, 0.8 * (1.0 - prog))))
            if self.shockwave_timer <= 0.0:
                self.shockwave_ring.set_actor_location(unreal.Vector(0, 0, -500), False, False)

        # 6. Smooth Delayed HP Drain + Card Hover Spring Lerp + Cubic Anticipation/Lunge Combat Juice!
        self.combo_flash = max(0.0, self.combo_flash - dt * 1.8)
        for rel in self.relics:
            rel["flash"] = max(0.0, rel["flash"] - dt)

        # Smooth Hero delayed gold damage trail
        if self.hero_display_hp > float(self.hero_hp):
            self.hero_display_hp = max(float(self.hero_hp), self.hero_display_hp - max(22.0, (self.hero_display_hp - self.hero_hp) * 4.8) * dt)
        else:
            self.hero_display_hp = float(self.hero_hp)

        # Silky spring-lerp for hand card hover, draw slide-in, cast card ghost & Ultimate Cut-In!
        while len(self.card_hover_lerp) < max(7, len(self.hand)):
            self.card_hover_lerp.append(0.0)
        while len(self.card_draw_anim) < max(7, len(self.hand)):
            self.card_draw_anim.append(1.0)
        for hi in range(len(self.card_hover_lerp)):
            tgt = 1.0 if (hi == self.hovered_card_idx or hi == self.selected_hand_idx) else 0.0
            self.card_hover_lerp[hi] += (tgt - self.card_hover_lerp[hi]) * min(1.0, dt * 14.0)
        for di in range(len(self.card_draw_anim)):
            if self.card_draw_anim[di] < 1.0:
                self.card_draw_anim[di] = min(1.0, self.card_draw_anim[di] + dt * 4.2)
        if self.cast_card_anim is not None:
            self.cast_card_anim["t"] += dt
            if self.cast_card_anim["t"] >= self.cast_card_anim["duration"]:
                self.cast_card_anim = None
        if self.cutin_anim is not None:
            self.cutin_anim["t"] += dt
            if self.cutin_anim["t"] >= self.cutin_anim["duration"]:
                self.cutin_anim = None

        for enm in self.enemies:
            # Smooth enemy delayed gold HP drain trail
            dhp = float(enm.get("display_hp", enm["hp"]))
            if dhp > float(enm["hp"]):
                enm["display_hp"] = max(float(enm["hp"]), dhp - max(24.0, (dhp - enm["hp"]) * 4.8) * dt)
            else:
                enm["display_hp"] = float(enm["hp"])

            e_act = self.enemy_actors.get(enm["slot"])
            if not e_act:
                continue
            enm["recoil"] = max(0.0, enm["recoil"] - dt * 3.8)
            enm["lunge"] = max(0.0, enm["lunge"] - dt * 2.4)
            if enm["hp"] <= 0:
                if enm["death_timer"] > 0.0:
                    enm["death_timer"] = max(0.0, enm["death_timer"] - dt)
                    if enm.get("is_hd25d"):
                        fade_k = max(0.05, enm["death_timer"] / 1.35)
                        bs = float(enm.get("base_scale", 3.3))
                        e_act.set_actor_scale3d(unreal.Vector(bs * fade_k, bs * fade_k, 1.0))
                else:
                    e_act.set_actor_location(_vlerp(e_act.get_actor_location(), unreal.Vector(enm["base_pos"].x, enm["base_pos"].y, -500.0), dt * 4.5), False, False)
                    ped = self.enemy_pedestals.get(enm["slot"])
                    if ped:
                        ped.set_actor_location(unreal.Vector(enm["base_pos"].x, enm["base_pos"].y, -520.0), False, False)
            else:
                if enm["anim_timer"] > 0.0:
                    enm["anim_timer"] -= dt
                    if enm["anim_timer"] <= 0.0:
                        self._play_char_anim(e_act, self.anim_idle, True)
                # Anticipation pull-back (lunge 1.0->0.72) -> explosive cubic strike (0.72->0.34) -> smooth recovery (0.34->0.0)!
                lg = enm["lunge"]
                if lg > 0.72:
                    lp = (1.0 - lg) / 0.28
                    lunge_x = math.sin(lp * math.pi * 0.5) * 62.0  # Wind-up step back!
                    lunge_z = lp * 14.0
                    lunge_scale_mul = 1.0 + lp * 0.08
                elif lg > 0.34:
                    lp = (0.72 - lg) / 0.38
                    ease = 1.0 - (1.0 - lp) ** 3
                    lunge_x = 62.0 - ease * 310.0  # Lightning strike forward!
                    lunge_z = math.sin(lp * math.pi) * 46.0
                    lunge_scale_mul = 1.08 - lp * 0.04
                elif lg > 0.0:
                    lp = lg / 0.34
                    ease = lp * lp * (3.0 - 2.0 * lp)
                    lunge_x = -248.0 * ease
                    lunge_z = 0.0
                    lunge_scale_mul = 1.0
                else:
                    lunge_x, lunge_z, lunge_scale_mul = 0.0, 0.0, 1.0

                recoil_ease = enm["recoil"] * enm["recoil"]
                off_x = recoil_ease * 92.0 + lunge_x
                off_z = lunge_z + math.sin(min(1.0, enm["recoil"]) * math.pi) * 20.0
                e_act.set_actor_location(unreal.Vector(enm["base_pos"].x + off_x, enm["base_pos"].y, enm["base_pos"].z + off_z), False, False)
                if enm.get("is_hd25d"):
                    bs = float(enm.get("base_scale", 3.3)) * lunge_scale_mul
                    breath = 1.0 + math.sin(self.elapsed_time * 3.1 + enm["slot"] * 1.9) * 0.032
                    sq_x = bs * (1.0 + recoil_ease * 0.16)
                    sq_y = bs * breath * (1.0 - recoil_ease * 0.12)
                    e_act.set_actor_scale3d(unreal.Vector(sq_x, sq_y, 1.0))
                    e_act.set_actor_rotation(unreal.Rotator(roll=76.0, pitch=recoil_ease * 14.0 - (6.0 if lg > 0.72 else 0.0), yaw=0.0), False)
                else:
                    yaw_face = 90.0 if hasattr(e_act, "skeletal_mesh_component") else 0.0
                    e_act.set_actor_rotation(unreal.Rotator(roll=enm["recoil"] * 18.0, pitch=0.0, yaw=yaw_face), False)

        self._update_phase11_3d_char_animations()

        if self.hero_actor:
            if self.hero_anim_timer > 0.0:
                self.hero_anim_timer -= dt
                if self.hero_anim_timer <= 0.0:
                    self._play_char_anim(self.hero_actor, self.anim_idle, True)
            self.hero_recoil = max(0.0, self.hero_recoil - dt * 4.2)
            dash_squash = 0.0
            if self.hero_dash is not None:
                hd = self.hero_dash
                hd["t"] += dt
                p = min(1.0, hd["t"] / max(0.01, hd["duration"] + 0.08))
                if getattr(self, "d2_balance", False):
                    from aegis_tools.rift_game.presentation import attack_pose
                    phase, progress, forward = attack_pose(hd["t"])
                    pos = _vlerp(self.hero_base_loc, unreal.Vector(hd["target_pos"].x, hd["target_pos"].y, self.hero_base_loc.z), forward)
                    dash_squash = -.08*progress if phase == "anticipation" else .08 if phase == "impact" else 0.0
                    self.hero_actor.set_actor_location(pos, False, False)
                    if hd["t"] >= .47:
                        self.hero_dash = None
                else:
                    # Cubic Anticipation step-back (0..0.18) -> Explosive Slash Lunge (0.18..0.46) -> Smooth Spring Return (0.46..1.0)!
                    t_pos = unreal.Vector(hd["target_pos"].x, hd["target_pos"].y, self.hero_base_loc.z)
                    if p < 0.18:
                        ap = p / 0.18
                        pos = unreal.Vector(self.hero_base_loc.x - math.sin(ap * math.pi * 0.5) * 46.0, self.hero_base_loc.y, self.hero_base_loc.z - ap * 12.0)
                        dash_squash = -0.10 * ap
                    elif p < 0.46:
                        lp = (p - 0.18) / 0.28
                        ease = 1.0 - (1.0 - lp) ** 3
                        pos = _vlerp(unreal.Vector(self.hero_base_loc.x - 46.0, self.hero_base_loc.y, self.hero_base_loc.z), t_pos, ease)
                        pos.z += math.sin(lp * math.pi) * 52.0
                        dash_squash = 0.14 * (1.0 - lp)
                    else:
                        rp = (p - 0.46) / 0.54
                        ease = 1.0 - (rp * rp * (3.0 - 2.0 * rp))
                        pos = _vlerp(self.hero_base_loc, t_pos, ease)
                        pos.z += math.sin(rp * math.pi) * 28.0
                    self.hero_actor.set_actor_location(pos, False, False)
                    if p >= 1.0:
                        self.hero_dash = None
            else:
                r_ease = self.hero_recoil * self.hero_recoil
                self.hero_actor.set_actor_location(
                    unreal.Vector(self.hero_base_loc.x - r_ease * 54.0, self.hero_base_loc.y, self.hero_base_loc.z),
                    False, False,
                )
            if self.hero_is_hd25d:
                h_breath = 1.0 + math.sin(self.elapsed_time * 2.8) * 0.028
                hx, hy = self.hero_base_scale
                self.hero_actor.set_actor_scale3d(unreal.Vector(hx * (1.0 + self.hero_recoil * 0.10 + dash_squash), hy * h_breath * (1.0 - dash_squash * 0.6), 1.0))
                self.hero_actor.set_actor_rotation(unreal.Rotator(roll=76.0, pitch=-self.hero_recoil * 10.0 + dash_squash * 38.0, yaw=0.0), False)
                # Hover or launch Hero's Spirit Longquan Sword (飞剑出鞘斩妖 when weapon_level >= 2!)
                if self.hero_sword_actor:
                    if self.sword_flight is not None:
                        sf = self.sword_flight
                        sf["t"] += dt
                        sp = min(1.0, sf["t"] / sf["duration"])
                        # Rocket straight through enemy (0..0.46), then arc back to Hero shoulder (0.46..1.0)!
                        k = (sp / 0.46) if sp < 0.46 else max(0.0, 1.0 - (sp - 0.46) / 0.54)
                        spos = _vlerp(sf["start"], sf["target"], k)
                        spos.z += math.sin(sp * math.pi) * 65.0
                        self.hero_sword_actor.set_actor_location(spos, False, False)
                        self.hero_sword_actor.set_actor_rotation(unreal.Rotator(pitch=82.0, yaw=sp * 720.0, roll=0.0), False)
                        if sp >= 1.0:
                            self.sword_flight = None
                    else:
                        hloc = self.hero_actor.get_actor_location()
                        bob = math.sin(self.elapsed_time * 3.8) * 14.0
                        self.hero_sword_actor.set_actor_location(unreal.Vector(hloc.x + 115.0, hloc.y - 45.0, 195.0 + bob), False, False)
                        self.hero_sword_actor.set_actor_rotation(unreal.Rotator(pitch=16.0, yaw=self.elapsed_time * 28.0, roll=-20.0), False)

        if self.bell_actor:
            self.bell_wobble = max(0.0, self.bell_wobble - dt * 3.5)
            self.bell_actor.set_actor_rotation(unreal.Rotator(roll=math.sin(self.bell_wobble * 24.0) * self.bell_wobble * 24.0, pitch=0.0, yaw=0.0), False)

        # 7. Keep legacy blinding 3D shield plane & cylinder ring offstage & tick Phase 13 Traditional 2.5D Stage!
        if self.shield_dome:
            self.shield_dome.set_actor_location(unreal.Vector(0.0, 0.0, -1100.0), False, False)
        if self.shockwave_ring:
            self.shockwave_ring.set_actor_location(unreal.Vector(0.0, 0.0, -1100.0), False, False)
        if getattr(self, "p13_stage", None) is not None:
            self.p13_stage.tick(dt)

        if self.vfx_burst_plane:
            self.vfx_burst_timer = 0.0
            self.vfx_burst_plane.set_actor_location(unreal.Vector(0.0, 0.0, -900.0), False, False)

        if self.cam_actor:
            self.cam_zoom_timer = max(0.0, self.cam_zoom_timer - dt)
            zoom_k = math.sin(min(1.0, self.cam_zoom_timer / 0.42) * math.pi) if self.cam_zoom_timer > 0.0 else 0.0
            zoom_target = unreal.Vector(
                self.cam_base_loc.x,
                self.cam_base_loc.y - zoom_k * 125.0,
                self.cam_base_loc.z - zoom_k * 90.0,
            )
            if self.shake_timer > 0.0:
                self.shake_timer = max(0.0, self.shake_timer - dt)
                s = self.shake_strength * (self.shake_timer / 0.22)
                self.cam_actor.set_actor_location(
                    unreal.Vector(
                        zoom_target.x + random.uniform(-s, s),
                        zoom_target.y + random.uniform(-s, s),
                        zoom_target.z + random.uniform(-s * 0.5, s * 0.5),
                    ), False, False,
                )
            else:
                self.cam_actor.set_actor_location(zoom_target, False, False)

        if self.impact_light and self.flash_timer > 0.0:
            self.flash_timer = max(0.0, self.flash_timer - dt)
            self.impact_light.point_light_component.set_intensity(64.0 * (self.flash_timer / 0.30))

        self.screen_flash_timer = max(0.0, self.screen_flash_timer - dt)
        self.wave_quote_timer = max(0.0, self.wave_quote_timer - dt)
        self.wave_unlock_timer = max(0.0, self.wave_unlock_timer - dt)
        self.demon_taunt_timer = max(0.0, self.demon_taunt_timer - dt)
        self.lightning_bolts = [b for b in self.lightning_bolts if (b.__setitem__("life", b["life"] - dt) or b["life"] > 0.0)]
        self.slash_vfx = [sv for sv in self.slash_vfx if (sv.__setitem__("life", sv["life"] - dt) or sv["life"] > 0.0)]
        self.vfx_rings = [r for r in self.vfx_rings if (r.__setitem__("life", r["life"] - dt) or r["life"] > 0.0)]
        alive_sparks = []
        for sp in self.vfx_sparks:
            sp["life"] -= dt
            sp["ox"] += sp["vx"] * dt
            sp["oy"] += sp["vy"] * dt
            sp["vy"] += 380.0 * dt
            if sp["life"] > 0.0:
                alive_sparks.append(sp)
        self.vfx_sparks = alive_sparks

        if self.banner_timer > 0.0 and self.banner_timer < 500.0:
            self.banner_timer -= dt
            if self.banner_timer <= 0.0:
                self.banner_active = None

        alive_ft = []
        for ft in self.floating_texts:
            ft["life"] -= dt
            ft["vz"] = float(ft.get("vz", 140.0)) - 310.0 * dt
            ft["loc"].x += float(ft.get("vx", 0.0)) * dt
            ft["loc"].z += ft["vz"] * dt
            if ft["life"] > 0.0:
                alive_ft.append(ft)
        self.floating_texts = alive_ft

    def _apply_phase12_stage_atmosphere(self, boss_phase2: bool = False) -> None:
        """Phase 12: Dynamically drive UE 5.9 3D DirectionalLight, PointLights & ExponentialHeightFog per chapter/Boss phase."""
        is_nether = (self.wave_idx >= 3) and (not self.tutorial.is_active)
        is_mist = (self.wave_idx == 2) and (not self.tutorial.is_active)
        if boss_phase2 or self.boss_blood_moon_active:
            key_col = unreal.LinearColor(1.0, 0.22, 0.16, 1.0)
            lantern_col = unreal.LinearColor(1.0, 0.18, 0.12, 1.0)
            fog_col = unreal.LinearColor(0.28, 0.04, 0.05, 1.0)
            fog_dens = 0.032
        elif is_mist:
            key_col = unreal.LinearColor(0.72, 0.94, 0.88, 1.0)
            lantern_col = unreal.LinearColor(1.0, 0.74, 0.34, 1.0)
            fog_col = unreal.LinearColor(0.08, 0.22, 0.20, 1.0)
            fog_dens = 0.026
        elif is_nether:
            key_col = unreal.LinearColor(0.68, 0.72, 0.96, 1.0)
            lantern_col = unreal.LinearColor(0.95, 0.34, 0.22, 1.0)
            fog_col = unreal.LinearColor(0.10, 0.08, 0.16, 1.0)
            fog_dens = 0.022
        else:
            key_col = unreal.LinearColor(0.92, 0.90, 0.84, 1.0)
            lantern_col = unreal.LinearColor(1.0, 0.78, 0.42, 1.0)
            fog_col = unreal.LinearColor(0.12, 0.14, 0.16, 1.0)
            fog_dens = 0.014
        try:
            if self.world is not None:
                for dl in unreal.GameplayStatics.get_all_actors_of_class(self.world, unreal.DirectionalLight):
                    lc = dl.get_editor_property("light_component")
                    if lc is not None:
                        lc.set_light_color(key_col)
                for fg in unreal.GameplayStatics.get_all_actors_of_class(self.world, unreal.ExponentialHeightFog):
                    fc = fg.get_editor_property("component")
                    if fc is not None:
                        fc.set_fog_inscattering_color(fog_col)
                        fc.set_fog_density(fog_dens)
        except Exception:
            pass
        for cl in getattr(self, "candle_lights", []):
            if cl is not None:
                try:
                    cl.point_light_component.set_light_color(lantern_col)
                except Exception:
                    pass

    def _bind_or_set_anim_frame(
        self,
        actor: Any,
        mi_path: str,
        frame_idx: int,
        role_key: str,
        hit_flash: float = 0.0,
        aura_intensity: float = 0.0,
        aura_tint: tuple[float, float, float, float] | None = None,
        alpha_scale: float = 1.0,
    ) -> int:
        """Phase 12: Drive real UE 5.9 M_HD25D_SpriteSheet GPU Shader (FrameIndex, HitFlash, AuraTint/Intensity, AlphaScale)."""
        if hasattr(self, "anim_state_telemetry"):
            hist = self.anim_state_telemetry.setdefault(role_key, [])
            if not hist or hist[-1] != frame_idx:
                hist.append(frame_idx)
        if actor is None:
            return frame_idx
        try:
            aid = id(actor)
            mid = self.anim_mid_cache.get(aid)
            if mid is None:
                mc = self._mesh_comp(actor)
                base_mi = self._get_mat(mi_path)
                if mc is not None and base_mi is not None and hasattr(mc, "create_dynamic_material_instance"):
                    mid = mc.create_dynamic_material_instance(0, base_mi)
                    if mid is not None:
                        self.anim_mid_cache[aid] = mid
            if mid is not None and hasattr(mid, "set_scalar_parameter_value"):
                mid.set_scalar_parameter_value("FrameIndex", float(frame_idx))
                mid.set_scalar_parameter_value("NumFrames", 4.0)
                mid.set_scalar_parameter_value("HitFlash", float(max(0.0, min(0.38, hit_flash))))
                mid.set_scalar_parameter_value("AuraIntensity", float(max(0.0, aura_intensity)))
                mid.set_scalar_parameter_value("AlphaScale", float(max(0.0, min(1.0, alpha_scale))))
                if aura_tint is not None and hasattr(mid, "set_vector_parameter_value"):
                    mid.set_vector_parameter_value("AuraTint", unreal.LinearColor(*aura_tint))
        except Exception:
            pass
        return frame_idx

    def _update_phase11_3d_char_animations(self) -> None:
        """Phase 12: Drive 4-frame HD-2.5D GPU character rig shaders (Pose + HitFlash + Elemental/Boss Aura + Dissolve)."""
        t_pulse = 0.5 + 0.5 * math.sin(float(getattr(self, "elapsed_time", 0.0)) * 5.2)
        # 1. Hero 4-frame animation state machine (Idle=0, Slash=1, ShieldGuard=2, HitRecoil=3)
        h_recoil = float(getattr(self, "hero_recoil", 0.0))
        h_frame = (
            3 if h_recoil > 0.15
            else (1 if (self.hero_dash is not None or self.hero_anim_timer > 0.0)
                  else (2 if self.hero_shield > 0 else 0))
        )
        h_aura_i = 0.24 + 0.14 * t_pulse if h_frame == 1 else (0.18 + 0.10 * t_pulse if h_frame == 2 else 0.0)
        h_aura_c = (1.0, 0.86, 0.42, 1.0) if h_frame == 1 else (0.36, 0.84, 0.96, 1.0)
        self._bind_or_set_anim_frame(
            self.hero_actor, f"{MAT_PKG}/MI_CHAR_Hero_Anim", h_frame, "hero",
            hit_flash=min(1.0, h_recoil * 1.4), aura_intensity=h_aura_i, aura_tint=h_aura_c, alpha_scale=1.0,
        )

        # 2. TreeDemon & BlackMountain Boss 4-frame animation + GPU Shader Aura / Dissolve
        for enm in self.enemies:
            e_act = enm.get("actor")
            nm = str(enm.get("name", ""))
            e_recoil = float(enm.get("recoil", 0.0))
            e_dead = enm.get("hp", 1) <= 0
            if "BOSS" in nm or "黑山" in nm:
                b_frame = (
                    3 if e_recoil > 0.15
                    else (1 if enm.get("lunge", 0.0) > 0.2
                          else (2 if self.boss_enraged else 0))
                )
                b_aura_i = (0.48 + 0.32 * t_pulse) if self.boss_enraged else 0.06
                b_aura_c = (1.0, 0.16, 0.10, 1.0) if self.boss_enraged else (0.28, 0.72, 0.78, 1.0)
                self._bind_or_set_anim_frame(
                    e_act, f"{MAT_PKG}/MI_CHAR_BlackMountain_Anim", b_frame, "boss",
                    hit_flash=min(1.0, e_recoil * 1.5), aura_intensity=b_aura_i, aura_tint=b_aura_c,
                    alpha_scale=0.15 if e_dead else 1.0,
                )
            elif "树妖" in nm:
                t_frame = (
                    3 if e_dead
                    else (2 if e_recoil > 0.15
                          else (1 if enm.get("lunge", 0.0) > 0.2 else 0))
                )
                t_aura_i = (0.30 + 0.18 * t_pulse) if t_frame == 1 else 0.08
                self._bind_or_set_anim_frame(
                    e_act, f"{MAT_PKG}/MI_CHAR_TreeDemon_Anim", t_frame, "treedemon",
                    hit_flash=min(1.0, e_recoil * 1.5), aura_intensity=t_aura_i, aura_tint=(0.24, 0.92, 0.56, 1.0),
                    alpha_scale=0.25 if e_dead else 1.0,
                )


@unreal.uclass()
class RiftTableController(unreal.PlayerController):
    @unreal.ufunction(override=True)
    def receive_begin_play(self) -> None:
        global _ACTIVE_SESSION
        self.set_editor_property("show_mouse_cursor", True)
        self.set_editor_property("enable_click_events", True)
        self.set_editor_property("enable_mouse_over_events", True)
        try:
            unreal.WidgetBlueprintLibrary.set_input_mode_game_and_ui_ex(
                self, None, unreal.MouseLockMode.DO_NOT_LOCK, False
            )
        except Exception:
            pass
        _ACTIVE_SESSION = RiftTableRuntime(self, release_channel=os.environ.get("AEGISFORGE_RELEASE_CHANNEL", "phase15"), d2_balance=True)

    @unreal.ufunction(override=True)
    def receive_tick(self, delta_seconds: float) -> None:
        if _ACTIVE_SESSION is not None and _ACTIVE_SESSION.pc == self:
            _ACTIVE_SESSION.tick(delta_seconds)


@unreal.uclass()
class RiftTableHUD(unreal.HUD):
    """AAA Chinese Dark-Folklore Ornate Lacquer HUD + Additive Rotating VFX + Interactive Onboarding + Tactical Preview."""

    def _draw_shadow_text(self, text: str, col: unreal.LinearColor, x: float, y: float, scale: float) -> None:
        sess = _ACTIVE_SESSION
        font = sess.cn_font if sess is not None else None
        if sess is not None and getattr(sess, "d2_balance", False):
            font = getattr(sess, "d2_kai_font" if scale >= 1.32 else "d2_song_font", None) or font
        eff_scale = scale * 0.84 if font is not None else scale
        # Phase D4: Crisp 1.5px translucent drop shadow only (removes muddy 4-way thick black outline!)
        self.draw_text(text, unreal.LinearColor(0.02, 0.02, 0.02, 0.78), x + 1.5, y + 1.5, font, eff_scale)
        self.draw_text(text, col, x, y, font, eff_scale)

    def _center_text(self, text, col, x, y, w, scale):
        cache = getattr(self, "_text_units_cache", None)
        if cache is None:
            cache = {}
            self._text_units_cache = cache
        units = cache.get(text)
        if units is None:
            import unicodedata
            units = sum(1.0 if unicodedata.east_asian_width(c) in "WF" else .55 for c in text)
            if len(cache) > 512:
                cache.clear()
            cache[text] = units
        width = units * 18.0 * scale * .84
        self._draw_shadow_text(text, col, x + max(0.0, (w - width) * .5), y, scale)

    def _layout_audit(self, name, rects, w, h):
        signature = tuple((k, tuple(round(v, 1) for v in r)) for k, r in rects.items())
        if getattr(self, "_layout_" + name, None) == signature:
            return
        setattr(self, "_layout_" + name, signature)
        bad = []
        for k, (x,y,rw,rh) in rects.items():
            if x < 0 or y < 0 or x+rw > w or y+rh > h:
                bad.append(k + ":OUT")
        items = list(rects.items())
        for i, (a, (x,y,rw,rh)) in enumerate(items):
            for b, (xx,yy,ww,hh) in items[i+1:]:
                if x < xx+ww and xx < x+rw and y < yy+hh and yy < y+rh:
                    bad.append(a + "/" + b)
        unreal.log("[D2_UI_BOUNDS] " + name + " " + str(signature) + " violations=" + str(bad))

    def _draw_ui_tex(
        self,
        tex_name: str,
        x: float,
        y: float,
        w: float,
        h: float,
        tint: unreal.LinearColor | None = None,
        fallback_bg: unreal.LinearColor | None = None,
    ) -> None:
        sess = _ACTIVE_SESSION
        tex = sess.ui_tex_cache.get(tex_name) if sess is not None else None
        if tex is not None:
            self.draw_texture(
                tex,
                float(x),
                float(y),
                float(w),
                float(h),
                0.0,
                0.0,
                1.0,
                1.0,
                tint or unreal.LinearColor(1.0, 1.0, 1.0, 1.0),
                unreal.BlendMode.BLEND_TRANSLUCENT,
                1.0,
                False,
                0.0,
                unreal.Vector2D(0.5, 0.5),
            )
        else:
            # Matte bronze hairline + dark xuan-paper fallback (rgba(14,17,21,0.88))
            self.draw_rect(unreal.LinearColor(0.72, 0.61, 0.37, 0.65), x - 1.5, y - 1.5, w + 3.0, h + 3.0)
            self.draw_rect(fallback_bg or unreal.LinearColor(0.055, 0.067, 0.082, 0.88), x, y, w, h)

    def _draw_ui_button(
        self,
        btn_key: str,
        tex_name: str,
        x: float,
        y: float,
        bw: float,
        bh: float,
        label: str,
        text_col: unreal.LinearColor,
        text_scale: float = 1.22,
        pulse_highlight: bool = False,
        centered: bool = False,
        hotkey_badge: str = "",
        icon_key: str = "",
        disabled: bool = False,
        ready_glow: bool = False,
    ) -> None:
        sess = _ACTIVE_SESSION
        if sess is None:
            return
        sess.hud_btn_rects[btn_key] = (x, y, bw, bh)
        is_hov = (sess.hovered_hud_btn == btn_key) and (not disabled)
        is_lacquer = tex_name in {
            "UI_Btn_Dark", "T_InkBtn_Idle", "T_UI_Btn_Lacquer_Idle",
            "T_UI_Btn_Lacquer_Hover", "T_UI_Btn_Lacquer_ReadyGlow", "T_UI_Btn_Lacquer_Disabled",
        }
        if is_lacquer:
            if disabled:
                eff_tex = "T_UI_Btn_Lacquer_Disabled"
            elif is_hov:
                eff_tex = "T_UI_Btn_Lacquer_Hover"
            elif ready_glow or pulse_highlight:
                eff_tex = "T_UI_Btn_Lacquer_ReadyGlow"
            else:
                eff_tex = "T_UI_Btn_Lacquer_Idle"
        else:
            eff_tex = tex_name
        tint_btn = None
        if pulse_highlight and not disabled:
            glow_k = 1.0 + 0.12 * math.sin(sess.elapsed_time * 6.0)
            tint_btn = unreal.LinearColor(glow_k, glow_k * 0.98, glow_k * 0.90, 1.0)
        elif disabled:
            tint_btn = unreal.LinearColor(0.86, 0.86, 0.88, 0.88)
        self._draw_ui_tex(eff_tex, x, y, bw, bh, tint=tint_btn)

        # Left sculpted icon (128x128 transparent StudioInk icon)
        pad_l = max(10.0, bw * 0.062)
        content_left = x + pad_l
        if icon_key:
            ic_tex = sess.ui_tex_cache.get(icon_key)
            if ic_tex is not None:
                ic_sz = max(18.0, min(30.0, bh * 0.54))
                ic_y = y + (bh - ic_sz) * 0.5
                ic_a = 0.58 if disabled else 0.98
                self.draw_texture(
                    ic_tex, content_left, ic_y, ic_sz, ic_sz, 0.0, 0.0, 1.0, 1.0,
                    unreal.LinearColor(1.0, 1.0, 1.0, ic_a), unreal.BlendMode.BLEND_TRANSLUCENT,
                    1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )
                content_left += ic_sz + max(5.0, bh * 0.12)

        # Right circular bronze-rimmed jade keycap seal (completely replaces legacy grey square badges!)
        content_right = x + bw - max(10.0, bw * 0.055)
        if hotkey_badge:
            hk_sc = max(0.76, text_scale * 0.72)
            cap_h = max(23.0, min(36.0, bh * 0.60))
            cap_w = cap_h * (1.28 if len(hotkey_badge) >= 3 else (1.10 if len(hotkey_badge) == 2 else 1.0))
            cap_x = x + bw - cap_w - max(9.0, bw * 0.052)
            cap_y = y + (bh - cap_h) * 0.5
            cap_tex = sess.ui_tex_cache.get("T_UI_Keycap_BronzeSeal")
            if cap_tex is not None:
                self.draw_texture(
                    cap_tex, cap_x, cap_y, cap_w, cap_h, 0.0, 0.0, 1.0, 1.0,
                    unreal.LinearColor(1.0, 1.0, 1.0, 0.72 if disabled else 0.98),
                    unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )
            else:
                self.draw_rect(unreal.LinearColor(0.82, 0.70, 0.42, 0.85), cap_x - 1.0, cap_y - 1.0, cap_w + 2.0, cap_h + 2.0)
                self.draw_rect(unreal.LinearColor(0.05, 0.06, 0.09, 0.94), cap_x, cap_y, cap_w, cap_h)
            hk_col = unreal.LinearColor(0.76, 0.74, 0.68, 0.80) if disabled else unreal.LinearColor(0.98, 0.90, 0.62, 1.0)
            self._center_text(hotkey_badge, hk_col, cap_x, cap_y + max(1.0, (cap_h - 17.0 * hk_sc * 0.84) * 0.5), cap_w, hk_sc)
            content_right = cap_x - max(10.0, bh * 0.22)

        ty = y + max(2.0, (bh - 18.0 * text_scale * 0.86) * 0.5)
        avail_lbl_w = max(32.0, content_right - content_left)
        if centered and not icon_key:
            self._center_text(label, text_col, content_left, ty, avail_lbl_w, text_scale)
        elif centered:
            self._center_text(label, text_col, content_left, ty, avail_lbl_w, text_scale)
        else:
            self._draw_shadow_text(label, text_col, content_left, ty, text_scale)

    @staticmethod
    def _sanitize_hud_line(txt: str) -> str:
        """Strip any orphan leading/trailing or unclosed brackets/colons caused by line truncation."""
        out = str(txt or "").strip()
        for open_ch, close_ch in (("[", "]"), ("(", ")"), ("（", "）"), ("【", "】")):
            while out.count(open_ch) > out.count(close_ch):
                idx = out.rfind(open_ch)
                if idx < 0:
                    break
                out = out[:idx].rstrip()
        while out and out[-1] in "(（[【:：·":
            out = out[:-1].rstrip()
        while out and out[0] in ")）]】:：·":
            out = out[1:].lstrip()
        return out

    @staticmethod
    def _wrap_cjk_lines(text: str, max_units: int) -> list[str]:
        """Wrap CJK/ASCII text cleanly by visual width units (CJK=2, ASCII=1) with zero dangling brackets/colons."""
        max_units = max(8, int(max_units))
        lines: list[str] = []
        cur = ""
        units = 0
        for ch in str(text).replace("\r", "").replace("\n", " "):
            w_u = 2 if ord(ch) > 127 else 1
            if units + w_u > max_units and cur:
                # Never leave an open bracket/colon dangling at the end of a wrapped line
                carry = ""
                if cur[-1] in "(（[【":
                    carry = cur[-1]
                    cur = cur[:-1]
                cleaned = RiftTableHUD._sanitize_hud_line(cur)
                if cleaned:
                    lines.append(cleaned)
                cur = carry + ch
                units = sum(2 if ord(c) > 127 else 1 for c in cur)
            else:
                cur += ch
                units += w_u
        cleaned_tail = RiftTableHUD._sanitize_hud_line(cur)
        if cleaned_tail:
            lines.append(cleaned_tail)
        return lines or [""]

    @staticmethod
    def resolve_card_art_texture(sess: Any, cid: str, card_def: dict | None = None) -> Any:
        """Single authoritative card-art texture resolver with element fallback so NO card renders a blank void."""
        if sess is None:
            return None
        cache = getattr(sess, "card_tex_cache", None) or {}
        if cid and cid in cache and cache[cid] is not None:
            return cache[cid]
        base_cid = str(cid or "").rstrip("+")
        if base_cid and base_cid in cache and cache[base_cid] is not None:
            return cache[base_cid]
        cdef = card_def or (getattr(sess, "catalog", {}) or {}).get(cid) or {}
        elem = str(cdef.get("element", "METAL")).upper()
        fallback_by_elem = {
            "FIRE": ("CARD_EmberSlash", "CARD_HellfireBrand", "CARD_LavaBurst"),
            "WATER": ("CARD_FrostJar", "CARD_GlacierWall", "CARD_FlowingWater"),
            "FROST": ("CARD_FrostJar", "CARD_GlacierWall"),
            "WOOD": ("CARD_AnvilTemper", "CARD_Overclock"),
            "METAL": ("CARD_SwiftBlade", "CARD_Superconduct", "CARD_BronzeArc"),
            "EARTH": ("CARD_ClockShield", "CARD_EarthQuake", "CARD_BaguaMirror"),
            "PACT_GOLD": ("CARD_Superconduct", "CARD_EmberSlash", "CARD_SwiftBlade"),
        }
        for fb in fallback_by_elem.get(elem, ("CARD_EmberSlash", "CARD_SwiftBlade")):
            if fb in cache and cache[fb] is not None:
                return cache[fb]
        for tex_v in cache.values():
            if tex_v is not None:
                return tex_v
        return None

    def draw_studio_card(
        self,
        card_def: dict,
        x: float,
        y: float,
        dw: float,
        dh: float,
        *,
        cid: str = "",
        is_upgraded: bool = False,
        override_element: str | None = None,
        can_afford: bool = True,
        card_tex: Any = None,
        is_hovered: bool = False,
        is_selected: bool = False,
        badge_num: int | None = None,
        s: float = 1.0,
    ) -> dict[str, Any]:
        """Single authoritative 4x StudioInk card renderer shared by Hand, Reward Draft, Shop, Deck Picker & Pile Viewer."""
        sess = _ACTIVE_SESSION
        eff_cid = cid or str(card_def.get("card_id", ""))
        resolved_tex = card_tex if card_tex is not None else self.resolve_card_art_texture(sess, eff_cid, card_def)
        if is_hovered or is_selected:
            gc = unreal.LinearColor(0.92, 0.78, 0.32, 0.84)
            self.draw_rect(gc, x - 3.5, y - 3.5, dw + 7.0, dh + 7.0)
        self._draw_dynamic_card_overlay(
            card_def,
            x,
            y,
            dw,
            dh,
            is_upgraded=is_upgraded or eff_cid.endswith("+"),
            override_element=override_element,
            can_afford=can_afford,
            card_tex=resolved_tex,
        )
        if not can_afford:
            self.draw_rect(unreal.LinearColor(0.04, 0.04, 0.05, 0.50), x + dw * 0.03, y + dh * 0.02, dw * 0.94, dh * 0.96)
        if badge_num is not None and sess is not None:
            hk_sz = max(18.0, round(21.0 * s))
            hk_x_c, hk_y_c = x + dw * 0.055, y + dh - hk_sz - dh * 0.042
            cap_c = sess.ui_tex_cache.get("T_UI_Keycap_BronzeSeal")
            if cap_c is not None:
                self.draw_texture(
                    cap_c, hk_x_c, hk_y_c, hk_sz, hk_sz, 0.0, 0.0, 1.0, 1.0,
                    unreal.LinearColor(1.0, 1.0, 1.0, 0.94), unreal.BlendMode.BLEND_TRANSLUCENT,
                    1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )
            else:
                self.draw_rect(unreal.LinearColor(0.05, 0.06, 0.08, 0.88), hk_x_c, hk_y_c, hk_sz, hk_sz)
            self._center_text(str(badge_num), unreal.LinearColor(0.96, 0.86, 0.54, 1.0), hk_x_c, hk_y_c + 1.0, hk_sz, max(0.76, 0.88 * s))
        eff_elem = str(override_element or card_def.get("element", "METAL")).upper()
        frame_key = {
            "METAL": "T_CardFrame_Metal", "WOOD": "T_CardFrame_Wood", "WATER": "T_CardFrame_Water",
            "FROST": "T_CardFrame_Water", "FIRE": "T_CardFrame_Fire", "EARTH": "T_CardFrame_Earth",
            "PACT_GOLD": "T_CardFrame_Metal",
        }.get(eff_elem, "T_CardFrame_Metal")
        has_frame = bool(sess is not None and sess.ui_tex_cache.get(frame_key) is not None)
        return {
            "cid": eff_cid,
            "has_art_tex": resolved_tex is not None,
            "has_frame_tex": has_frame,
            "rect": [round(x, 2), round(y, 2), round(dw, 2), round(dh, 2)],
        }

    def _draw_dynamic_card_overlay(
        self,
        card_def: dict,
        x: float,
        y: float,
        dw: float,
        dh: float,
        is_upgraded: bool = False,
        override_element: str | None = None,
        can_afford: bool = True,
        card_tex: Any = None,
    ) -> None:
        """Phase D4 StudioInk Sculpted Full-Bleed Card: Cropped Art + Ink Feather Mask + Sculpted Frame + Icon Stats."""
        from aegis_tools.rift_game.presentation import display_card_description, wrap_semantic_phrases
        sess = _ACTIVE_SESSION
        ov = format_card_dynamic_overlay(
            card_def,
            is_upgraded=is_upgraded,
            effective_elem=override_element,
        )
        eff_elem = str(override_element or card_def.get("element", "METAL")).upper()
        frame_key = {
            "METAL": "T_CardFrame_Metal",
            "WOOD": "T_CardFrame_Wood",
            "WATER": "T_CardFrame_Water",
            "FROST": "T_CardFrame_Water",
            "FIRE": "T_CardFrame_Fire",
            "EARTH": "T_CardFrame_Earth",
            "PACT_GOLD": "T_CardFrame_Metal",
        }.get(eff_elem, "T_CardFrame_Metal")
        ivory = unreal.LinearColor(0.97, 0.95, 0.89, 1.0)
        pure_white = unreal.LinearColor(1.0, 0.99, 0.96, 1.0)
        gold_stat = unreal.LinearColor(1.0, 0.95, 0.84, 1.0)
        jade_stat = unreal.LinearColor(0.48, 0.91, 0.85, 1.0)
        sc = max(0.24, dw / 512.0)

        # Layer 1: Full-bleed cropped central artwork (u=0.11..0.89, v=0.16..0.405 -> REMOVES old box & duplicate seal!)
        pad_x = dw * 0.042
        pad_y = dh * 0.032
        if card_tex is not None:
            self.draw_texture(
                card_tex,
                x + pad_x,
                y + dh * 0.11,
                dw - pad_x * 2.0,
                dh * 0.45,
                0.11,
                0.16,
                0.78,
                0.245,
                unreal.LinearColor(1.0, 1.0, 1.0, 1.0),
                unreal.BlendMode.BLEND_OPAQUE,
                1.0,
                False,
                0.0,
                unreal.Vector2D(0.5, 0.5),
            )
        else:
            self.draw_rect(unreal.LinearColor(0.06, 0.07, 0.09, 1.0), x + pad_x, y + pad_y, dw - pad_x * 2.0, dh - pad_y * 2.0)

        # Layer 2: Smooth ink-wash feather transition mask blending art seamlessly into rich dark xuan-paper text zone
        fmask = sess.ui_tex_cache.get("T_CardArt_FeatherMask") if sess is not None else None
        if fmask is not None:
            self.draw_texture(
                fmask, x, y, dw, dh, 0.0, 0.0, 1.0, 1.0,
                unreal.LinearColor(1.0, 1.0, 1.0, 1.0), unreal.BlendMode.BLEND_TRANSLUCENT,
                1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
            )
        else:
            self.draw_rect(unreal.LinearColor(0.05, 0.06, 0.08, 1.0), x + pad_x, y + dh * 0.54, dw - pad_x * 2.0, dh * 0.43)

        # Layer 3: Sculpted 4x-supersampled Song-dynasty element frame (1.35x jade orb + enlarged SINGLE center seal!)
        frame_tex = sess.ui_tex_cache.get(frame_key) if sess is not None else None
        if frame_tex is not None:
            self.draw_texture(
                frame_tex, x, y, dw, dh, 0.0, 0.0, 1.0, 1.0,
                unreal.LinearColor(1.0, 1.0, 1.0, 1.0), unreal.BlendMode.BLEND_TRANSLUCENT,
                1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
            )

        # Layer 4: Enlarged (+30%) Pure-White Cost Number centered inside 1.35x top-left jade medallion (center ~10.6%, 7.2%)
        orb_cx = x + dw * 0.106
        orb_cy = y + dh * 0.072
        cost_sc = max(1.20, sc * 4.25)
        cost_col = pure_white if can_afford else unreal.LinearColor(1.0, 0.48, 0.42, 1.0)
        self._center_text(ov["cost_text"], cost_col, orb_cx - dw * 0.11, orb_cy - 11.5 * cost_sc * 0.78, dw * 0.22, cost_sc)

        # Layer 5: Enlarged (+25%) Crisp Centered Card Name in top arched gilded plaque (clear of 1.35x orb)
        title_x = x + dw * 0.215
        title_w = dw * 0.725
        title_sc = max(1.06, sc * 3.42)
        max_tu = max(8, int(title_w / (9.2 * title_sc)))
        wcache = getattr(self, "_wrap_cache", None)
        if wcache is None:
            wcache = {}
            self._wrap_cache = wcache
        tkey = ("t", ov["name_zh"], max_tu)
        title_txt = wcache.get(tkey)
        if title_txt is None:
            title_txt = self._wrap_cjk_lines(ov["name_zh"], max_tu)[0]
            if len(wcache) > 512:
                wcache.clear()
            wcache[tkey] = title_txt
        self._center_text(title_txt, ivory, title_x, y + dh * 0.049, title_w, title_sc)

        # Layer 6: Enlarged Icon (24-28px) + Bold High-Contrast Core Stat Row (+35%) below the single center seal!
        stat_y = y + dh * 0.618
        icon_sz = max(23.0, min(32.0, dh * 0.102))
        stat_sc = max(1.32, sc * 4.55)
        stat_items: list[tuple[str, str, unreal.LinearColor]] = []
        if ov["damage"] > 0:
            stat_items.append(("T_Icon_Attack_Sword", str(ov["damage"]), gold_stat))
        if ov["shield"] > 0:
            stat_items.append(("T_Icon_Shield_Buckler", str(ov["shield"]), jade_stat))
        if int(card_def.get("draw", 0)) > 0:
            stat_items.append(("T_Icon_Draw_Scroll", f"+{int(card_def.get('draw', 0))}", ivory))

        if stat_items:
            gap_s = 12.0 * sc * 2.0
            item_ws = [icon_sz + 6.0 + max(1, len(val_txt)) * (12.0 * stat_sc) for _k, val_txt, _c in stat_items]
            total_sw = sum(item_ws) + max(0, len(stat_items) - 1) * gap_s
            cur_sx = x + (dw - total_sw) * 0.5
            for (ic_key, val_txt, val_col), iw in zip(stat_items, item_ws):
                ic_tex = sess.ui_tex_cache.get(ic_key) if sess is not None else None
                if ic_tex is not None:
                    self.draw_texture(
                        ic_tex, cur_sx, stat_y, icon_sz, icon_sz, 0.0, 0.0, 1.0, 1.0,
                        unreal.LinearColor(1.0, 1.0, 1.0, 1.0), unreal.BlendMode.BLEND_TRANSLUCENT,
                        1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                    )
                self._draw_shadow_text(val_txt, val_col, cur_sx + icon_sz + 5.0, stat_y + max(-1.0, (icon_sz - 18.0 * stat_sc * 0.85) * 0.5), stat_sc)
                cur_sx += iw + gap_s
        else:
            self._center_text(ov["stats_line"], gold_stat, x + dw * 0.08, stat_y, dw * 0.84, max(1.05, sc * 3.25))

        # Layer 7: Enlarged (+20%) Bright Warm-Xuan Semantic Phrase-Wrapped Synergy Line (NEVER tears Wu-Xing terms!)
        desc_sc = min(1.32, max(0.98, sc * 2.75))
        raw_tag = str(card_def.get("tag_zh") or "").strip()
        if not raw_tag:
            raw_tag = display_card_description(card_def).replace("\n", " ")
        for pref in ("【火行】", "【水行】", "【木行】", "【金行】", "【土行】", "火行", "水行", "木行", "金行", "土行"):
            if raw_tag.startswith(pref):
                raw_tag = raw_tag[len(pref):].lstrip(" ·•:：-")
                break
        max_du = max(12, int((dw * 0.86) / (9.0 * desc_sc)))
        dkey = ("d", raw_tag, max_du)
        wrapped = wcache.get(dkey)
        if wrapped is None:
            wrapped = wrap_semantic_phrases(raw_tag, max_du, max_lines=2)
            wcache[dkey] = wrapped
        desc_y = y + dh * 0.752
        line_step = max(18.0, dh * 0.090)
        for dline in wrapped:
            if desc_y + line_step * 0.55 > y + dh - pad_y - 4.0:
                break
            self._center_text(dline, unreal.LinearColor(0.90, 0.87, 0.78, 1.0), x + dw * 0.07, desc_y, dw * 0.86, desc_sc)
            desc_y += line_step

    def _draw_d2_ink(self, sess) -> None:
        from aegis_tools.rift_game.presentation import COLORS, attack_pose
        dash = getattr(sess, "hero_dash", None)
        if dash and dash["t"] < .44:
            if not hasattr(self, "_d2_hero_texture"):
                self._d2_hero_texture = unreal.load_asset("/Game/RiftTable/Textures/T_CHAR_Hero")
                if self._d2_hero_texture is None:
                    sess._d2_error("Hero afterimage texture missing")
            if self._d2_hero_texture:
                base, target = sess.hero_base_loc, dash["target_pos"]
                for j in (3, 2, 1):
                    t = max(0, dash["t"] - j * .030)
                    _, _, f = attack_pose(t)
                    if f <= 0:
                        continue
                    pos = self.project(unreal.Vector(base.x + (target.x - base.x) * f, base.y + (target.y - base.y) * f, base.z))
                    self.draw_texture(
                        self._d2_hero_texture, pos.x - 82, pos.y - 190, 164, 190, 0, 0, 1, 1,
                        unreal.LinearColor(.56, .88, .92, .28 / j), unreal.BlendMode.BLEND_TRANSLUCENT,
                        1.0, False, 0, unreal.Vector2D(.5, .5),
                    )
        if not hasattr(self, "_d2_textures"):
            self._d2_textures = {}
            for name in ("brush", "wave", "crescent", "bagua", "flame", "crack", "halo", "ripple"):
                tex = unreal.load_asset("/Game/VFX/InkTextures/T_Ink_" + name)
                self._d2_textures[name] = tex
                if tex is None:
                    sess._d2_error("Ink texture missing: " + name)
        effects = getattr(sess, "_d2_fx", [])
        live = []
        for loc, element, started in effects:
            age = sess.elapsed_time - started
            dur = 0.95 if element in {"WATER", "FROST", "FIRE", "METAL", "WOOD", "EARTH", "ULTIMATE"} else 0.68
            if age >= dur:
                continue
            live.append((loc, element, started))
            p = self.project(unreal.Vector(loc.x, loc.y, loc.z + 65))
            color = COLORS.get(element, COLORS["FIRE"])
            t = age / dur
            # Phase D4.5/D5: All-5-Element 4x Supersampled Song-Ink VFX Pack (>= 1.8x enemy width!)
            if element in {"WATER", "FROST"}:
                ta = sess.ui_tex_cache.get("T_VFX_Water_TidalArc_A")
                tb = sess.ui_tex_cache.get("T_VFX_Water_TidalArc_B")
                if ta is not None:
                    a_main = min(1.0, t * 7.5) * max(0.0, (1.0 - max(0.0, (t - 0.52) / 0.48)) ** 0.78)
                    sz_a = 390.0 + 185.0 * (1.0 - (1.0 - min(1.0, t * 1.4)) ** 2)
                    self.draw_texture(
                        ta, p.x - sz_a * 0.58, p.y - sz_a * 0.52, sz_a * 1.16, sz_a,
                        0.0, 0.0, 1.0, 1.0, unreal.LinearColor(0.92, 0.99, 1.0, a_main * 0.98),
                        unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, -22.0 + t * 54.0, unreal.Vector2D(0.5, 0.5),
                    )
                    self.draw_texture(
                        ta, p.x - sz_a * 0.48, p.y - sz_a * 0.44, sz_a * 0.96, sz_a * 0.88,
                        0.0, 0.0, 1.0, 1.0, unreal.LinearColor(0.32, 0.92, 0.96, a_main * 0.86),
                        unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 142.0 - t * 38.0, unreal.Vector2D(0.5, 0.5),
                    )
                if tb is not None:
                    a_sp = min(1.0, t * 6.0) * max(0.0, (1.0 - max(0.0, (t - 0.48) / 0.52)) ** 0.85)
                    sz_b = 410.0 + 210.0 * (1.0 - (1.0 - min(1.0, t * 1.3)) ** 2)
                    self.draw_texture(
                        tb, p.x - sz_b * 0.52, p.y - sz_b * 0.45, sz_b * 1.04, sz_b * 0.92,
                        0.0, 0.0, 1.0, 1.0, unreal.LinearColor(0.86, 0.99, 1.0, a_sp * 0.94),
                        unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, t * 24.0, unreal.Vector2D(0.5, 0.5),
                    )
                continue
            vfx_map = {
                "METAL": ("T_VFX_Metal_CrossSlash", unreal.LinearColor(1.0, 0.95, 0.78, 1.0), 430.0, 190.0),
                "FIRE": ("T_VFX_Fire_InkPillar", unreal.LinearColor(1.0, 0.92, 0.84, 1.0), 440.0, 210.0),
                "WOOD": ("T_VFX_Wood_JadeVines", unreal.LinearColor(0.90, 1.0, 0.92, 1.0), 420.0, 185.0),
                "EARTH": ("T_VFX_Earth_BaguaWall", unreal.LinearColor(1.0, 0.94, 0.80, 1.0), 400.0, 175.0),
                "ULTIMATE": ("T_VFX_Metal_CrossSlash", unreal.LinearColor(1.0, 0.88, 0.46, 1.0), 500.0, 220.0),
            }
            if element in vfx_map:
                tkey, base_tint, sz0, sz_grow = vfx_map[element]
                vtex = sess.ui_tex_cache.get(tkey)
                if vtex is not None:
                    a_v = min(1.0, t * 8.0) * max(0.0, (1.0 - max(0.0, (t - 0.50) / 0.50)) ** 0.76)
                    sz_v = sz0 + sz_grow * (1.0 - (1.0 - min(1.0, t * 1.45)) ** 2)
                    rot_v = 0.0 if element == "FIRE" else (-14.0 + t * 34.0)
                    self.draw_texture(
                        vtex, p.x - sz_v * 0.5, p.y - sz_v * 0.52, sz_v, sz_v,
                        0.0, 0.0, 1.0, 1.0,
                        unreal.LinearColor(base_tint.r, base_tint.g, base_tint.b, a_v * 0.96),
                        unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, rot_v, unreal.Vector2D(0.5, 0.5),
                    )
                    if element == "ULTIMATE":
                        ftex = sess.ui_tex_cache.get("T_VFX_Fire_InkPillar")
                        if ftex is not None:
                            self.draw_texture(
                                ftex, p.x - sz_v * 0.46, p.y - sz_v * 0.56, sz_v * 0.92, sz_v * 1.06,
                                0.0, 0.0, 1.0, 1.0,
                                unreal.LinearColor(1.0, 0.86, 0.72, a_v * 0.82),
                                unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                            )
                continue
            layers = {"FIRE": ("ripple", "flame", "brush", "halo"),
                      "WOOD": ("ripple", "brush", "wave", "halo"),
                      "METAL": ("bagua", "crescent", "brush", "halo"),
                      "EARTH": ("bagua", "crack", "brush", "halo")}.get(element, ("ripple", "crescent"))
            for j, name in enumerate(layers):
                tex = self._d2_textures.get(name)
                if tex is None:
                    continue
                q = max(0.0, min(1.0, (t-j*.07)/(1-j*.07)))
                if q <= 0:
                    continue
                size = (85 + 210 * (1-(1-q)**2)) * (1.0 if j != 1 else 1.25)
                tint = unreal.LinearColor(*color, (1-q)*.85)
                self.draw_texture(tex, p.x-size/2, p.y-size/2, size, size, 0, 0, 1, 1,
                                  tint, unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False,
                                  (1 if j % 2 else -1)*q*45, unreal.Vector2D(.5,.5))
        sess._d2_fx = live

    def _draw_d2_guidance(self, sess, w: float, h: float) -> None:
        from aegis_tools.rift_game.presentation import ELEMENTS, NAMES, COLORS, next_element, tutorial_hint, ui_scale
        s = ui_scale(h)
        last = getattr(sess, "d2_last_element", "")
        nxt = next_element(last)
        buttons = {k: r for k, r in sess.hud_btn_rects.items()
                   if k in {"pile_draw", "pile_discard", "mulligan", "shift_elem", "skin", "energy_orb"}}
        if buttons:
            top = min(r[1] for r in buttons.values())
            c_sz = round(154.0 * s)
            x0 = round(24.0 * s)
            y0 = max(round(h * 0.14), top - c_sz - round(10.0 * s))
            compass = (x0, y0, c_sz, c_sz)
            cx_c, cy_c = x0 + c_sz * 0.5, y0 + c_sz * 0.5
            astro_tex = sess.ui_tex_cache.get("T_UI_WuXing_Astrolabe_Base")
            glow_tex = sess.ui_tex_cache.get("T_UI_WuXing_NodeGlow")
            if astro_tex is not None:
                # 1) Draw HOLLOW ring halo UNDER/AROUND active element nodes first (NEVER covers Chinese glyphs!)
                node_r = c_sz * (628.0 / 2048.0)
                if glow_tex is not None:
                    for i, el in enumerate(ELEMENTS):
                        if el in (last, nxt):
                            ang = -math.pi / 2 + i * math.tau / 5.0
                            gx = cx_c + math.cos(ang) * node_r
                            gy = cy_c + math.sin(ang) * node_r
                            pulse_g = (0.72 + 0.22 * math.sin(sess.elapsed_time * 5.5)) if el == nxt else 0.56
                            gsz = round(42.0 * s)
                            gc = COLORS[el]
                            self.draw_texture(
                                glow_tex, gx - gsz * 0.5, gy - gsz * 0.5, gsz, gsz, 0.0, 0.0, 1.0, 1.0,
                                unreal.LinearColor(gc[0], gc[1], gc[2], pulse_g), unreal.BlendMode.BLEND_TRANSLUCENT,
                                1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                            )
                # 2) Sculpted 4x Bronze Bagua Wu-Xing Astrolabe drawn crisp on top so glyphs stay 100% razor-sharp!
                self.draw_texture(
                    astro_tex, x0, y0, c_sz, c_sz, 0.0, 0.0, 1.0, 1.0,
                    unreal.LinearColor(1.0, 1.0, 1.0, 0.98), unreal.BlendMode.BLEND_TRANSLUCENT,
                    1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )
                # 3) Delicate hollow outer rim halo around node perimeter (center alpha=0 -> glyph stays 100% untouched!)
                if glow_tex is not None:
                    for i, el in enumerate(ELEMENTS):
                        if el in (last, nxt):
                            ang = -math.pi / 2 + i * math.tau / 5.0
                            gx = cx_c + math.cos(ang) * node_r
                            gy = cy_c + math.sin(ang) * node_r
                            pulse_g = (0.68 + 0.20 * math.sin(sess.elapsed_time * 5.5)) if el == nxt else 0.50
                            gsz = round(38.0 * s)
                            gc = COLORS[el]
                            self.draw_texture(
                                glow_tex, gx - gsz * 0.5, gy - gsz * 0.5, gsz, gsz, 0.0, 0.0, 1.0, 1.0,
                                unreal.LinearColor(gc[0], gc[1], gc[2], pulse_g), unreal.BlendMode.BLEND_TRANSLUCENT,
                                1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                            )
                if nxt:
                    self._center_text("生" + NAMES[nxt], unreal.LinearColor(0.98, 0.88, 0.54, 1.0), x0, cy_c - 11.0 * s, c_sz, max(0.96, 1.22 * s))
            else:
                rad = c_sz * 0.36
                self.draw_rect(unreal.LinearColor(0.055, 0.067, 0.082, 0.72), x0 + 6.0 * s, y0 + 6.0 * s, c_sz - 12.0 * s, c_sz - 12.0 * s)
                for i, el in enumerate(ELEMENTS):
                    angle = -math.pi / 2 + i * math.tau / 5
                    na = angle + math.tau / 5
                    x, y = cx_c + rad * math.cos(angle), cy_c + rad * math.sin(angle)
                    nx, ny = cx_c + rad * math.cos(na), cy_c + rad * math.sin(na)
                    col = COLORS[el]
                    self.draw_line(x, y, nx, ny, unreal.LinearColor(*col, 0.95 if el in (last, nxt) else 0.45), max(2.0, 2.4 * s))
                    nsz = round(14.0 * s)
                    self.draw_rect(unreal.LinearColor(*col, 0.95), x - nsz, y - nsz, nsz * 2.0, nsz * 2.0)
                    self.draw_rect(unreal.LinearColor(0.055, 0.067, 0.082, 0.96), x - nsz + 2.0, y - nsz + 2.0, (nsz - 2.0) * 2.0, (nsz - 2.0) * 2.0)
                    self._center_text(NAMES[el], unreal.LinearColor(*col, 1.0), x - nsz, y - nsz * 0.72, nsz * 2.0, max(0.88, 1.15 * s))
            self._layout_audit("compass_buttons", dict(buttons, compass=compass), w, h)
        step = getattr(sess, "d2_guide_step", 3)
        if step < 3:
            tw, th = min(560.0 * s, w * 0.40), round(106.0 * s)
            tx, ty = (w - tw) * 0.5, h * 0.34
            self._draw_ui_tex("T_UI_Tooltip_Scroll", tx, ty, tw, th)
            self._center_text(f"临阵指引 {step + 1}/3", unreal.LinearColor(0.95, 0.84, 0.48, 1.0), tx, ty + 10.0 * s, tw, max(1.05, 1.35 * s))
            self._draw_ui_button("d2_skip", "T_UI_Btn_Lacquer_Idle", tx + tw - 114.0 * s, ty + th - 38.0 * s, 104.0 * s, 32.0 * s,
                                 "跳过", unreal.LinearColor(0.95, 0.88, 0.64, 1.0), max(0.86, 1.02 * s), centered=True, hotkey_badge="F8")
            self._draw_shadow_text(tutorial_hint(step), unreal.LinearColor(0.95, 0.93, 0.88, 1.0), tx + 18.0 * s, ty + 48.0 * s, max(0.94, 1.12 * s))
            for i, cid in enumerate(sess.hand):
                if i >= len(sess.hand_rects):
                    break
                card = sess.catalog.get(cid, {})
                el = card.get("element")
                match = (step == 0 and any(el == e.get("weakness") for e in sess._living_enemies())) or (step == 1 and el == nxt) or (step == 2 and int(card.get("shield", 0)) > 0)
                if match:
                    rx, ry, rw, rh = sess.hand_rects[i]
                    c = unreal.LinearColor(0.83, 0.69, 0.22, 0.85 + 0.15 * math.sin(sess.elapsed_time * 5.0))
                    for x1, y1, x2, y2 in ((rx, ry, rx + rw, ry), (rx, ry + rh, rx + rw, ry + rh), (rx, ry, rx, ry + rh), (rx + rw, ry, rx + rw, ry + rh)):
                        self.draw_line(x1, y1, x2, y2, c, max(2.5, 3.2 * s))
        idx = sess.selected_hand_idx if sess.selected_hand_idx is not None else sess.hovered_card_idx
        living = [e for e in sess.enemies if e["hp"] > 0]
        if getattr(sess, "d2_guide_step", 3) >= 3 and idx is not None and idx < len(sess.hand_rects) and idx < len(sess.hand) and living:
            card = sess.catalog.get(sess.hand[idx], {})
            if int(card.get("damage", 0)) > 0 or card.get("apply_status") in {"SHIELD_SLAM", "DOUBLE_BURN"}:
                target = next((e for e in living if e["slot"] == sess.hovered_enemy_slot), living[0])
                rx, ry, rw, rh = sess.hand_rects[idx]
                p13_st = getattr(sess, "p13_stage", None)
                act_t = p13_st.acts.get(f"P13_ENEMY_{int(target.get('slot', 0))}") if p13_st is not None else None
                if act_t is not None:
                    try:
                        orig, _ext = act_t.get_actor_bounds(False)
                        pos = self.project(unreal.Vector(orig.x, orig.y, orig.z + 15.0))
                    except Exception:
                        pos = self.project(unreal.Vector(target["base_pos"].x, target["base_pos"].y, target["base_pos"].z + 25.0))
                else:
                    pos = self.project(unreal.Vector(target["base_pos"].x, target["base_pos"].y, target["base_pos"].z + 25.0))
                ax, ay = rx + rw * 0.5, ry + 6.0 * s
                bx, by = float(pos.x), float(pos.y)
                # Guard against off-screen/unbounded boss skeletal projection: anchor cleanly to target enemy chest below plaque!
                if not (w * 0.30 <= bx <= w * 0.94 and h * 0.22 <= by <= h * 0.62):
                    ep_rect = getattr(sess, "_last_enemy_plaque_rects", {}).get(int(target.get("slot", 0)))
                    if ep_rect is not None:
                        bx = ep_rect[0] + ep_rect[2] * 0.5
                        by = min(h * 0.54, ep_rect[1] + ep_rect[3] + 108.0 * s)
                    else:
                        bx, by = w * 0.62, h * 0.44
                cx, cy = (ax + bx) * 0.5, min(ay, by) - max(95.0 * s, abs(bx - ax) * 0.22)
                elem_c = COLORS.get(str(card.get("element", "METAL")), (0.94, 0.80, 0.36))
                glow_col = unreal.LinearColor(elem_c[0], elem_c[1], elem_c[2], 0.42)
                core_col = unreal.LinearColor(1.0, 0.92, 0.62, 0.96)
                def _bz(t: float) -> tuple[float, float]:
                    return ((1.0 - t) ** 2 * ax + 2.0 * (1.0 - t) * t * cx + t * t * bx,
                            (1.0 - t) ** 2 * ay + 2.0 * (1.0 - t) * t * cy + t * t * by)
                # High-visibility 24-segment luminous Bezier targeting arc with outer halo + crisp bright core!
                for seg_k in range(0, 44, 2):
                    t0, t1 = seg_k / 44.0, min(0.96, (seg_k + 1.35) / 44.0)
                    x1, y1 = _bz(t0)
                    x2, y2 = _bz(t1)
                    self.draw_line(x1, y1, x2, y2, glow_col, max(6.0, 8.5 * s))
                    self.draw_line(x1, y1, x2, y2, core_col, max(2.6, 3.4 * s))
                # Sculpted sword-tip arrowhead at target chest
                px_pre, py_pre = _bz(0.92)
                dx, dy = bx - px_pre, by - py_pre
                length = max(1.0, math.hypot(dx, dy))
                dx, dy = dx / length, dy / length
                arr_l = max(16.0, 20.0 * s)
                arr_w = max(9.0, 11.0 * s)
                for sign in (-1.0, 1.0):
                    tx_a = bx - arr_l * dx + sign * arr_w * dy
                    ty_a = by - arr_l * dy - sign * arr_w * dx
                    self.draw_line(bx, by, tx_a, ty_a, glow_col, max(6.0, 8.0 * s))
                    self.draw_line(bx, by, tx_a, ty_a, core_col, max(3.0, 3.8 * s))

    def _draw_class_select(self, sess, w: float, h: float) -> None:
        from aegis_tools.rift_game.presentation import fit_lines
        gold = unreal.LinearColor(1,.86,.56,1)
        ink = unreal.LinearColor(.96,.89,.73,1)
        self.draw_rect(unreal.LinearColor(.035,.025,.02,.92),0,0,w,h)
        self._center_text("聊斋志异 · 五行铸剑",gold,0,22,w,1.75)
        gap=max(12.0,w*.018); cw=(w-48-gap*2)/3
        top=h*.14; ch=h*.61
        sess.class_choice_rects=[]; sess.calamity_btn_rects=[]
        for i,arch in enumerate(ARCHETYPES):
            x,y=24+i*(cw+gap),top
            sess.class_choice_rects.append((x,y,cw,ch))
            if sess.hovered_class_idx == i:
                self.draw_rect(gold,x-3,y-3,cw+6,ch+6)
            self._draw_ui_tex("UI_Frame_Panel",x,y,cw,ch)
            self._center_text(arch["name"],gold,x,y+24,cw,1.55)
            self._center_text(arch["badge"],ink,x,y+70,cw,1.12)
            yy=y+112
            relic_name, sep, effect = arch["relic"]["name"].partition("(")
            relic_label = f"遗物 {relic_name.strip()}\n{effect.rstrip(')')}" if sep else f"遗物 {relic_name}"
            for label in (f"生命 {arch['hp']}   铜钱 {arch['gold']}",arch["desc1"],arch["desc2"],
                          relic_label):
                for line in fit_lines(label,cw-48,1.12,max_lines=3):
                    self._draw_shadow_text(line,ink,x+24,yy,1.12)
                    yy+=30
                yy+=12
            by=y+ch-66
            self._draw_ui_tex("UI_Btn_Crimson",x+14,by,cw-28,52)
            self._center_text("【 择此道统 · 启程 】",gold,x+14,by+11,cw-28,1.25)
        yy=top+ch+18; bw=(w-48-5*8)/6
        for i,tier in enumerate(CALAMITY_TIERS):
            x=24+i*(bw+8)
            sess.calamity_btn_rects.append((x,yy,bw,46))
            self._draw_ui_tex("UI_Btn_Crimson" if sess.calamity_tier==i else "UI_Btn_Dark",x,yy,bw,46)
            self._center_text(tier["name"],gold,x,yy+10,bw,1.12)
        self._center_text("难度 " + CALAMITY_TIERS[sess.calamity_tier]["desc"],ink,0,yy+54,w,1.12)
        self._layout_audit("class_select",{**{f"class{i}":r for i,r in enumerate(sess.class_choice_rects)},
                          **{f"tier{i}":r for i,r in enumerate(sess.calamity_btn_rects)}},w,h)

    def _draw_lanruo_scroll_map(
        self,
        sess: Any,
        w: float,
        h: float,
        s: float,
        top_h: float,
        *,
        interactive: bool = True,
    ) -> None:
        """Phase D5.2: 4x Song-Dynasty 10-Layer Horizontal Scroll Map shared by ACT_MAP and [Tab] Preview."""
        from aegis_tools.rift_game.presentation import fit_lines, layout_act_map_nodes

        gold_hi = unreal.LinearColor(0.96, 0.86, 0.54, 1.0)
        ivory = unreal.LinearColor(0.96, 0.94, 0.88, 1.0)
        jade_hi = unreal.LinearColor(0.46, 0.90, 0.82, 1.0)

        self.draw_rect(unreal.LinearColor(0.022, 0.026, 0.034, 0.82), 0.0, top_h, w, h - top_h)

        mw = min(w * 0.95, round(1540.0 * s))
        mh = min(h - top_h - round(20.0 * s), round(828.0 * s))
        mx_s = round((w - mw) * 0.5, 2)
        my_s = round(top_h + (h - top_h - mh) * 0.5, 2)
        self._draw_ui_tex("T_UI_Map_ScrollBackdrop", mx_s, my_s, mw, mh)

        # Header left: Title + layer progress & 4-slot Sword Forge milestone hint (cleanly inset inside inner silk frame!)
        cur_layer_disp = max(1, min(10, int(sess.current_layer) + (2 if interactive else 1)))
        hdr_lx = mx_s + round(mw * 0.068)
        self._draw_shadow_text("兰若降妖堪舆图", gold_hi, hdr_lx, my_s + round(mh * 0.036), max(1.16, 1.34 * s))
        sub_m = (
            f"第 {cur_layer_disp} / 10 重 · 四槽剑胚 1/3/6/8 重开槽 · 点击亮环节点前行"
            if interactive
            else f"堪舆预览（当前第 {cur_layer_disp} / 10 重）· 四槽剑胚 1/3/6/8 重开槽"
        )
        self._draw_shadow_text(sub_m, ivory, hdr_lx, my_s + round(mh * 0.082), max(0.82, 0.94 * s))

        # Header right: Compact 6-icon Song seal legend + Close button (inset >= 6.8% from right scroll roller!)
        legend_items = (
            ("T_Icon_Map_Combat", "妖战"),
            ("T_Icon_Map_Elite", "精英"),
            ("T_Icon_Map_Event", "奇遇"),
            ("T_Icon_Map_Shop", "鬼市"),
            ("T_Icon_Map_Forge", "剑炉"),
            ("T_Icon_Map_Boss", "老妖"),
        )
        leg_ic = round(21.0 * s)
        leg_step = round(68.0 * s)
        right_inner = mx_s + mw - round(mw * 0.066)
        close_reserve = round(106.0 * s) if not interactive else 0.0
        leg_x0 = right_inner - close_reserve - len(legend_items) * leg_step
        leg_y = my_s + round(mh * 0.060)
        for li_g, (ltex, llbl) in enumerate(legend_items):
            lx = leg_x0 + li_g * leg_step
            self._draw_ui_tex(ltex, lx, leg_y, leg_ic, leg_ic)
            self._draw_shadow_text(llbl, ivory, lx + leg_ic + 4.0 * s, leg_y + 1.5 * s, max(0.78, 0.88 * s))
        if not interactive:
            self._draw_ui_button(
                "map_close", "T_UI_Btn_Lacquer_Idle",
                right_inner - round(96.0 * s), my_s + round(mh * 0.048), round(96.0 * s), round(34.0 * s),
                "返回", gold_hi, max(0.84, 0.94 * s), hotkey_badge="Tab",
            )

        # Compute deterministic 10-layer left-to-right node layout
        geom_map = layout_act_map_nodes(sess.act_map, mx_s, my_s, mw, mh)
        reach = sess.get_reachable_node_ids()
        node_lookup: dict[str, dict] = {nd["id"]: nd for row in sess.act_map for nd in row}

        def _draw_dashed_brush(x0: float, y0: float, x1: float, y1: float, col: unreal.LinearColor, lw: float, dash: float, gap: float) -> None:
            dx, dy = x1 - x0, y1 - y0
            dist = math.hypot(dx, dy)
            if dist < 1.0:
                return
            ux, uy = dx / dist, dy / dist
            pos = 0.0
            while pos < dist:
                end_p = min(dist, pos + dash)
                self.draw_line(x0 + ux * pos, y0 + uy * pos, x0 + ux * end_p, y0 + uy * end_p, col, lw)
                pos += dash + gap

        # 1) Draw brush-stroke DAG connecting routes
        pulse_k = 0.5 + 0.5 * math.sin(sess.elapsed_time * 5.2)
        for row in sess.act_map:
            for nd in row:
                nid = nd["id"]
                g0 = geom_map.get(nid)
                if not g0:
                    continue
                x0, y0 = float(g0["cx"]), float(g0["cy"])
                for nxt_id in nd.get("next_ids", []):
                    g1 = geom_map.get(nxt_id)
                    if not g1:
                        continue
                    x1, y1 = float(g1["cx"]), float(g1["cy"])
                    nxt_nd = node_lookup.get(nxt_id, {})
                    is_walked = bool(nd.get("visited")) and (bool(nxt_nd.get("visited")) or nxt_id == sess.current_node_id)
                    is_frontier = (nid == sess.current_node_id and nxt_id in reach)
                    if is_walked:
                        self.draw_line(x0, y0, x1, y1, unreal.LinearColor(0.84, 0.70, 0.34, 0.92), max(2.8, 3.6 * s))
                    elif is_frontier:
                        fcol = unreal.LinearColor(0.98, 0.72 + 0.14 * pulse_k, 0.28, 0.88 + 0.12 * pulse_k)
                        _draw_dashed_brush(x0, y0, x1, y1, fcol, max(3.0, 4.0 * s), 13.0 * s, 7.0 * s)
                    else:
                        _draw_dashed_brush(x0, y0, x1, y1, unreal.LinearColor(0.62, 0.54, 0.40, 0.44), max(1.8, 2.2 * s), 9.0 * s, 9.0 * s)

        # 2) Bottom 10-layer ruler ticks (`一重`..`十重·黑山`) cleanly INSIDE bottom scroll band (between 88% and 95% of mh!)
        layer_zh = ("一重", "二重", "三重", "四重", "五重", "六重", "七重", "八重", "九重", "十重·黑山")
        slot_layers = {0, 2, 5, 7}  # 1, 3, 6, 8
        ruler_y = my_s + round(mh * 0.884)
        for li in range(len(sess.act_map)):
            row = sess.act_map[li]
            if not row:
                continue
            g_col = geom_map.get(row[0]["id"])
            if not g_col:
                continue
            cx_col = float(g_col["cx"])
            lbl_l = layer_zh[li] if li < len(layer_zh) else f"第{li+1}重"
            is_cur_col = (li == int(sess.current_layer))
            self._center_text(lbl_l, gold_hi if (is_cur_col or li == 9) else ivory, cx_col - 48.0 * s, ruler_y, 96.0 * s, max(0.76, 0.86 * s))
            if li in slot_layers:
                self._center_text("开剑槽", jade_hi, cx_col - 40.0 * s, ruler_y + round(19.0 * s), 80.0 * s, max(0.68, 0.76 * s))

        # 3) Draw sculpted circular node seals with 3 clear states (Cleared / Current / Reachable / Future)
        icon_by_type = {
            "COMBAT": "T_Icon_Map_Combat",
            "ELITE": "T_Icon_Map_Elite",
            "EVENT": "T_Icon_Map_Event",
            "SHOP": "T_Icon_Map_Shop",
            "REST": "T_Icon_Map_Forge",
            "BOSS": "T_Icon_Map_Boss",
        }
        short_lbl_by_type = {
            "COMBAT": "妖战", "ELITE": "精英", "EVENT": "奇遇",
            "SHOP": "鬼市", "REST": "剑炉", "BOSS": "黑山老妖",
        }
        inspect_id = sess.hovered_map_inspect_id or sess.hovered_act_node_id or getattr(sess, "pinned_map_inspect_id", None)
        audit_nodes: dict[str, tuple[float, float, float, float]] = {}
        sess._last_map_nodes_audit = []

        for row in sess.act_map:
            for nd in row:
                nid = nd["id"]
                g = geom_map.get(nid)
                if not g:
                    continue
                cx, cy, base_r = float(g["cx"]), float(g["cy"]), float(g["r"])
                is_reach = (nid in reach)
                is_cur = (nid == sess.current_node_id)
                is_cleared = bool(nd.get("visited")) and not is_cur
                is_hov = (nid == inspect_id)
                zoom = 1.15 if (is_hov and (is_reach or not interactive)) else (1.06 if is_hov else 1.0)
                r_draw = base_r * zoom
                nx, ny, nw, nh = cx - r_draw, cy - r_draw, r_draw * 2.0, r_draw * 2.0
                sess.map_node_rects[nid] = (nx, ny, nw, nh)
                audit_nodes[nid] = (nx, ny, nw, nh)
                sess._last_map_nodes_audit.append({"id": nid, "type": nd["type"], "layer": nd["layer"], "rect": [round(nx, 2), round(ny, 2), round(nw, 2), round(nh, 2)]})

                # Status ring behind/around seal
                if is_reach:
                    ring_r = r_draw * (1.36 + 0.06 * pulse_k)
                    self._draw_ui_tex(
                        "T_UI_Map_NodeRing_Active",
                        cx - ring_r, cy - ring_r, ring_r * 2.0, ring_r * 2.0,
                        unreal.LinearColor(1.0, 0.96, 0.88, 0.82 + 0.18 * pulse_k),
                    )
                elif is_cur:
                    ring_r = r_draw * 1.32
                    self._draw_ui_tex(
                        "T_UI_Map_NodeRing_Active",
                        cx - ring_r, cy - ring_r, ring_r * 2.0, ring_r * 2.0,
                        unreal.LinearColor(0.38, 0.96, 0.86, 0.96),
                    )

                ic_key = icon_by_type.get(nd["type"], "T_Icon_Map_Combat")
                if is_cur or is_reach or is_hov:
                    ic_tint = unreal.LinearColor(1.06, 1.04, 1.0, 1.0)
                elif is_cleared:
                    ic_tint = unreal.LinearColor(0.76, 0.74, 0.68, 0.90)
                else:
                    ic_tint = unreal.LinearColor(0.64, 0.62, 0.58, 0.84)
                self._draw_ui_tex(ic_key, nx, ny, nw, nh, ic_tint)

                if is_cleared:
                    cr = r_draw * 1.12
                    self._draw_ui_tex("T_UI_Map_NodeRing_Cleared", cx - cr, cy - cr, cr * 2.0, cr * 2.0)

                # Short crisp label under node
                lbl_n = "当前" if is_cur else short_lbl_by_type.get(nd["type"], "妖战")
                lbl_col = jade_hi if is_cur else (gold_hi if (is_reach or nd["type"] == "BOSS") else unreal.LinearColor(0.84, 0.80, 0.72, 0.92))
                self._center_text(lbl_n, lbl_col, cx - 44.0 * s, ny + nh + 2.0 * s, 88.0 * s, max(0.78, 0.88 * s))

        self._layout_audit("act_map_nodes", audit_nodes, w, h)

        # 4) Hover node intelligence Xuan-paper scroll (safe zone clamped strictly inside scroll!)
        if inspect_id and inspect_id in node_lookup and inspect_id in geom_map:
            ind = node_lookup[inspect_id]
            ig = geom_map[inspect_id]
            ntype = str(ind.get("type", "COMBAT"))
            l_1b = int(ind.get("layer", 0)) + 1
            intel_copy = {
                "COMBAT": ("常规妖魔遭遇", "风险：中等 · 战后获得铜钱、玄铁矿石与战法三选一入卷。"),
                "ELITE": ("凶煞精英拦截", "风险：较高 · 掉落丰厚铜钱、强力战法与五行剑魄进阶机会。"),
                "EVENT": ("聊斋孤庭奇遇", "风险：未知 · 邂逅聂小倩/婴宁等灵伴、秘宝或剑铭抉择。"),
                "SHOP": ("兰若鬼市商铺", "安全区域 · 消耗铜钱购置精雕战法、遗物、删牌或精炼强化。"),
                "REST": ("古剑炉休整地", "安全区域 · 可打坐回复 42% 最大生命，或免费精炼 1 张核心牌。"),
                "BOSS": ("终局 · 黑山老妖大殿", "高危终局 · 施放【污秽锁槽】封印剑槽，需克制/相生净化破局！"),
            }
            ititle, idesc = intel_copy.get(ntype, intel_copy["COMBAT"])
            slot_note = "里程碑：抵达本重自动开启新一枚【剑胚四相】槽位！" if l_1b in {1, 3, 6, 8} else ""
            st_tag = "当前可选 · 点击前行" if (interactive and inspect_id in reach) else ("当前所在位置" if inspect_id == sess.current_node_id else ("已破除通关" if ind.get("visited") else "前方路线情报"))

            tip_w = min(mw * 0.37, round(520.0 * s))
            t_sc = max(0.82, 0.92 * s)
            body_lines = [self._sanitize_hud_line(ln) for ln in fit_lines(idesc, tip_w - 64.0 * s, t_sc, glyph_width=18.5, max_lines=2)]
            if slot_note:
                body_lines.append(slot_note)
            line_h_m = round(21.0 * s)
            tip_h = round(68.0 * s + len(body_lines) * line_h_m)

            icx, icy, ir = float(ig["cx"]), float(ig["cy"]), float(ig["r"])
            # Place intel scroll in the upper node-free sky band cleanly clear of all 21 map nodes!
            if icx < mx_s + mw * 0.52:
                tx = mx_s + mw - tip_w - round(mw * 0.068)
            else:
                tx = mx_s + round(mw * 0.068)
            ty = my_s + round(mh * 0.142)

            self._draw_ui_tex("T_UI_Tooltip_Scroll", tx, ty, tip_w, tip_h)
            self._draw_shadow_text(f"第 {l_1b} 重 · {ititle}", gold_hi, tx + 28.0 * s, ty + 12.0 * s, max(0.92, 1.04 * s))
            self._draw_shadow_text(st_tag, jade_hi if inspect_id in reach else ivory, tx + 28.0 * s, ty + 35.0 * s, max(0.80, 0.88 * s))
            ly_m = ty + 58.0 * s
            for bl in body_lines:
                self._draw_shadow_text(bl, ivory, tx + 28.0 * s, ly_m, t_sc)
                ly_m += line_h_m

    @unreal.ufunction(override=True)
    def receive_draw_hud(self, size_x: int, size_y: int) -> None:
        sess = _ACTIVE_SESSION
        if sess is None:
            return
        w, h = float(size_x), float(size_y)
        pres_mod = getattr(self, "_pres_mod", None)
        if pres_mod is None:
            from aegis_tools.rift_game import presentation as pres_mod
            self._pres_mod = pres_mod
        layout_enemy_plaques = pres_mod.layout_enemy_plaques
        layout_hand_cards = pres_mod.layout_hand_cards
        short_relic_badge = pres_mod.short_relic_badge
        ui_scale = pres_mod.ui_scale
        s = ui_scale(h)
        # Keep 2.5D Gongbi backdrop 100% full-bleed (cached by viewport+wave to keep steady 58-60 FPS!)
        bd_sig = (size_x, size_y, int(sess.wave_idx))
        bd_cnt = int(getattr(self, "_bd_sync_cnt", 0)) + 1
        self._bd_sync_cnt = bd_cnt
        if getattr(sess, "p13_stage", None) is not None and hasattr(sess.p13_stage, "sync_backdrop_full_bleed"):
            if getattr(self, "_bd_sync_sig", None) != bd_sig or (bd_cnt % 20 == 0):
                sess.p13_stage.sync_backdrop_full_bleed(w, h)
                self._bd_sync_sig = bd_sig

        sess.hud_btn_rects = {}
        sess.relic_badge_tips = []
        if sess.phase == "CLASS_SELECT":
            self._draw_class_select(sess, w, h)
            return
        vis = sess.tutorial.get_ui_visibility()

        # Subtle Ink Vignette around viewport edges (soft Song-painting perimeter framing, zero purple borders)
        vig_t = max(14.0, round(h * 0.022))
        for step_i, a_v in enumerate((0.36, 0.18, 0.07)):
            vc = unreal.LinearColor(0.043, 0.051, 0.063, a_v)
            band = vig_t * (step_i + 1) * 0.55
            self.draw_rect(vc, 0.0, 0.0, w, band)
            self.draw_rect(vc, 0.0, h - band, w, band)
            self.draw_rect(vc, 0.0, 0.0, band * 1.1, h)
            self.draw_rect(vc, w - band * 1.1, 0.0, band * 1.1, h)

        # Full-screen Elemental Hit-Flash overlay (gentle anti-fatigue opacity <= 0.24)
        if sess.screen_flash_timer > 0.0:
            a = min(0.24, sess.screen_flash_timer * 0.95)
            c = sess.screen_flash_color
            self.draw_rect(unreal.LinearColor(c.r, c.g, c.b, a), 0.0, 0.0, w, h)

        # 1. PHASE D4.5 FEATHERED INK-FADE TOP BAR (Enlarged crisp typography + translucent ink pill pads!)
        top_h = max(50.0, round(h * 0.058))
        bronze = unreal.LinearColor(0.80, 0.68, 0.42, 0.86)
        ivory = unreal.LinearColor(0.97, 0.95, 0.90, 1.0)
        gold_hi = unreal.LinearColor(0.96, 0.83, 0.46, 1.0)
        jade_hi = unreal.LinearColor(0.48, 0.92, 0.84, 1.0)
        top_fade = sess.ui_tex_cache.get("T_UI_TopBar_InkFade")
        if top_fade is not None:
            self.draw_texture(
                top_fade, 0.0, 0.0, w, top_h * 1.48, 0.0, 0.0, 1.0, 1.0,
                unreal.LinearColor(1.0, 1.0, 1.0, 1.0), unreal.BlendMode.BLEND_TRANSLUCENT,
                1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
            )
        else:
            self.draw_rect(unreal.LinearColor(0.055, 0.067, 0.082, 0.84), 0.0, 0.0, w, top_h)

        top_title = (
            sess._tutorial_encounter_title
            if sess.tutorial.is_active
            else sess.active_waves[min(sess.wave_idx, len(sess.active_waves) - 1)]["title"]
        )
        if (not sess.tutorial.is_active) and any("狐魅" in str(e.get("name", "")) for e in sess.enemies):
            top_title = "第 1/5 波 · 荒祠狐魅"
        elif (not sess.tutorial.is_active) and sess.wave_idx >= 4:
            top_title = "第 5/5 波 · 幽冥黑山殿"
        short_title = top_title.split("（", 1)[0].split("[", 1)[0].strip()
        if len(short_title) > 15:
            short_title = short_title[:14] + "…"
        txt_y = max(8.0, (top_h - 22.0 * s) * 0.5)
        self._draw_shadow_text(short_title, gold_hi, 18.0 * s, txt_y, max(1.08, 1.32 * s))

        # Hero HP Bar with glossy sculpted fill + Shield Jade Pill (dynamic clearance >= 24*s from wave title!)
        hp_x = max(336.0 * s, w * 0.215)
        hp_w = round(198.0 * s)
        hp_h = round(29.0 * s)
        hp_y = (top_h - hp_h) * 0.5
        hp_ratio = max(0.0, min(1.0, sess.hero_hp / max(1, sess.hero_max_hp)))
        disp_ratio = max(hp_ratio, min(1.0, sess.hero_display_hp / max(1, sess.hero_max_hp)))
        self.draw_rect(bronze, hp_x - 1.5, hp_y - 1.5, hp_w + 3.0, hp_h + 3.0)
        self.draw_rect(unreal.LinearColor(0.09, 0.04, 0.04, 0.94), hp_x, hp_y, hp_w, hp_h)
        if disp_ratio > hp_ratio + 0.004:
            self.draw_rect(unreal.LinearColor(0.88, 0.72, 0.34, 0.90), hp_x + 1.5, hp_y + 1.5, (hp_w - 3.0) * disp_ratio, hp_h - 3.0)
        hp_fill_tex = sess.ui_tex_cache.get("T_UI_Bar_HP_Fill")
        if hp_fill_tex is not None and hp_ratio > 0.001:
            self.draw_texture(
                hp_fill_tex, hp_x + 1.5, hp_y + 1.5, (hp_w - 3.0) * hp_ratio, hp_h - 3.0,
                0.0, 0.0, hp_ratio, 1.0, unreal.LinearColor(1.0, 1.0, 1.0, 1.0),
                unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
            )
        else:
            self.draw_rect(unreal.LinearColor(0.78, 0.29, 0.19, 0.96), hp_x + 1.5, hp_y + 1.5, (hp_w - 3.0) * hp_ratio, hp_h - 3.0)
        self._center_text(f"生命 {sess.hero_hp}/{sess.hero_max_hp}", ivory, hp_x, hp_y + max(2.0, (hp_h - 19.0 * s) * 0.5), hp_w, max(1.05, 1.28 * s))

        sh_x = hp_x + hp_w + 10.0 * s
        sh_w = round(108.0 * s)
        sh_bg = unreal.LinearColor(0.14, 0.36, 0.34, 0.92) if sess.hero_shield > 0 else unreal.LinearColor(0.07, 0.09, 0.12, 0.82)
        self.draw_rect(unreal.LinearColor(0.30, 0.72, 0.66, 0.88) if sess.hero_shield > 0 else bronze, sh_x - 1.0, hp_y - 1.0, sh_w + 2.0, hp_h + 2.0)
        self.draw_rect(sh_bg, sh_x, hp_y, sh_w, hp_h)
        self._center_text(f"护盾 {sess.hero_shield}", jade_hi if sess.hero_shield > 0 else ivory, sh_x, hp_y + max(2.0, (hp_h - 19.0 * s) * 0.5), sh_w, max(1.02, 1.24 * s))

        # Enlarged (+18%) Economy + Weapon + Combo on ink-feathered gilded scroll trays (zero flat grey rectangles!)
        info_x = sh_x + sh_w + 14.0 * s
        right_util_limit = w - round(478.0 * s)
        pill_h = round(31.0 * s)
        pill_y = (top_h - pill_h) * 0.5
        tray_tex = sess.ui_tex_cache.get("T_UI_EnemyPlaque_Scroll")

        def _draw_top_pill(text_p: str, col_p: unreal.LinearColor, sc_p: float, pad_w: float) -> None:
            nonlocal info_x
            if info_x + pad_w > right_util_limit:
                return
            if tray_tex is not None:
                self.draw_texture(
                    tray_tex, info_x, pill_y - 2.0, pad_w, pill_h + 4.0, 0.0, 0.0, 1.0, 1.0,
                    unreal.LinearColor(1.0, 1.0, 1.0, 0.86), unreal.BlendMode.BLEND_TRANSLUCENT,
                    1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )
            else:
                self.draw_rect(unreal.LinearColor(0.045, 0.058, 0.078, 0.70), info_x, pill_y, pad_w, pill_h)
            self._center_text(text_p, col_p, info_x, pill_y + max(2.0, (pill_h - 19.0 * s) * 0.5), pad_w, sc_p)
            info_x += pad_w + round(8.0 * s)

        if not sess.tutorial.is_active:
            _draw_top_pill(f"铜钱 {sess.gold} · Lv.{sess.hero_level}", ivory, max(1.04, 1.24 * s), round(184.0 * s))
            if sess.is_unlocked("forge") or sess.weapon_level > 0:
                _draw_top_pill(f"神兵 +{sess.weapon_level} · 矿 {sess.forge_ore}", gold_hi, max(1.04, 1.24 * s), round(182.0 * s))

        if vis["show_combo"] and not vis["show_skip_tutorial"]:
            cb_col = unreal.LinearColor(0.98, 0.78, 0.38, 1.0) if sess.combo_mult >= 1.5 else gold_hi
            _draw_top_pill(f"连击 ×{sess.combo_mult:.2f}", cb_col, max(1.06, (1.36 if sess.combo_flash > 0 else 1.24) * s), round(138.0 * s))

        # Top-Right Compact Octagonal Bronze Nav Badges (Icon + Minimal Label + Circular Bronze Keycap!)
        btn_h_top = round(top_h - 8.0 * s)
        btn_y_top = (top_h - btn_h_top) * 0.5
        if vis["show_skip_tutorial"]:
            sw_btn = round(170.0 * s)
            self._draw_ui_button("skip_tutorial", "T_UI_Btn_Lacquer_Idle", w - sw_btn - 14.0 * s, btn_y_top, sw_btn, btn_h_top, "跳过教程", gold_hi, max(1.00, 1.16 * s), centered=True, hotkey_badge="F8")
        elif not sess.tutorial.is_active:
            bag_qty = sum(int(it.get("qty", 0)) for it in sess.bag_items)
            uw1, uw2, uw3 = round(148.0 * s), round(158.0 * s), round(142.0 * s)
            ugap = round(7.0 * s)
            ux0 = w - (uw1 + uw2 + uw3 + ugap * 2 + 14.0 * s)
            self._draw_ui_button("map_view", "T_UI_Btn_Lacquer_Idle", ux0, btn_y_top, uw1, btn_h_top, "地图", ivory, max(0.92, 1.04 * s), centered=False, hotkey_badge="Tab", icon_key="T_Icon_Nav_Map")
            self._draw_ui_button("bag_view", "T_UI_Btn_Lacquer_Idle", ux0 + uw1 + ugap, btn_y_top, uw2, btn_h_top, f"行囊 {bag_qty}", ivory, max(0.92, 1.04 * s), centered=False, hotkey_badge="I", icon_key="T_Icon_Nav_Bag")
            self._draw_ui_button("bgm", "T_UI_Btn_Lacquer_Idle", ux0 + uw1 + uw2 + ugap * 2, btn_y_top, uw3, btn_h_top, "静音" if sess.bgm_muted else "音效", gold_hi, max(0.92, 1.04 * s), centered=False, hotkey_badge="M", icon_key="T_Icon_Nav_Audio")

        # 2. ROW 2: SCULPTED BRONZE RELIC SOCKET BADGES (`T_Icon_Relic_Socket` + enlarged brighter titles!)
        badge_y = top_h + round(8.0 * s)
        badge_h = round(34.0 * s)
        bx_cur = round(16.0 * s)
        max_badge_x = w * 0.54

        def _add_badge(short_lbl: str, full_title: str, full_desc: str, accent_col: unreal.LinearColor, flash: bool = False) -> None:
            nonlocal bx_cur
            clean_lbl = str(short_lbl or "").translate(str.maketrans("", "", "【】[]()（）")).strip() or "秘宝"
            bw_b = max(round(108.0 * s), round(len(clean_lbl) * 20.0 * s + 40.0 * s))
            if bx_cur + bw_b > max_badge_x:
                return
            rect_b = (bx_cur, badge_y, bw_b, badge_h)
            sess.relic_badge_tips.append((rect_b, full_title, full_desc))
            socket_tint = unreal.LinearColor(1.18, 1.08, 0.78, 1.0) if flash else unreal.LinearColor(1.0, 1.0, 1.0, 0.96)
            self._draw_ui_tex("T_Icon_Relic_Socket", bx_cur, badge_y, bw_b, badge_h, socket_tint)
            self._center_text(clean_lbl, gold_hi if flash else ivory, bx_cur + round(6.0 * s), badge_y + max(2.0, (badge_h - 18.0 * s) * 0.5), bw_b - round(12.0 * s), max(0.96, 1.14 * s))
            bx_cur += bw_b + round(8.0 * s)

        if vis["show_relics"]:
            for rel in sess.relics:
                full_n = str(rel.get("name", ""))
                s_lbl = short_relic_badge(full_n)
                _add_badge(s_lbl, s_lbl, full_n, bronze, flash=(float(rel.get("flash", 0.0)) > 0.0))
            for aug in sess.hex_augments:
                a_name = str(aug.get("name", ""))
                s_lbl = short_relic_badge(a_name)
                a_desc = f"{aug.get('desc1', '')} {aug.get('desc2', '')}".strip() or a_name
                a_col = gold_hi if aug.get("tier") in {"GOLD", "PRISMATIC"} else bronze
                _add_badge(s_lbl, a_name, a_desc, a_col)
            for comp in sess.companions:
                c_name = str(comp.get("name", ""))
                _add_badge(short_relic_badge(c_name), f"灵伴 · {c_name}", str(comp.get("desc", "")), jade_hi)
        if sess.judge_mark_turns > 0:
            _add_badge(f"勾魂{sess.judge_mark_turns}", "生死簿勾魂", f"剩余{sess.judge_mark_turns}回合，破防陆判可解！", unreal.LinearColor(0.78, 0.29, 0.19, 0.95), flash=True)
        if getattr(sess, "dev_overlay_enabled", False):
            _add_badge("DEV", f"Release {sess.active_release_id}", f"Manifest: {sess.active_manifest_sha256[:16]}", jade_hi)

        # 4. LIVE AI AGENT / AIGC PIPELINE MONITOR PANEL (Ornate Scroll Panel, toggleable with [G])
        if sess.show_agent_hud:
            px, py, pw, ph = 18.0, (168.0 if (sess.hex_augments or sess.judge_mark_turns > 0) else 130.0), 516.0, 290.0
            self._draw_ui_tex("UI_Frame_Panel", px, py, pw, ph)
            self._draw_shadow_text("2026 游戏 AI Agent / AIGC 研发管线 [G]", unreal.LinearColor(1.0, 0.88, 0.44, 1.0), px + 26.0, py + 22.0, 1.24)
            lines = [
                f"[1] 资产: {sess.agent_telemetry['asset']}",
                f"[2] 词条: {sess.agent_telemetry['dsl']}",
                f"[3] 校验: {sess.agent_telemetry['validator']}",
                f"[4] 仿真: {sess.agent_telemetry['crn']}",
                f"[5] 导演: {sess.agent_telemetry['director']}",
                "网页策划审计台: http://127.0.0.1:8080/studio",
            ]
            ly = py + 58.0
            for idx, ln in enumerate(lines):
                c = unreal.LinearColor(0.50, 0.98, 0.78, 1.0) if idx == 5 else unreal.LinearColor(0.95, 0.91, 0.84, 1.0)
                self._draw_shadow_text(ln, c, px + 26.0, ly, 1.04)
                ly += 28.0
            self._draw_ui_button("audit_500", "UI_Btn_Jade", px + 26.0, py + ph - 58.0, 246.0, 40.0, "一键运行500局CRN审计 [B]", unreal.LinearColor(0.94, 1.0, 0.96, 1.0), 1.06)

        # 5. CRACKLING LIGHTNING ARCS + TRUE BLEND_ADDITIVE ROTATING NANO BANANA VFX BURSTS!
        for bolt in sess.lightning_bolts:
            p0 = self.project(bolt["start"])
            p1 = self.project(bolt["end"])
            segs = 7
            lx, ly = p0.x, p0.y
            for si in range(1, segs + 1):
                t = si / float(segs)
                nx = p0.x + (p1.x - p0.x) * t + (random.uniform(-22, 22) if si < segs else 0.0)
                ny = p0.y + (p1.y - p0.y) * t + (random.uniform(-22, 22) if si < segs else 0.0)
                self.draw_line(lx, ly, nx, ny, bolt["color"], 6.5)
                self.draw_line(lx, ly, nx, ny, unreal.LinearColor(1.0, 1.0, 1.0, 0.95), 2.2)
                lx, ly = nx, ny

        # Phase 12.1: 3D environment now provides true stone lanterns, mountain gate & pine depth — NO 2D screen-blocking overlay!
        t_now = float(sess.elapsed_time)
        is_mist_ch = (sess.wave_idx == 2) and (not sess.tutorial.is_active)
        is_nether_ch = (sess.wave_idx >= 3) and (not sess.tutorial.is_active)

        # Phase 10/12: Chapter Atmospheric Drifting Particles (Mist / Falling Ink-Leaves / Blood-Moon Embers)
        for pi in range(14):
            seed_x = ((pi * 173.0 + t_now * (22.0 if is_mist_ch else 12.0)) % (w + 80.0)) - 40.0
            if is_mist_ch:
                # Deep Mountain Mist: drifting jade-mist wisps & falling autumn ink-leaves!
                py_m = 130.0 + ((pi * 97.0 + t_now * 28.0) % max(200.0, h - 380.0))
                sway = math.sin(t_now * 2.2 + pi) * 18.0
                self.draw_rect(unreal.LinearColor(0.32, 0.78, 0.68, 0.24), seed_x + sway, py_m, 10.0, 5.0)
            elif is_nether_ch:
                # Black Mountain Shrine: rising crimson ash embers!
                py_e = h - 220.0 - ((pi * 83.0 + t_now * 36.0) % max(200.0, h - 320.0))
                self.draw_rect(unreal.LinearColor(1.0, 0.32, 0.16, 0.45), seed_x, py_e, 5.0, 5.0)
            else:
                # Lanruo Temple: warm candle dust motes
                py_d = h - 240.0 - ((pi * 71.0 + t_now * 16.0) % max(200.0, h - 340.0))
                self.draw_rect(unreal.LinearColor(1.0, 0.84, 0.48, 0.26), seed_x, py_d, 4.0, 4.0)

        # Phase 10 legacy geometric line VFX is suppressed when StudioInk 4x VFX (`d2_balance`) is active!
        for sv in ([] if getattr(sess, "d2_balance", False) else sess.slash_vfx):
            sc = self.project(sv["loc"])
            cx, cy = sc.x, sc.y
            prog = 1.0 - max(0.0, sv["life"] / max(0.01, sv["max_life"]))
            alpha = min(1.0, prog * 4.5) * max(0.0, (1.0 - prog) ** 0.75)
            el = sv["elem"]
            if el == "METAL":
                # Cold-Gold Triple Razor Sword-Qi Slashes + White-Gold Cross-Glint!
                c_gold = unreal.LinearColor(0.95, 0.86, 0.56, alpha)
                c_core = unreal.LinearColor(1.0, 0.99, 0.92, alpha)
                span = 115.0 + prog * 85.0
                for off in (-22.0, 0.0, 22.0):
                    self.draw_line(cx - span, cy - span * 0.45 + off, cx + span, cy + span * 0.45 + off, c_gold, 4.8)
                    self.draw_line(cx - span * 0.8, cy - span * 0.35 + off, cx + span * 0.8, cy + span * 0.35 + off, c_core, 1.8)
                vtex = sess.vfx_tex_cache.get("VFX_SlashMetal")
            elif el == "WOOD":
                # Emerald-Jade Curving Vine Tendrils + Ink-Leaf Burst!
                c_vine = unreal.LinearColor(0.24, 0.84, 0.52, alpha)
                for k in range(5):
                    ang = (k * 1.25) + prog * 1.8
                    r0 = 28.0 + prog * 110.0
                    self.draw_line(cx, cy, cx + math.cos(ang) * r0, cy + math.sin(ang) * r0, c_vine, 4.2)
                    self.draw_rect(unreal.LinearColor(0.45, 0.96, 0.65, alpha), cx + math.cos(ang) * r0 - 5.0, cy + math.sin(ang) * r0 - 3.0, 10.0, 6.0)
                vtex = sess.vfx_tex_cache.get("VFX_SlashWoodWater")
            elif el in {"WATER", "FROST"}:
                # Moon-White Concentric Ink-Water Ripples + Frost Crystal Shards!
                c_wat = unreal.LinearColor(0.62, 0.92, 1.0, alpha)
                for rr in (48.0 + prog * 90.0, 26.0 + prog * 62.0):
                    for seg_i in range(18):
                        a0, a1 = 2.0 * math.pi * seg_i / 18.0, 2.0 * math.pi * (seg_i + 1) / 18.0
                        self.draw_line(cx + math.cos(a0) * rr, cy + math.sin(a0) * rr * 0.65, cx + math.cos(a1) * rr, cy + math.sin(a1) * rr * 0.65, c_wat, 2.8)
                vtex = sess.vfx_tex_cache.get("VFX_SlashWoodWater")
            elif el == "FIRE":
                # Vermilion-Cinnabar & Molten-Gold Flame Plume + Rising Cinders!
                c_fire = unreal.LinearColor(0.96, 0.28, 0.14, alpha)
                c_molt = unreal.LinearColor(1.0, 0.74, 0.22, alpha)
                for k in range(6):
                    ang = -math.pi * 0.85 + k * 0.34
                    r_f = 55.0 + prog * 115.0
                    self.draw_line(cx, cy, cx + math.cos(ang) * r_f, cy + math.sin(ang) * r_f, c_fire, 5.2)
                    self.draw_rect(c_molt, cx + math.cos(ang) * (r_f * 1.1) - 4.0, cy + math.sin(ang) * (r_f * 1.1) - 4.0, 8.0, 8.0)
                vtex = sess.vfx_tex_cache.get("VFX_SlashFire")
            elif el == "EARTH":
                # Ochre-Amber Ground Fissure Shockwave + Rock Fragments!
                c_earth = unreal.LinearColor(0.86, 0.66, 0.28, alpha)
                for k in range(6):
                    ang = k * (math.pi / 3.0) + 0.2
                    r_e = 45.0 + prog * 105.0
                    self.draw_line(cx, cy + 20.0, cx + math.cos(ang) * r_e, cy + 20.0 + math.sin(ang) * r_e * 0.55, c_earth, 5.0)
                    self.draw_rect(unreal.LinearColor(0.62, 0.48, 0.26, alpha), cx + math.cos(ang) * r_e - 6.0, cy + 14.0 + math.sin(ang) * r_e * 0.55, 12.0, 10.0)
                vtex = sess.vfx_tex_cache.get("VFX_BaguaShield")
            else:
                vtex = sess.vfx_tex_cache.get("VFX_BaguaShield" if el == "SHIELD" else "VFX_SlashMetal")
            rot_deg = prog * 48.0
            v_sz = 110.0 + prog * 65.0

            if vtex is not None and el != "SHIELD":
                a_sub = alpha * 0.34
                self.draw_texture(
                    vtex, cx - v_sz * 0.5, cy - v_sz * 0.52, v_sz, v_sz,
                    0.0, 0.0, 1.0, 1.0, unreal.LinearColor(a_sub, a_sub, a_sub, a_sub),
                    unreal.BlendMode.BLEND_ADDITIVE, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )

        # Phase 10: Directional Earth Thorns Counterplay VFX (Rock-Armor Gather -> Spiky Counter Thrust!)
        kept_et = []
        for et in getattr(sess, "earth_thorns_vfx", []):
            et["life"] -= 0.016
            if et["life"] > 0.0:
                p_et = 1.0 - (et["life"] / max(0.01, et["max_life"]))
                a_et = max(0.0, 1.0 - p_et)
                s0, s1 = self.project(et["src"]), self.project(et["dst"])
                tx = s0.x + (s1.x - s0.x) * min(1.0, p_et * 1.4)
                ty = s0.y + (s1.y - s0.y) * min(1.0, p_et * 1.4)
                self.draw_line(s0.x, s0.y, tx, ty, unreal.LinearColor(0.92, 0.72, 0.30, a_et), 6.0)
                self.draw_rect(unreal.LinearColor(1.0, 0.86, 0.44, a_et), tx - 10.0, ty - 10.0, 20.0, 20.0)
                kept_et.append(et)
        if hasattr(sess, "earth_thorns_vfx"):
            sess.earth_thorns_vfx = kept_et

        # Phase 4D Visual Polish: Persistent Hero Bagua Shield Halo + Mirror Ward Ring + Blood-Moon Vignette!
        if sess.boss_blood_moon_active and sess.phase in {"PLAYER_TURN", "ENEMY_TURN"}:
            bm_a = 0.08 + 0.04 * math.sin(sess.elapsed_time * 3.0)
            self.draw_rect(unreal.LinearColor(0.55, 0.04, 0.06, bm_a), 0.0, 80.0, w, h - 80.0)
        use_p13_clean = getattr(sess, "p13_stage", None) is not None and getattr(sess.p13_stage, "has_fox_rig", False)
        if (not use_p13_clean) and sess.hero_shield > 0 and sess.phase in {"PLAYER_TURN", "ENEMY_TURN"}:
            # Phase 12.1: Subtle golden ground Bagua aura ring at Hero's feet (NEVER blocks Hero body or face!)
            fsc = self.project(unreal.Vector(sess.hero_base_loc.x, sess.hero_base_loc.y, sess.hero_base_loc.z + 6.0))
            srad = 72.0 + 4.0 * math.sin(sess.elapsed_time * 3.8)
            scol = unreal.LinearColor(0.92, 0.78, 0.36, 0.65)
            for si in range(8):
                a0 = math.tau * si / 8.0 + sess.elapsed_time * 0.45
                a1 = math.tau * (si + 1) / 8.0 + sess.elapsed_time * 0.45
                self.draw_line(
                    fsc.x + math.cos(a0) * srad, fsc.y + math.sin(a0) * srad * 0.34,
                    fsc.x + math.cos(a1) * srad, fsc.y + math.sin(a1) * srad * 0.34,
                    scol, 3.0,
                )
        for enm in sess.enemies:
            if enm["hp"] > 0 and enm.get("mirror_ward"):
                msc = self.project(unreal.Vector(enm["base_pos"].x, enm["base_pos"].y, enm["base_pos"].z + 20.0))
                mrad = 92.0 + 6.0 * math.sin(sess.elapsed_time * 5.0)
                mcol = unreal.LinearColor(0.55, 0.96, 1.0, 0.85)
                for si in range(16):
                    a0, a1 = math.tau * si / 16, math.tau * (si + 1) / 16
                    self.draw_line(
                        msc.x + math.cos(a0) * mrad, msc.y + math.sin(a0) * mrad * 0.72,
                        msc.x + math.cos(a1) * mrad, msc.y + math.sin(a1) * mrad * 0.72,
                        mcol, 3.2,
                    )

        # Multi-layered expanding elemental shockwave rings (suppressed in Phase 13 where painterly 2.5D ink-brush VFX handles impact!)
        for rg in ([] if use_p13_clean else sess.vfx_rings):
            sc_r = self.project(rg["loc"])
            prog = 1.0 - max(0.0, rg["life"] / max(0.01, rg["max_life"]))
            rad = 24.0 + rg["max_radius"] * (1.0 - (1.0 - prog) ** 2)
            a_r = max(0.0, 1.0 - prog)
            c = rg["color"]
            rc = unreal.LinearColor(c.r, c.g, c.b, a_r * 0.92)
            wc = unreal.LinearColor(1.0, 0.98, 0.90, a_r * 0.75)
            segs = 20
            for si in range(segs):
                a0 = math.tau * si / segs
                a1 = math.tau * (si + 1) / segs
                x0, y0 = sc_r.x + math.cos(a0) * rad, sc_r.y + math.sin(a0) * rad * 0.65
                x1, y1 = sc_r.x + math.cos(a1) * rad, sc_r.y + math.sin(a1) * rad * 0.65
                self.draw_line(x0, y0, x1, y1, rc, rg["thickness"])
                self.draw_line(x0, y0, x1, y1, wc, max(1.5, rg["thickness"] * 0.4))

        for sp in sess.vfx_sparks:
            sc_s = self.project(sp["loc"])
            a_s = max(0.0, min(1.0, sp["life"] / max(0.01, sp["max_life"])))
            c = sp["color"]
            sz = sp["size"] * (0.4 + 0.6 * a_s)
            sx_p, sy_p = sc_s.x + sp["ox"], sc_s.y + sp["oy"]
            self.draw_rect(unreal.LinearColor(c.r, c.g, c.b, a_s * 0.92), sx_p - sz * 0.5, sy_p - sz * 0.5, sz, sz)
            self.draw_rect(unreal.LinearColor(1.0, 0.98, 0.88, a_s * 0.85), sx_p - sz * 0.25, sy_p - sz * 0.25, sz * 0.5, sz * 0.5)

        if getattr(sess, "d2_balance", False):
            self._draw_d2_ink(sess)
            if getattr(sess, "d2_guide_step", 3) < 3 and sess.phase == "PLAYER_TURN":
                self.draw_rect(unreal.LinearColor(.025,.018,.012,.55),0,0,w,h)

        # 5A. PHASE 4B T0-T5 TUTORIAL BANNER / FUSION MODE BANNER / WAVE UNLOCK / TAUNT
        if sess.fusion_mode:
            fw = min(w - 80.0, 800.0)
            fx = (w - fw) * 0.5
            self._draw_ui_tex("UI_Frame_Tutorial", fx, 126.0, fw, 76.0, unreal.LinearColor(0.95, 0.75, 1.0, 1.0))
            step_lbl = "已选中第 1 张牌，请点击第 2 张手牌完成融合！" if sess.fusion_first_idx is not None else "请依次点击下方任意 2 张手牌，将其熔炼为 1 张强力五行神卡！"
            self._draw_shadow_text("【双卡熔炼模式已开启 · 按 [C] 或 [Esc] 取消】", unreal.LinearColor(1.0, 0.84, 1.0, 1.0), fx + 26.0, 136.0, 1.18)
            self._draw_shadow_text(step_lbl, unreal.LinearColor(0.98, 0.96, 0.90, 1.0), fx + 26.0, 168.0, 1.04)
        elif sess.tutorial.is_active:
            t_head, t_body = sess.tutorial.get_prompt_banner()
            if sess.phase == "DEFEAT":
                t_head = "【新手试炼失败 · 随时可重来】"
                t_body = "本关试炼未通过，点击右下角【重试本关 [R]】或右上角【跳过教程 [F8]】。"
            tw = min(w - 60.0, 740.0)
            tx = max(18.0, (w - tw) * 0.5)
            ty = 126.0
            self._draw_ui_tex("UI_Frame_Tutorial", tx, ty, tw, 76.0)
            self._draw_shadow_text(t_head, unreal.LinearColor(1.0, 0.88, 0.36, 1.0), tx + 26.0, ty + 10.0, 1.18)
            self._draw_shadow_text(t_body, unreal.LinearColor(0.98, 0.95, 0.88, 1.0), tx + 26.0, ty + 42.0, 1.02)
        elif sess.demon_taunt_timer > 0.0 and sess.demon_taunt_text:
            tw = min(w * 0.44, max(360.0, len(sess.demon_taunt_text) * 16.0 + 52.0))
            self._draw_ui_tex("UI_Frame_Tutorial", 18.0, 126.0, tw, 56.0, unreal.LinearColor(1.0, 0.80, 0.78, 0.94))
            self._draw_shadow_text(sess.demon_taunt_text, unreal.LinearColor(1.0, 0.88, 0.62, 1.0), 36.0, 142.0, 1.12)
        elif sess.wave_unlock_timer > 0.0 and sess.wave_unlock_hint and sess.banner_active is None:
            from aegis_tools.rift_game.presentation import fit_lines
            uw = min(w * 0.42, round(590.0 * s))
            h_sc = max(0.92, 1.04 * s)
            q_sc = max(0.86, 0.96 * s)
            u_lines = fit_lines(sess.wave_unlock_hint, uw - 56.0 * s, h_sc, glyph_width=19.5, max_lines=2)
            q_lines = fit_lines(f"《聊斋》· {sess.wave_quote}", uw - 56.0 * s, q_sc, glyph_width=19.0, max_lines=1) if sess.wave_quote else []
            uh = round((22.0 + len(u_lines) * 24.0 + len(q_lines) * 22.0) * s)
            uy = top_h + round(48.0 * s)
            self._draw_ui_tex("T_UI_Tooltip_Scroll", 16.0 * s, uy, uw, uh, unreal.LinearColor(1.0, 1.0, 1.0, 0.94))
            cy_u = uy + 10.0 * s
            for ul in u_lines:
                self._draw_shadow_text(ul, gold_hi, 42.0 * s, cy_u, h_sc)
                cy_u += 23.0 * s
            for ql in q_lines:
                self._draw_shadow_text(ql, unreal.LinearColor(0.90, 0.86, 0.76, 1.0), 42.0 * s, cy_u, q_sc)
                cy_u += 21.0 * s
        elif sess.wave_quote_timer > 0.0 and sess.wave_quote and sess.banner_active is None:
            qw = min(w * 0.40, round(520.0 * s))
            uy = top_h + round(48.0 * s)
            self._draw_ui_tex("T_UI_Tooltip_Scroll", 16.0 * s, uy, qw, round(46.0 * s), unreal.LinearColor(1.0, 1.0, 1.0, 0.92))
            self._draw_shadow_text(f"《聊斋》· {sess.wave_quote[:28]}", unreal.LinearColor(0.96, 0.90, 0.74, 1.0), 42.0 * s, uy + 12.0 * s, max(0.90, 1.02 * s))

        # 5A-2. PHASE D5-OVERNIGHT: ANCIENT SWORD VERTICAL STELE TOTEM HUD (「剑胚四相」古剑竖碑图腾)!
        sf_hud = getattr(sess, "sword_forge", None)
        if sf_hud is not None and sess.phase in {"PLAYER_TURN", "ENEMY_TURN", "END_RESOLVE"} and not sess.tutorial.is_active:
            sf_mod = getattr(self, "_sf_mod", None)
            if sf_mod is None:
                from apps.liaozhai_combat_kernel import sword_forge as sf_mod
                self._sf_mod = sf_mod
            SWORD_SLOTS = sf_mod.SWORD_SLOTS
            SWORD_SLOT_ZH = sf_mod.SWORD_SLOT_ZH
            SPIRIT_SHORT_ZH = sf_mod.SPIRIT_SHORT_ZH
            get_slot_effect_info = sf_mod.get_slot_effect_info
            sf_x = round(14.0 * s)
            sf_y = max(round(h * 0.218), top_h + round(106.0 * s))
            sf_w = round(246.0 * s)
            row_h = round(38.0 * s)
            hdr_h = round(34.0 * s)
            bar_sec_h = round(42.0 * s)
            sf_h = hdr_h + 4 * row_h + bar_sec_h + round(18.0 * s)
            intent_pct = int(sf_hud.sword_intent)
            ult_ready_sf = sf_hud.is_ultimate_ready()
            totem_tint = (
                unreal.LinearColor(1.08 + 0.08 * math.sin(sess.elapsed_time * 5.0), 1.04, 0.90, 0.98)
                if ult_ready_sf else unreal.LinearColor(1.0, 1.0, 1.0, 0.96)
            )
            self._draw_ui_tex("T_UI_SwordTotem_Backdrop", sf_x, sf_y, sf_w, sf_h, totem_tint)
            self._draw_shadow_text("剑胚四相", gold_hi, sf_x + 22.0 * s, sf_y + 9.0 * s, max(0.98, 1.14 * s))
            self._draw_shadow_text(f"剑意 {intent_pct}%", gold_hi if ult_ready_sf else jade_hi, sf_x + sf_w - 98.0 * s, sf_y + 10.0 * s, max(0.88, 1.02 * s))

            elem_rgb = {
                "METAL": (0.86, 0.73, 0.32, 0.96),
                "WOOD": (0.30, 0.62, 0.42, 0.96),
                "WATER": (0.24, 0.66, 0.64, 0.96),
                "FIRE": (0.82, 0.32, 0.20, 0.96),
                "EARTH": (0.74, 0.54, 0.28, 0.96),
            }
            sess.sword_slot_rects = {}
            for si_s, slot_k in enumerate(SWORD_SLOTS):
                ry_s = sf_y + hdr_h + round(4.0 * s) + si_s * row_h
                rx_s = sf_x + 16.0 * s
                rw_s = sf_w - 32.0 * s
                rh_s = row_h - 4.0 * s
                sess.sword_slot_rects[slot_k] = (rx_s, ry_s, rw_s, rh_s)
                sp_el = sf_hud.slots.get(slot_k)
                locked_req = sf_hud.locked_slots.get(slot_k)
                is_locked = locked_req is not None
                is_hov_sl = (sess.hovered_sword_slot == slot_k)
                if is_locked:
                    self._draw_ui_tex("T_UI_SwordSlot_LockedSeal", rx_s, ry_s, rw_s, rh_s)
                else:
                    sl_tint = unreal.LinearColor(1.14, 1.08, 0.94, 1.0) if is_hov_sl else unreal.LinearColor(1.0, 1.0, 1.0, 0.96)
                    self._draw_ui_tex("T_UI_SwordSlot_Socket", rx_s, ry_s, rw_s, rh_s, sl_tint)
                # Slot label (剑锋/剑格/剑脊/剑穗)
                self._draw_shadow_text(SWORD_SLOT_ZH[slot_k], unreal.LinearColor(1.0, 0.56, 0.48, 1.0) if is_locked else gold_hi, rx_s + 10.0 * s, ry_s + max(2.0, (rh_s - 17.0 * s) * 0.5), max(0.84, 0.98 * s))
                # Jade medallion seal on the central sword spine
                badge_sz = round(23.0 * s)
                bx_e = rx_s + 56.0 * s
                by_e = ry_s + (rh_s - badge_sz) * 0.5
                keycap_tex = sess.ui_tex_cache.get("T_UI_Keycap_BronzeSeal")
                if keycap_tex is not None:
                    ec = elem_rgb.get(sp_el, (0.45, 0.48, 0.52, 0.85)) if sp_el else (0.45, 0.48, 0.52, 0.72)
                    self.draw_texture(
                        keycap_tex, bx_e, by_e, badge_sz, badge_sz, 0.0, 0.0, 1.0, 1.0,
                        unreal.LinearColor(ec[0] * 1.15, ec[1] * 1.15, ec[2] * 1.15, 0.96),
                        unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                    )
                else:
                    self.draw_rect(unreal.LinearColor(*elem_rgb.get(sp_el, (0.3, 0.3, 0.3, 0.9))), bx_e, by_e, badge_sz, badge_sz)
                self._center_text(SPIRIT_SHORT_ZH[sp_el] if sp_el else "空", ivory if sp_el else unreal.LinearColor(0.60, 0.58, 0.54, 0.88), bx_e, by_e + 1.5, badge_sz, max(0.80, 0.92 * s))
                if is_locked:
                    req_ch = SPIRIT_SHORT_ZH.get(locked_req, "木")
                    seal_txt = f"已封 · 需{req_ch}"
                    pill_x = bx_e + badge_sz + 6.0 * s
                    pill_w = max(40.0 * s, rw_s - (bx_e - rx_s + badge_sz + 14.0 * s))
                    pill_y = ry_s + 5.0 * s
                    pill_h = rh_s - 10.0 * s
                    # Right-side clean cinnabar mini-seal pill with crisp dark interior & >=8px padding (ZERO lines crossing glyphs!)
                    self.draw_rect(unreal.LinearColor(0.72, 0.22, 0.16, 0.88), pill_x - 1.0, pill_y - 1.0, pill_w + 2.0, pill_h + 2.0)
                    self.draw_rect(unreal.LinearColor(0.11, 0.03, 0.03, 0.94), pill_x, pill_y, pill_w, pill_h)
                    self._center_text(seal_txt, unreal.LinearColor(1.0, 0.84, 0.74, 1.0), pill_x + 4.0 * s, pill_y + max(1.0, (pill_h - 16.0 * s) * 0.5), pill_w - 8.0 * s, max(0.80, 0.90 * s))
                else:
                    eff_lbl = get_slot_effect_info(slot_k, sp_el)["name"]
                    eff_col = ivory if sp_el else unreal.LinearColor(0.64, 0.62, 0.56, 0.88)
                    self._draw_shadow_text(eff_lbl, eff_col, bx_e + badge_sz + 9.0 * s, ry_s + max(2.0, (rh_s - 17.0 * s) * 0.5), max(0.84, 0.95 * s))

            # Sword Intent Gauge: Clean upper label + dedicated slender gilded bar UNDERNEATH text (NEVER smears fill behind glyphs!)
            bar_y_sf = sf_y + hdr_h + 4 * row_h + round(8.0 * s)
            bar_x_sf = sf_x + 16.0 * s
            bar_w_sf = sf_w - 32.0 * s
            bar_h_sf = round(36.0 * s)
            ult_art = sf_hud.get_ultimate_art()
            if ult_ready_sf:
                self._draw_ui_button(
                    "sword_ult", "T_UI_Btn_EndTurn_Seal", bar_x_sf, bar_y_sf, bar_w_sf, bar_h_sf,
                    f"剑诀·{ult_art['name']}", gold_hi, max(0.88, 1.02 * s), pulse_highlight=True, centered=True,
                )
            else:
                self._draw_ui_tex("T_UI_SwordSlot_Socket", bar_x_sf, bar_y_sf, bar_w_sf, bar_h_sf)
                self._center_text(
                    f"蓄势 · {ult_art['name']} {intent_pct}%",
                    ivory,
                    bar_x_sf + 6.0 * s,
                    bar_y_sf + max(2.0, 4.0 * s),
                    bar_w_sf - 12.0 * s,
                    max(0.78, 0.88 * s),
                )
                track_x = bar_x_sf + 12.0 * s
                track_w = bar_w_sf - 24.0 * s
                track_h = max(4.0, round(5.0 * s))
                track_y = bar_y_sf + bar_h_sf - track_h - max(4.0, round(5.0 * s))
                self.draw_rect(unreal.LinearColor(0.08, 0.09, 0.11, 0.95), track_x, track_y, track_w, track_h)
                fill_r = max(0.0, min(1.0, intent_pct / 100.0))
                if fill_r > 0.01:
                    self.draw_rect(unreal.LinearColor(0.88, 0.72, 0.32, 0.96), track_x, track_y, track_w * fill_r, track_h)
                    self.draw_rect(unreal.LinearColor(1.0, 0.92, 0.62, 0.85), track_x, track_y, track_w * fill_r, 1.2)

        # 5A-3. PHASE D5: 2-FRAME HIGH-CONTRAST MONOCHROME INK ULTIMATE FLASH (`T_VFX_Ultimate_InkFlash`)!
        u_ft = float(getattr(sess, "sword_ult_flash_timer", 0.0))
        if u_ft > 0.0:
            sess.sword_ult_flash_timer = max(0.0, u_ft - 0.016)
            u_tex = sess.ui_tex_cache.get("T_VFX_Ultimate_InkFlash")
            if u_tex is not None:
                ua = min(1.0, u_ft / 0.14) * 0.88
                usz = min(w, h) * 0.72
                self.draw_texture(
                    u_tex, (w - usz) * 0.5, (h - usz) * 0.44, usz, usz,
                    0.0, 0.0, 1.0, 1.0, unreal.LinearColor(1.0, 1.0, 1.0, ua),
                    unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )

        # 5B. ENLARGED HIGH-CONTRAST BAGUA WU-XING PENTAGRAM TRACKER (Row 2 Top-Right)
        if (not sess.tutorial.is_active) and sess.is_unlocked("bagua_hud"):
            bg_w = round(322.0 * s)
            bg_h = round(34.0 * s)
            bx_wx = w - bg_w - round(16.0 * s)
            by_wx = top_h + round(8.0 * s)
            self.draw_rect(bronze, bx_wx - 1.5, by_wx - 1.5, bg_w + 3.0, bg_h + 3.0)
            self.draw_rect(unreal.LinearColor(0.055, 0.067, 0.088, 0.90), bx_wx, by_wx, bg_w, bg_h)
            self._draw_shadow_text(f"八卦({len(sess.bagua_chain)}/3)", gold_hi, bx_wx + 12.0 * s, by_wx + max(2.0, (bg_h - 19.0 * s) * 0.5), max(1.00, 1.20 * s))
            lit_set = set(sess.bagua_chain)
            wx_seq = [("WOOD", "木", (0.32, 0.62, 0.42, 1.0)), ("FIRE", "火", (0.84, 0.31, 0.21, 1.0)), ("EARTH", "土", (0.78, 0.58, 0.30, 1.0)), ("METAL", "金", (0.88, 0.74, 0.26, 1.0)), ("WATER", "水", (0.24, 0.68, 0.62, 1.0))]
            nsz_b = round(26.0 * s)
            for wi, (wk, wch, wcol) in enumerate(wx_seq):
                nx = bx_wx + round(128.0 * s) + wi * round(37.0 * s)
                ny = by_wx + (bg_h - nsz_b) * 0.5
                is_lit = wk in lit_set
                self.draw_rect(unreal.LinearColor(*wcol) if is_lit else unreal.LinearColor(0.16, 0.19, 0.23, 0.92), nx, ny, nsz_b, nsz_b)
                self._center_text(wch, ivory if is_lit else unreal.LinearColor(0.80, 0.77, 0.70, 0.95), nx, ny + 1.5, nsz_b, max(0.94, 1.12 * s))

        # Determine currently hovered or selected card for Live Tactical Damage Preview!
        preview_card = None
        if sess.phase == "PLAYER_TURN" and getattr(sess, "d2_guide_step", 3) >= 3:
            p_idx = sess.selected_hand_idx if sess.selected_hand_idx is not None else sess.hovered_card_idx
            if p_idx is not None and 0 <= p_idx < len(sess.hand):
                preview_card = sess.catalog.get(sess.hand[p_idx])

        # 6. PHASE D4.5 BRUSH-FEATHERED ENEMY INK PLAQUES (Enlarged +20% typography + 1.35x Poise Crystals!)
        living_enms = sess._living_enemies()
        primary_slot = sess.hovered_enemy_slot if sess.hovered_enemy_slot is not None else (living_enms[0]["slot"] if living_enms else None)
        alive_order = [e for e in sess.enemies if e["hp"] > 0]
        plaque_rects_audit: dict[str, tuple[float, float, float, float]] = {}
        if alive_order:
            n_al = len(alive_order)
            max_bw = (w * 0.94 - max(0, n_al - 1) * (16.0 * s)) / max(1, n_al)
            bw = min(round(332.0 * s), max_bw)
            bh = round(96.0 * s)
            proj_xs: list[float] = []
            proj_ys: list[float] = []
            p13_st = getattr(sess, "p13_stage", None)
            for enm in alive_order:
                slot_i = int(enm.get("slot", 0))
                act_ref = (p13_st.acts.get(f"P13_ENEMY_{slot_i}") if p13_st is not None else None)
                if act_ref is not None:
                    try:
                        orig, ext = act_ref.get_actor_bounds(False)
                        head_v = unreal.Vector(orig.x, orig.y, orig.z + ext.z + 16.0)
                    except Exception:
                        bp = enm["base_pos"]
                        head_v = unreal.Vector(bp.x, bp.y, bp.z + 185.0)
                else:
                    bp = enm["base_pos"]
                    head_v = unreal.Vector(bp.x, bp.y, bp.z + 185.0)
                sp_e = self.project(head_v)
                px_e = float(sp_e.x) if (0.0 < float(sp_e.x) < w) else (w * (0.58 + 0.18 * len(proj_xs)))
                py_e = float(sp_e.y) if (0.0 < float(sp_e.y) < h) else (top_h + 148.0 * s)
                proj_xs.append(px_e)
                proj_ys.append(py_e)

            plaque_lefts = layout_enemy_plaques(proj_xs, bw, w, min_gap=16.0 * s, margin_ratio=0.025)
            # Clear headroom below top break banner (>=14px gap so break banner NEVER touches enemy names!)
            shared_top_y = max(top_h + round(76.0 * s), min(h * 0.23, min(proj_ys) - bh - 6.0 * s))
            poise_full_tex = sess.ui_tex_cache.get("T_Icon_Poise_Full")
            poise_brk_tex = sess.ui_tex_cache.get("T_Icon_Poise_Broken")
            hp_fill_e = sess.ui_tex_cache.get("T_UI_Bar_HP_Fill")

            for e_ord, enm in enumerate(alive_order):
                px_left = plaque_lefts[e_ord]
                py_top = shared_top_y
                sx = px_left + bw * 0.5
                plaque_rects_audit[f"enemy_{enm['slot']}"] = (px_left, py_top, bw, bh)
                if not hasattr(sess, "_last_enemy_plaque_rects"):
                    sess._last_enemy_plaque_rects = {}
                sess._last_enemy_plaque_rects[int(enm["slot"])] = (px_left, py_top, bw, bh)
                is_hov = (sess.hovered_enemy_slot == enm["slot"])
                tint = unreal.LinearColor(1.08, 1.04, 0.96, 1.0) if (is_hov or sess.selected_hand_idx is not None) else unreal.LinearColor(1.0, 1.0, 1.0, 1.0)

                if enm["slot"] == primary_slot:
                    self.draw_rect(gold_hi, px_left + 18.0 * s, py_top + 2.0, bw - 36.0 * s, 2.5)
                self._draw_ui_tex("T_UI_EnemyPlaque_Scroll", px_left, py_top, bw, bh, tint)

                # Row 1: Enlarged Enemy Name (+20%) + 1.35x Sculpted Poise Diamond Icons
                name_sc = max(1.06, 1.28 * s)
                st_cur = int(enm.get("stagger", 0))
                st_max = max(1, int(enm.get("max_stagger", 2)))
                poise_sz = round(22.0 * s)
                poise_total_w = st_max * (poise_sz + 3.0 * s)
                max_nu = max(10, int((bw - 44.0 * s - poise_total_w) / (9.2 * name_sc)))
                nm_fit = self._wrap_cjk_lines(str(enm["name"]), max_nu)[0]
                self._draw_shadow_text(nm_fit, ivory, px_left + 20.0 * s, py_top + 6.0 * s, name_sc)

                poise_x0 = px_left + bw - 20.0 * s - poise_total_w
                for pi_c in range(st_max):
                    ptex = poise_full_tex if pi_c < st_cur else poise_brk_tex
                    p_ix = poise_x0 + pi_c * (poise_sz + 3.0 * s)
                    p_iy = py_top + 7.0 * s
                    if ptex is not None:
                        self.draw_texture(
                            ptex, p_ix, p_iy, poise_sz, poise_sz, 0.0, 0.0, 1.0, 1.0,
                            unreal.LinearColor(1.0, 1.0, 1.0, 1.0), unreal.BlendMode.BLEND_TRANSLUCENT,
                            1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                        )

                # Row 2: Glossy Sculpted HP Bar with Enlarged (+20%) Centered HP/Shield text
                ratio = max(0.0, min(1.0, enm["hp"] / max(1, enm["max_hp"])))
                disp_r = max(ratio, min(1.0, float(enm.get("display_hp", enm["hp"])) / max(1, enm["max_hp"])))
                bar_x, bar_y, bar_w, bar_h = px_left + 20.0 * s, py_top + 34.0 * s, bw - 40.0 * s, round(24.0 * s)
                self.draw_rect(unreal.LinearColor(0.11, 0.04, 0.04, 0.94), bar_x, bar_y, bar_w, bar_h)
                if disp_r > ratio + 0.004:
                    self.draw_rect(unreal.LinearColor(0.90, 0.74, 0.36, 0.92), bar_x, bar_y, bar_w * disp_r, bar_h)
                if hp_fill_e is not None and ratio > 0.001:
                    self.draw_texture(
                        hp_fill_e, bar_x, bar_y, bar_w * ratio, bar_h,
                        0.0, 0.0, ratio, 1.0, unreal.LinearColor(1.0, 1.0, 1.0, 1.0),
                        unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                    )
                else:
                    self.draw_rect(unreal.LinearColor(0.78, 0.29, 0.19, 0.98), bar_x, bar_y, bar_w * ratio, bar_h)

                if preview_card and enm["slot"] == primary_slot:
                    pv = sess.preview_card_on_enemy(preview_card, enm)
                    loss = min(ratio, float(pv.get("est_dmg", 0)) / max(1, enm["max_hp"]))
                    if loss > 0:
                        self.draw_rect(unreal.LinearColor(1.0, 0.82, 0.36, 0.78 + 0.20 * math.sin(sess.elapsed_time * 6)),
                                       bar_x + bar_w * (ratio - loss), bar_y, bar_w * loss, bar_h)
                sh_txt = f"  盾 {enm['shield']}" if enm["shield"] > 0 else ""
                hp_lbl = f"{enm['hp']} / {enm['max_hp']}{sh_txt}"
                hp_sc_e = max(0.98, 1.16 * s)
                self._center_text(hp_lbl, ivory, bar_x, bar_y + max(1.0, (bar_h - 17.0 * hp_sc_e * 0.84) * 0.5), bar_w, hp_sc_e)

                # Row 3: Enlarged (+20%) Bright Intent (left) + Element/Weakness (right)
                tags = " ".join(f"[{STATUS_ZH.get(st_k, st_k)}]" for st_k in enm["statuses"])
                if int(enm.get("burn_stacks", 0)) > 0:
                    tags = f"[灼烧:{enm['burn_stacks']}] " + tags
                if enm.get("mirror_ward"):
                    tags = "[镜反] " + tags
                eff_atk = max(4, int(round(enm["intent_val"] * 0.7))) if ("FROST" in enm["statuses"] and enm["intent_type"] not in {"GUARD", "STUNNED", "MIRROR_WARD"}) else enm["intent_val"]
                if enm.get("broken"):
                    icol, itxt = gold_hi, "已破防 · 眩晕 ×1.5"
                elif enm["intent_type"] == "GUARD":
                    icol, itxt = jade_hi, f"举盾 +{enm['intent_val']} {tags}"
                elif enm["intent_type"] == "FOX_FIRE":
                    icol, itxt = jade_hi, f"狐火 {eff_atk} {tags}"
                elif enm["intent_type"] == "CURSE_PAPER":
                    icol, itxt = unreal.LinearColor(0.90, 0.74, 0.94, 1.0), f"冥纸 {eff_atk} {tags}"
                else:
                    icol, itxt = unreal.LinearColor(1.0, 0.58, 0.44, 1.0), f"{INTENT_ZH.get(enm['intent_type'], enm['intent_type'])} {eff_atk} {tags}"

                self_el_zh = ELEM_ZH.get(enm.get("element", "WOOD"), "木")
                weak_zh = ELEM_ZH.get(enm.get("weakness", "METAL"), "金")
                weak_short = f"{self_el_zh}系·怕{weak_zh}"
                int_sc = max(0.94, 1.08 * s)
                max_iu = max(14, int((bw - 122.0 * s) / (8.8 * int_sc)))
                itxt_fit = self._sanitize_hud_line(self._wrap_cjk_lines(itxt.strip(), max_iu)[0])
                self._draw_shadow_text(itxt_fit, icol, px_left + 18.0 * s, py_top + 62.0 * s, int_sc)
                self._draw_shadow_text(weak_short, gold_hi, px_left + bw - 104.0 * s, py_top + 62.0 * s, int_sc)

                # Live Tactical Hover Damage Preview Pill cleanly below plaque
                p_idx_now = sess.selected_hand_idx if sess.selected_hand_idx is not None else (sess.dragging_card_idx if sess.dragging_card_idx is not None else sess.hovered_card_idx)
                if preview_card and (int(preview_card.get("damage", 0)) > 0 or preview_card.get("apply_status") in {"SHIELD_SLAM", "DOUBLE_BURN"}):
                    applies = (preview_card.get("target") == "ALL_ENEMIES") or (enm["slot"] == primary_slot)
                    if applies:
                        pv = sess.preview_card_on_enemy(preview_card, enm, hand_idx=p_idx_now)
                        if pv["est_dmg"] > 0:
                            mult = pv.get("preview_mult", 1.0)
                            base_dmg = pv.get("preview_base", preview_card.get("damage", 0))
                            tag = pv.get("tag", "")
                            pv_txt = f"预计 {pv['est_dmg']} 伤 ({base_dmg}×{mult:.2f})"
                            if tag:
                                pv_txt += f" · {tag}"
                            pv_sc = max(0.88, 1.02 * s)
                            pw_box = min(w * 0.42, max(bw * 0.85, len(pv_txt) * 13.5 * s + 26.0 * s))
                            pv_x = min(w * 0.975 - pw_box, max(w * 0.025, sx - pw_box * 0.5))
                            pv_y = py_top + bh + 6.0 * s
                            self._draw_ui_tex("T_UI_Btn_Lacquer_Hover" if pv["is_synergy"] else "T_UI_Btn_EndTurn_Seal", pv_x, pv_y, pw_box, round(32.0 * s))
                            self._center_text(pv_txt, ivory, pv_x, pv_y + max(3.0, (32.0 * s - 17.0 * pv_sc * 0.85) * 0.5), pw_box, pv_sc)
            self._layout_audit("enemy_plaques", plaque_rects_audit, w, h)

        # 8. ELASTIC POP-IN PHYSICS-ARC FLOATING DAMAGE NUMBERS!
        from aegis_tools.rift_game.presentation import float_label_layout
        float_occupied = []
        for ft in sess.floating_texts:
            scr = self.project(ft["loc"])
            age = max(0.0, ft["max_life"] - ft["life"])
            pop_sc = (1.42 - 0.42 * min(1.0, age / 0.14)) if age < 0.14 else 1.0
            fade_a = min(1.0, ft["life"] / 0.35)
            c = ft["color"]
            if getattr(sess, "d2_balance", False):
                placement = float_label_layout(ft["text"], ft["scale"], scr.x, scr.y, w, h, float_occupied)
                if placement is None:
                    continue
                fx, fy, fs = placement
                self._draw_shadow_text(ft["text"], unreal.LinearColor(c.r, c.g, c.b, c.a * fade_a), fx, fy, fs)
            else:
                self._draw_shadow_text(ft["text"], unreal.LinearColor(c.r, c.g, c.b, c.a * fade_a), scr.x - 65.0, scr.y, ft["scale"] * pop_sc)

        # 9. PHASE D3 COMMERCIAL-INDIE RESPONSIVE HAND CARDS (27.5% viewport height, adaptive 4-8 card fan!)
        sess.hand_rects = []
        n_hand = len(sess.hand)
        tut_idx = (
            sess.tutorial.get_highlighted_card_index(sess.hand, sess.catalog, sess.enemies)
            if sess.tutorial.is_active
            else sess.get_tutorial_target_card_idx()
        )
        if getattr(sess, "d2_guide_step", 3) == 0:
            weaknesses = {e.get("weakness") for e in sess._living_enemies()}
            tut_idx = next((i for i, cid in enumerate(sess.hand)
                            if sess.catalog[cid].get("element") in weaknesses
                            and int(sess.catalog[cid].get("damage", 0)) > 0), None)
        if n_hand > 0 and sess.phase in {"PLAYER_TURN", "ENEMY_TURN"}:
            guide_active = getattr(sess, "d2_guide_step", 3) < 3
            eff_lerps = [0.0] * n_hand if guide_active else [
                sess.card_hover_lerp[i] if i < len(sess.card_hover_lerp) else 0.0 for i in range(n_hand)
            ]
            hl_key = (
                n_hand, size_x, size_y,
                None if guide_active else sess.hovered_card_idx,
                None if guide_active else sess.selected_hand_idx,
                tuple(round(v, 3) for v in eff_lerps),
            )
            if getattr(self, "_hl_cache_key", None) == hl_key:
                cards_geom = self._hl_cache_val
            else:
                cards_geom = layout_hand_cards(
                    n_hand, w, h,
                    hover_idx=None if guide_active else sess.hovered_card_idx,
                    selected_idx=None if guide_active else sess.selected_hand_idx,
                    hover_lerps=eff_lerps,
                    side_reserve_ratio=0.25,
                )
                self._hl_cache_key = hl_key
                self._hl_cache_val = cards_geom
            base_y = min(g["y"] for g in cards_geom)

            order = [i for i in range(n_hand) if i != sess.hovered_card_idx and i != sess.selected_hand_idx]
            for sp in [sess.selected_hand_idx, sess.hovered_card_idx]:
                if sp is not None and 0 <= sp < n_hand and sp not in order:
                    order.append(sp)

            rects: dict[int, tuple[float, float, float, float]] = {}
            for i in range(n_hand):
                g = cards_geom[i]
                draw_p = sess.card_draw_anim[i] if i < len(sess.card_draw_anim) else 1.0
                draw_ease = 1.0 - (1.0 - draw_p) ** 3
                x = g["x"] * draw_ease + 40.0 * (1.0 - draw_ease)
                y = g["y"] * draw_ease + (h + 40.0) * (1.0 - draw_ease)
                rects[i] = (x, y, g["w"], g["h"])
            sess.hand_rects = [rects[i] for i in range(n_hand)]

            for i in order:
                cid = sess.hand[i]
                card_def = sess.catalog[cid]
                tex = sess.card_tex_cache.get(cid) or sess.card_tex_cache.get(cid.rstrip("+"))
                x, y, dw, dh = rects[i]
                is_dragging_me = (sess.dragging_card_idx == i and sess.drag_moved)
                if is_dragging_me:
                    try:
                        dmx, dmy = sess.pc.get_mouse_position()
                        x, y = dmx - dw * 0.5, dmy - dh * 0.42
                    except Exception:
                        pass
                sc = dw / 512.0
                is_hov = (i == sess.hovered_card_idx) and not guide_active
                is_sel = (i == sess.selected_hand_idx) or (sess.fusion_mode and i == sess.fusion_first_idx) or is_dragging_me
                is_tut = (i == tut_idx)
                is_retained = bool(card_def.get("retain")) or (sess.manual_retain_idx == i)
                ov_elem = sess.card_elem_overrides.get(i)
                can_afford = int(card_def["cost"]) <= sess.energy

                syn_tag = ""
                if can_afford and living_enms and (int(card_def.get("damage", 0)) > 0 or card_def.get("apply_status") in {"SHIELD_SLAM", "DOUBLE_BURN"}):
                    for le in living_enms:
                        pv = sess.preview_card_on_enemy(card_def, le, hand_idx=i)
                        if pv["tag"]:
                            syn_tag = pv["tag"]
                            break

                if is_sel or is_hov or sess.fusion_mode or is_tut:
                    pulse_a = 0.55 + 0.30 * math.sin(sess.elapsed_time * 6.5) if is_tut else 0.78
                    gc = unreal.LinearColor(0.88, 0.74, 0.28, pulse_a)
                    self.draw_rect(gc, x - 3.0, y - 3.0, dw + 6.0, dh + 6.0)
                # Phase D5.2: Unified single-source 4x StudioInk card renderer shared across Hand, Reward, Shop & Deck!
                self.draw_studio_card(
                    card_def, x, y, dw, dh,
                    cid=cid,
                    is_upgraded=cid.endswith("+"),
                    override_element=ov_elem,
                    can_afford=can_afford,
                    card_tex=tex,
                    is_hovered=False,
                    badge_num=i + 1,
                    s=s,
                )
                hk_sz = round(21.0 * s)
                if cid.endswith("+"):
                    self._draw_ui_tex("T_UI_Btn_Lacquer_Hover", x + dw * 0.06 + hk_sz + 4.0, y + dh - 26.0 * s - dh * 0.04, 52.0 * s, 22.0 * s)
                    self._center_text("精炼+", ivory, x + dw * 0.06 + hk_sz + 4.0, y + dh - 25.0 * s - dh * 0.04, 52.0 * s, max(0.76, 0.88 * s))
                if is_retained:
                    self._draw_ui_tex("T_UI_Btn_Lacquer_Idle", x + dw * 0.94 - 48.0 * s, y + dh - 26.0 * s - dh * 0.04, 48.0 * s, 22.0 * s)
                    self._center_text("保留", jade_hi, x + dw * 0.94 - 48.0 * s, y + dh - 25.0 * s - dh * 0.04, 48.0 * s, max(0.76, 0.88 * s))
                if ov_elem:
                    self._draw_ui_tex("T_UI_Btn_Lacquer_Hover", x + dw * 0.5 - 32.0 * s, y - 20.0 * s, 64.0 * s, 22.0 * s)
                    self._center_text(f"转{ELEM_ZH.get(ov_elem, '')}行", ivory, x + dw * 0.5 - 32.0 * s, y - 19.0 * s, 64.0 * s, max(0.78, 0.90 * s))

                if sess.entangled_card_idx == i:
                    self._draw_ui_tex("T_UI_Btn_EndTurn_Seal", x + dw * 0.5 - 62.0 * s, y - 28.0 * s, 124.0 * s, 26.0 * s)
                    self._center_text("藤蔓缠绕(+1费)", ivory, x + dw * 0.5 - 62.0 * s, y - 25.0 * s, 124.0 * s, max(0.80, 0.92 * s))

            # 9A-2. SCULPTED XUAN-PAPER SCROLL HOVER CARD TOOLTIP (mutually exclusive with sword-slot tooltip so two scrolls NEVER overlap!)
            sword_tip_active = bool(getattr(sess, "hovered_sword_slot", None) or getattr(sess, "pinned_sword_slot", None))
            if preview_card is not None and (not sword_tip_active) and (not getattr(sess, "d2_balance", False) or getattr(sess, "d2_guide_step", 3) >= 3) and (not sess.bag_view_open) and (not sess.map_preview_open) and (sess.fusion_preview_pair is None):
                ins_w = min(w * 0.38, round(576.0 * s))
                elem_zh = ELEM_ZH.get(str(preview_card.get("element", "FIRE")), "火")
                c_hdr = (
                    f"【{preview_card.get('name_zh', '')}】  {elem_zh}行 · "
                    f"费 {preview_card.get('cost', 0)}  攻 {preview_card.get('damage', 0)}  盾 {preview_card.get('shield', 0)}"
                )
                from aegis_tools.rift_game.presentation import display_card_description, fit_lines
                desc = display_card_description(preview_card).replace("\n", " ")
                desc_sc_t = max(1.10, 1.28 * s)
                c_desc_lines = fit_lines(desc, ins_w - 64.0 * s, desc_sc_t, glyph_width=20.0, max_lines=3)
                line_gap_t = round(33.0 * s)
                ins_h = round(68.0 * s + len(c_desc_lines) * line_gap_t)
                ins_x, ins_y = round(w * 0.028), round(h * 0.20)
                self._draw_ui_tex("T_UI_Tooltip_Scroll", ins_x, ins_y, ins_w, ins_h)
                self._draw_shadow_text(c_hdr, gold_hi, ins_x + 30.0 * s, ins_y + 16.0 * s, max(1.16, 1.38 * s))
                ty = ins_y + 56.0 * s
                for dln in c_desc_lines:
                    self._draw_shadow_text(dln, ivory, ins_x + 30.0 * s, ty, desc_sc_t)
                    ty += line_gap_t

        # 9B. CAST CARD FLY-OUT GHOST ANIMATION!
        if sess.cast_card_anim is not None:
            ca = sess.cast_card_anim
            cp = min(1.0, ca["t"] / max(0.01, ca["duration"]))
            ce = 1.0 - (1.0 - cp) ** 3
            ctex = sess.card_tex_cache.get(ca["cid"])
            if ctex is not None:
                gx = ca["x"] + (w * 0.5 - ca["w"] * 0.35 - ca["x"]) * ce
                gy = ca["y"] + (h * 0.38 - ca["y"]) * ce
                gsc = 1.0 - cp * 0.45
                ga = max(0.0, 1.0 - cp)
                self.draw_texture(
                    ctex, gx, gy, ca["w"] * gsc, ca["h"] * gsc, 0.0, 0.0, 1.0, 1.0,
                    unreal.LinearColor(1.0, 0.96, 0.86, ga), unreal.BlendMode.BLEND_TRANSLUCENT,
                    1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )

        # 10A. PU SONGLING《聊斋志异》3-CHOICE NARRATIVE EVENT SCROLL OVERLAY!
        sess.event_option_rects = []
        if sess.phase == "EVENT_CHOICE" and sess.current_event:
            evt = sess.current_event
            self.draw_rect(unreal.LinearColor(0.03, 0.02, 0.02, 0.82), 0.0, 80.0, w, h - 80.0)
            pw_e = min(w - 100.0, 820.0)
            px_e = (w - pw_e) * 0.5
            py_e = max(112.0, (h - 520.0) * 0.42)
            self._draw_ui_tex("UI_Frame_Panel", px_e, py_e, pw_e, 148.0)
            self._draw_shadow_text(evt["title"], unreal.LinearColor(1.0, 0.88, 0.42, 1.0), px_e + 36.0, py_e + 26.0, 1.48)
            self._draw_shadow_text(evt["lore"], unreal.LinearColor(0.96, 0.92, 0.84, 1.0), px_e + 36.0, py_e + 76.0, 1.14)

            oy = py_e + 166.0
            for oi, opt in enumerate(evt.get("options", [])):
                is_hov = (sess.hovered_event_idx == oi)
                oh = 88.0
                sess.event_option_rects.append((px_e + 14.0, oy, pw_e - 28.0, oh))
                t_key = {
                    "JADE": "UI_Btn_Jade",
                    "GOLD": "UI_Btn_Gold",
                    "CRIMSON": "UI_Btn_Crimson",
                    "PURPLE": "UI_Btn_Purple",
                }.get(opt.get("tint", "GOLD"), "UI_Btn_Gold")
                if is_hov:
                    self.draw_rect(unreal.LinearColor(1.0, 0.90, 0.36, 0.96), px_e + 10.0, oy - 4.0, pw_e - 20.0, oh + 8.0)
                self._draw_ui_tex(t_key, px_e + 14.0, oy, pw_e - 28.0, oh)
                self._draw_shadow_text(f"【抉择 {oi+1}】{opt['label']}", unreal.LinearColor(1.0, 0.98, 0.86, 1.0), px_e + 38.0, oy + 16.0, 1.28)
                self._draw_shadow_text(opt["effect_desc"], unreal.LinearColor(0.88, 0.98, 0.90, 1.0), px_e + 38.0, oy + 50.0, 1.08)
                oy += oh + 14.0

        # 10. PHASE D5.2: POST-WAVE 3-CARD REWARD PICKER (Unified `draw_studio_card` + Song Scroll Header + Sword Synergy Tip!)
        sess.reward_rects = []
        sess._last_reward_render_audit = []
        if sess.phase == "REWARD" and sess.reward_choices:
            from aegis_tools.rift_game.presentation import display_card_description, fit_lines, layout_reward_cards
            self.draw_rect(unreal.LinearColor(0.025, 0.028, 0.036, 0.80), 0.0, top_h, w, h - top_h)

            # Top sculpted Song-dynasty scroll header
            hdr_w = min(w * 0.62, round(780.0 * s))
            hdr_h = round(84.0 * s)
            hdr_x = (w - hdr_w) * 0.5
            hdr_y = top_h + round(14.0 * s)
            self._draw_ui_tex("T_UI_Tooltip_Scroll", hdr_x, hdr_y, hdr_w, hdr_h)
            self._center_text("斩妖得法 · 择一入卷", gold_hi, hdr_x + 28.0 * s, hdr_y + 12.0 * s, hdr_w - 56.0 * s, max(1.24, 1.52 * s))
            sub_rew = f"当前牌库 {len(sess.master_deck)} 张 · 点击卡牌或按 [1]/[2]/[3] 入卷 · 悬停可察五行剑胚联动"
            self._center_text(sub_rew, ivory, hdr_x + 28.0 * s, hdr_y + 48.0 * s, hdr_w - 56.0 * s, max(0.86, 1.02 * s))

            vis_choices = list(sess.reward_choices[:3])
            eff_hov_ri = sess.hovered_reward_idx if sess.hovered_reward_idx is not None else getattr(sess, "pinned_reward_idx", None)
            geom_rew = layout_reward_cards(len(vis_choices), w, h, hover_idx=eff_hov_ri)
            rew_audit_rects: dict[str, tuple[float, float, float, float]] = {}
            for i, cid in enumerate(vis_choices):
                g = geom_rew[i]
                x, y, dw, dh = g["x"], g["y"], g["w"], g["h"]
                is_hov = (i == eff_hov_ri)
                sess.reward_rects.append((x, y, dw, dh))
                rew_audit_rects[f"reward_{i}"] = (x, y, dw, dh)
                cdef = sess.catalog.get(cid)
                if cdef is not None:
                    card_info = self.draw_studio_card(
                        cdef,
                        x,
                        y,
                        dw,
                        dh,
                        cid=cid,
                        is_upgraded=cid.endswith("+"),
                        can_afford=True,
                        is_hovered=is_hov,
                        badge_num=i + 1,
                        s=s,
                    )
                    sess._last_reward_render_audit.append(card_info)
                else:
                    unreal.log_error(f"[REAL_RUNTIME_ERROR] Missing catalog entry for reward card: {cid}")
            self._layout_audit("reward_cards", rew_audit_rects, w, h)

            # Hover detail Xuan-paper scroll safely below the 3 cards (shows full card copy + Sword Forge synergy!)
            hov_ri = eff_hov_ri
            cards_bottom_y = max((r[1] + r[3] for r in sess.reward_rects), default=h * 0.62)
            skip_h = round(50.0 * s)
            skip_w = round(300.0 * s)
            skip_y = min(h - skip_h - round(22.0 * s), h - round(78.0 * s))
            if hov_ri is not None and 0 <= hov_ri < len(vis_choices) and vis_choices[hov_ri] in sess.catalog:
                hcid = vis_choices[hov_ri]
                hcdef = sess.catalog[hcid]
                hel = str(hcdef.get("element", "METAL")).upper()
                sf_r = getattr(sess, "sword_forge", None)
                syn_hint = "可与当前剑胚四相灵活配合，充盈五行剑意。"
                if sf_r is not None:
                    from apps.liaozhai_combat_kernel.sword_forge import SWORD_SLOT_ZH, SPIRIT_SHORT_ZH
                    slotted = [(SWORD_SLOT_ZH[sl], sp) for sl, sp in sf_r.slots.items() if sp]
                    sheng_hits = [sl_zh for sl_zh, sp in slotted if WX_SHENG.get(sp, ("", ""))[0] == hel or WX_SHENG.get(hel, ("", ""))[0] == sp]
                    if sheng_hits:
                        syn_hint = f"剑胚联动 · 与【{'/'.join(sheng_hits[:2])}】剑魄形成五行相生，可加速积蓄【五行剑诀】！"
                    elif slotted:
                        syn_hint = f"剑胚联动 · {ELEM_ZH.get(hel, '')}行战法可补足卡组五行循环，破防敌方弱点。"
                det_w = min(w * 0.64, round(860.0 * s))
                det_x = (w - det_w) * 0.5
                det_y = cards_bottom_y + round(16.0 * s)
                det_h = max(round(92.0 * s), min(round(126.0 * s), skip_y - det_y - round(14.0 * s)))
                if det_h >= round(78.0 * s):
                    self._draw_ui_tex("T_UI_Tooltip_Scroll", det_x, det_y, det_w, det_h)
                    det_title = f"【{hcdef.get('name_zh', hcid)} · {ELEM_ZH.get(hel, '')}行 · {int(hcdef.get('cost', 1))}费】"
                    self._draw_shadow_text(det_title, gold_hi, det_x + 30.0 * s, det_y + 12.0 * s, max(0.98, 1.14 * s))
                    desc_full = display_card_description(hcdef).replace("\n", " ")
                    dlines = [self._sanitize_hud_line(ln) for ln in fit_lines(desc_full, det_w - 64.0 * s, max(0.90, 1.02 * s), glyph_width=18.5, max_lines=2)]
                    self._draw_shadow_text(dlines[0], ivory, det_x + 30.0 * s, det_y + 42.0 * s, max(0.90, 1.02 * s))
                    self._draw_shadow_text(syn_hint, jade_hi, det_x + 30.0 * s, det_y + 68.0 * s, max(0.86, 0.98 * s))

            self._draw_ui_button(
                "skip_reward",
                "T_UI_Btn_Lacquer_Idle",
                (w - skip_w) * 0.5,
                skip_y,
                skip_w,
                skip_h,
                "略过收丹 · +25 铜钱",
                gold_hi,
                max(0.98, 1.14 * s),
                centered=True,
                hotkey_badge="Esc",
            )

        # 10E. PHASE D5.2: 4x SONG-DYNASTY 10-LAYER SCROLL MAP (`ACT_MAP` Interactive & `[Tab]` Preview share one renderer!)
        sess.map_node_rects = {}
        if sess.phase == "ACT_MAP" and sess.act_map:
            self._draw_lanruo_scroll_map(sess, w, h, s, top_h, interactive=True)

        # 10F. LANRUO BLACK-MARKET SHOP OVERLAY (SHOP — Unified `draw_studio_card` shelf + sculpted lacquer services!)
        sess.shop_item_rects = {}
        if sess.phase == "SHOP" and sess.shop_stock:
            st = sess.shop_stock
            self.draw_rect(unreal.LinearColor(0.025, 0.028, 0.036, 0.84), 0.0, top_h, w, h - top_h)
            sw_s = min(w * 0.88, round(1120.0 * s))
            sh_s = min(h - top_h - round(24.0 * s), round(740.0 * s))
            sx_s = (w - sw_s) * 0.5
            sy_s = top_h + (h - top_h - sh_s) * 0.5
            self._draw_ui_tex("T_UI_Tooltip_Scroll", sx_s, sy_s, sw_s, sh_s)
            self._draw_shadow_text(f"兰若鬼市 · 秘宝坊   （持有铜钱：{sess.gold}）", gold_hi, sx_s + 42.0 * s, sy_s + 22.0 * s, max(1.16, 1.38 * s))
            # 3 Sculpted StudioInk Cards for sale!
            sc_h = min(round(270.0 * s), sh_s * 0.41)
            sc_w = round(sc_h * (2.0 / 3.0))
            sc_gap = round(42.0 * s)
            cards_list = st.get("cards", [])[:3]
            sc_x0 = sx_s + (sw_s - (len(cards_list) * sc_w + max(0, len(cards_list) - 1) * sc_gap)) * 0.5
            sc_y0 = sy_s + round(68.0 * s)
            for ci, item in enumerate(cards_list):
                bx_i = sc_x0 + ci * (sc_w + sc_gap)
                can_b = (not item["sold"]) and (sess.gold >= item["price"])
                sess.shop_item_rects[f"CARD_{ci}"] = (bx_i, sc_y0, sc_w, sc_h + round(36.0 * s))
                cid_s = str(item.get("card_id", ""))
                cdef_s = sess.catalog.get(cid_s) or {
                    "card_id": cid_s, "name_zh": item.get("name_zh", cid_s), "element": item.get("element", "METAL"),
                    "cost": 1, "damage": 6, "shield": 0, "desc_zh": "",
                }
                self.draw_studio_card(cdef_s, bx_i, sc_y0, sc_w, sc_h, cid=cid_s, can_afford=can_b, s=s * 0.85)
                if item["sold"]:
                    self.draw_rect(unreal.LinearColor(0.03, 0.03, 0.04, 0.68), bx_i, sc_y0, sc_w, sc_h)
                    self._center_text("已售罄", gold_hi, bx_i, sc_y0 + sc_h * 0.45, sc_w, max(1.10, 1.28 * s))
                price_y = sc_y0 + sc_h + round(6.0 * s)
                self._draw_ui_tex("T_UI_Btn_Lacquer_Hover" if can_b else "T_UI_Btn_Lacquer_Disabled", bx_i, price_y, sc_w, round(30.0 * s))
                self._center_text("已售罄" if item["sold"] else f"{item['price']} 铜钱 · 购入", gold_hi if can_b else ivory, bx_i, price_y + 4.0 * s, sc_w, max(0.86, 0.98 * s))

            # Relic + Ore + Remove + Upgrade + Leave sculpted lacquer buttons
            row2_y = sc_y0 + sc_h + round(52.0 * s)
            half_w = (sw_s - 96.0 * s - 18.0 * s) * 0.5
            rel = st.get("relic")
            if rel:
                sess.shop_item_rects["RELIC"] = (sx_s + 48.0 * s, row2_y, half_w, round(68.0 * s))
                r_ok = (not rel["sold"]) and (sess.gold >= rel["price"])
                self._draw_ui_tex("T_UI_Btn_Lacquer_Hover" if r_ok else "T_UI_Btn_Lacquer_Disabled", sx_s + 48.0 * s, row2_y, half_w, round(68.0 * s))
                self._draw_shadow_text("已购秘宝" if rel["sold"] else f"秘宝 · {rel['name'][:20]}", ivory, sx_s + 66.0 * s, row2_y + 10.0 * s, max(0.96, 1.08 * s))
                self._draw_shadow_text(f"售价 {rel['price']} 铜钱", gold_hi, sx_s + 66.0 * s, row2_y + 38.0 * s, max(0.88, 0.98 * s))
            sess.shop_item_rects["ORE"] = (sx_s + 48.0 * s + half_w + 18.0 * s, row2_y, half_w, round(68.0 * s))
            o_ok = (not st["ore_sold"]) and (sess.gold >= st["ore_price"])
            self._draw_ui_tex("T_UI_Btn_Lacquer_Hover" if o_ok else "T_UI_Btn_Lacquer_Disabled", sx_s + 48.0 * s + half_w + 18.0 * s, row2_y, half_w, round(68.0 * s))
            self._draw_shadow_text("已售罄" if st["ore_sold"] else "玄铁矿石 ×2（打铁升剑）", ivory, sx_s + 66.0 * s + half_w + 18.0 * s, row2_y + 10.0 * s, max(0.96, 1.08 * s))
            self._draw_shadow_text(f"售价 {st['ore_price']} 铜钱", gold_hi, sx_s + 66.0 * s + half_w + 18.0 * s, row2_y + 38.0 * s, max(0.88, 0.98 * s))

            row3_y = row2_y + round(82.0 * s)
            third_w = (sw_s - 96.0 * s - 28.0 * s) / 3.0
            for idx_s, (skey_s, stitle, ssub, enabled_s, tex_s) in enumerate((
                ("REMOVE", "焚毁删牌", "已使用" if st["remove_used"] else f"{st['remove_price']} 铜钱 · 精简卡组", (not st["remove_used"]) and sess.gold >= st["remove_price"], "T_UI_Btn_Lacquer_Idle"),
                ("UPGRADE", "精炼单卡 +1", "已使用" if st["upgrade_used"] else f"{st['upgrade_price']} 铜钱 · 强化 1 张", (not st["upgrade_used"]) and sess.gold >= st["upgrade_price"], "T_UI_Btn_Lacquer_Idle"),
                ("LEAVE", "离开鬼市", "返回兰若堪舆图前行", True, "T_UI_Btn_EndTurn_Seal"),
            )):
                rx_3 = sx_s + 48.0 * s + idx_s * (third_w + 14.0 * s)
                sess.shop_item_rects[skey_s] = (rx_3, row3_y, third_w, round(66.0 * s))
                self._draw_ui_tex(tex_s if enabled_s else "T_UI_Btn_Lacquer_Disabled", rx_3, row3_y, third_w, round(66.0 * s))
                self._center_text(stitle, gold_hi if enabled_s else ivory, rx_3, row3_y + 10.0 * s, third_w, max(0.96, 1.10 * s))
                self._center_text(ssub, ivory, rx_3, row3_y + 38.0 * s, third_w, max(0.82, 0.92 * s))

        # 10G. SPRING REST OVERLAY (REST)!
        sess.rest_choice_rects = []
        if sess.phase == "REST":
            self.draw_rect(unreal.LinearColor(0.03, 0.02, 0.02, 0.82), 0.0, top_h, w, h - top_h)
            rw_r, rh_r = 390.0, 210.0
            rx0_r = (w - (rw_r * 2 + 50.0)) * 0.5
            ry0_r = max(210.0, (h - rh_r) * 0.48)
            for ri, (rt1, rt2, rtex) in enumerate([
                ("灵泉打坐 · 恢复生命", "回复 42% 最大生命值，以最佳状态迎战精英！", "T_UI_Btn_Lacquer_Hover"),
                ("古炉淬锋 · 免费精炼+1", "挑选牌库中任意 1 张卡牌免费精炼至 +1 强化版！", "T_UI_Btn_EndTurn_Seal"),
            ]):
                rx_i = rx0_r + ri * (rw_r + 50.0)
                sess.rest_choice_rects.append((rx_i, ry0_r, rw_r, rh_r))
                self._draw_ui_tex(rtex, rx_i, ry0_r, rw_r, rh_r)
                self._draw_shadow_text(rt1, gold_hi, rx_i + 28.0, ry0_r + 48.0, 1.42)
                self._draw_shadow_text(rt2, ivory, rx_i + 28.0, ry0_r + 114.0, 1.12)

        # 10H. DECK PICKER OVERLAY (REMOVE OR UPGRADE +1 — Unified StudioInk Card Grid!)
        sess.deck_pick_rects = []
        if sess.phase == "DECK_PICK":
            self.draw_rect(unreal.LinearColor(0.025, 0.028, 0.036, 0.88), 0.0, top_h, w, h - top_h)
            title_dp = "点击选择要【焚毁删除】的卡牌" if sess.deck_pick_mode == "REMOVE" else "点击选择要【精炼强化 +1】的卡牌"
            self._center_text(title_dp, gold_hi, 0.0, top_h + 14.0 * s, w, max(1.18, 1.38 * s))
            cols_d = 6
            cards_dp = sess.master_deck[:18]
            rows_d = max(1, (len(cards_dp) + cols_d - 1) // cols_d)
            avail_h_dp = h - top_h - 148.0 * s
            gap_dp = round(14.0 * s)
            ch_dp = min(round(210.0 * s), (avail_h_dp - max(0, rows_d - 1) * gap_dp) / rows_d)
            cw_dp = round(ch_dp * (2.0 / 3.0))
            dx0 = (w - (cols_d * cw_dp + (cols_d - 1) * gap_dp)) * 0.5
            dy0 = top_h + round(58.0 * s)
            for di, cid in enumerate(cards_dp):
                cdef = sess.catalog.get(cid)
                col_i, row_i = di % cols_d, di // cols_d
                dx = dx0 + col_i * (cw_dp + gap_dp)
                dy = dy0 + row_i * (ch_dp + gap_dp)
                sess.deck_pick_rects.append((dx, dy, cw_dp, ch_dp))
                if cdef is not None:
                    self.draw_studio_card(cdef, dx, dy, cw_dp, ch_dp, cid=cid, is_upgraded=cid.endswith("+"), can_afford=True, s=s * 0.72)
            self._draw_ui_button("deck_cancel", "T_UI_Btn_EndTurn_Seal", w * 0.5 - 110.0 * s, h - 66.0 * s, 220.0 * s, 44.0 * s, "取消返回", ivory, max(0.98, 1.12 * s), centered=True)

        # 10I. DRAW / DISCARD PILE VIEWER MODAL (Unified StudioInk Card Grid + 5-Element Counter!)
        if sess.pile_view_mode is not None:
            pile = sess.draw_pile if sess.pile_view_mode == "DRAW" else sess.discard_pile
            self.draw_rect(unreal.LinearColor(0.025, 0.028, 0.036, 0.88), 0.0, top_h, w, h - top_h)
            p_title = f"抽牌堆剩余（{len(pile)} 张）· 点击任意处或按 [Esc] 关闭" if sess.pile_view_mode == "DRAW" else f"弃牌堆（{len(pile)} 张）· 点击任意处或按 [Esc] 关闭"
            self._center_text(p_title, gold_hi, 0.0, top_h + 14.0 * s, w, max(1.16, 1.32 * s))
            counts = {el: 0 for el in ["WOOD", "FIRE", "EARTH", "METAL", "WATER", "PACT_GOLD"]}
            for pcid in pile:
                pel = sess.catalog.get(pcid, {}).get("element", "METAL")
                counts[pel] = counts.get(pel, 0) + 1
            el_summary = "   ·   ".join(f"{ELEM_ZH[k]}行 {counts[k]}" for k in ["WOOD", "FIRE", "EARTH", "METAL", "WATER"])
            self._center_text(el_summary, jade_hi, 0.0, top_h + 48.0 * s, w, max(0.94, 1.08 * s))
            cols_p = 6
            vis_pile = pile[:18]
            rows_p = max(1, (len(vis_pile) + cols_p - 1) // cols_p)
            gap_p = round(14.0 * s)
            avail_h_p = h - top_h - 116.0 * s
            ch_p = min(round(220.0 * s), (avail_h_p - max(0, rows_p - 1) * gap_p) / rows_p)
            cw_p = round(ch_p * (2.0 / 3.0))
            px0_p = (w - (min(cols_p, max(1, len(vis_pile))) * cw_p + max(0, min(cols_p, len(vis_pile)) - 1) * gap_p)) * 0.5
            py0_p = top_h + round(84.0 * s)
            for pi, pcid in enumerate(vis_pile):
                cdef_p = sess.catalog.get(pcid)
                if cdef_p is not None:
                    px_i = px0_p + (pi % cols_p) * (cw_p + gap_p)
                    py_i = py0_p + (pi // cols_p) * (ch_p + gap_p)
                    self.draw_studio_card(cdef_p, px_i, py_i, cw_p, ch_p, cid=pcid, is_upgraded=pcid.endswith("+"), can_afford=True, s=s * 0.72)

        # 10J. READ-ONLY COMBAT 10-LAYER MAP PREVIEW OVERLAY ([Tab] — Shares `_draw_lanruo_scroll_map`!)
        if sess.map_preview_open and sess.act_map:
            self._draw_lanruo_scroll_map(sess, w, h, s, top_h, interactive=False)

        # 10K. BACKPACK / INVENTORY MODAL ([I]) — USABLE PILLS + GEAR + RELICS + DECK SUMMARY!
        sess.bag_item_rects = []
        if sess.bag_view_open:
            self.draw_rect(unreal.LinearColor(0.03, 0.02, 0.02, 0.88), 0.0, 80.0, w, h - 80.0)
            bw_b, bh_b = min(w - 80.0, 920.0), 480.0
            bx_b, by_b = (w - bw_b) * 0.5, max(106.0, (h - bh_b) * 0.48)
            self._draw_ui_tex("UI_Frame_Panel", bx_b, by_b, bw_b, bh_b)
            self._draw_shadow_text(f"随身行囊 · 法宝丹药与修为总览  (铜钱:{sess.gold} | 矿石:{sess.forge_ore})  [点击空白或按I关闭]", unreal.LinearColor(1.0, 0.88, 0.42, 1.0), bx_b + 30.0, by_b + 22.0, 1.18)
            self._draw_shadow_text("【丹药法宝】（战斗中点击即可立即服用/祭出）", unreal.LinearColor(0.58, 0.98, 0.82, 1.0), bx_b + 30.0, by_b + 66.0, 1.06)
            iw_b = (bw_b - 96.0) / 3.0
            for bi, it in enumerate(sess.bag_items):
                ix = bx_b + 30.0 + bi * (iw_b + 18.0)
                iy = by_b + 100.0
                sess.bag_item_rects.append((ix, iy, iw_b, 108.0))
                has_qty = int(it.get("qty", 0)) > 0
                self._draw_ui_tex("UI_Btn_Jade" if has_qty else "UI_Btn_Dark", ix, iy, iw_b, 108.0)
                self._draw_shadow_text(f"{it['name']}  ×{it['qty']}", unreal.LinearColor(1.0, 0.96, 0.78, 1.0) if has_qty else unreal.LinearColor(0.55, 0.52, 0.50, 0.9), ix + 16.0, iy + 16.0, 1.12)
                self._draw_shadow_text(it["desc"], unreal.LinearColor(0.94, 0.98, 0.95, 1.0), ix + 16.0, iy + 50.0, 0.94)
                self._draw_shadow_text("点击立即使用" if has_qty else "已耗尽", unreal.LinearColor(1.0, 0.88, 0.36, 1.0) if has_qty else unreal.LinearColor(0.60, 0.55, 0.52, 0.9), ix + 16.0, iy + 78.0, 0.90)
            cur_w = WEAPON_TIERS[min(sess.weapon_level, len(WEAPON_TIERS) - 1)]
            rel_names = "、".join(r["name"] for r in sess.relics) if sess.relics else "无"
            hex_names = "、".join(a["name"] for a in sess.hex_augments) if sess.hex_augments else "无"
            comp_names = "、".join(c["name"] for c in sess.companions) if sess.companions else "无"
            self._draw_shadow_text(f"当前神兵：{cur_w['name']} (Lv.{sess.hero_level})  |  牌库总张数：{len(sess.master_deck)} 张", unreal.LinearColor(1.0, 0.92, 0.64, 1.0), bx_b + 30.0, by_b + 234.0, 1.08)
            self._draw_shadow_text(f"随身遗物：{rel_names[:52]}", unreal.LinearColor(0.95, 0.92, 0.85, 1.0), bx_b + 30.0, by_b + 272.0, 1.00)
            self._draw_shadow_text(f"剑铭：{hex_names[:52]}", unreal.LinearColor(0.88, 0.78, 1.0, 1.0), bx_b + 30.0, by_b + 308.0, 1.00)
            self._draw_shadow_text(f"随行灵伴：{comp_names[:52]}", unreal.LinearColor(0.58, 0.98, 0.86, 1.0), bx_b + 30.0, by_b + 344.0, 1.00)
            deck_counts = {el: 0 for el in ["WOOD", "FIRE", "EARTH", "METAL", "WATER"]}
            for dcid in sess.master_deck:
                delm = sess.catalog.get(dcid, {}).get("element", "METAL")
                if delm in deck_counts:
                    deck_counts[delm] += 1
            d_sum = "  |  ".join(f"{ELEM_ZH[k]}行:{deck_counts[k]}张" for k in ["WOOD", "FIRE", "EARTH", "METAL", "WATER"])
            self._draw_shadow_text(f"五行牌库分布：{d_sum}", unreal.LinearColor(0.66, 0.96, 1.0, 1.0), bx_b + 30.0, by_b + 388.0, 1.04)

        # 10L. DUAL-CARD FUSION PREVIEW CONFIRMATION MODAL!
        if sess.fusion_preview_pair is not None:
            ia, ib = sess.fusion_preview_pair
            ok_fp, _r_fp, f_prev = sess.preview_dual_card_fusion(ia, ib)
            if ok_fp and f_prev is not None:
                ca_p, cb_p = sess.catalog[sess.hand[ia]], sess.catalog[sess.hand[ib]]
                self.draw_rect(unreal.LinearColor(0.03, 0.02, 0.04, 0.86), 0.0, 80.0, w, h - 80.0)
                fw_m, fh_m = min(w - 100.0, 760.0), 340.0
                fx_m, fy_m = (w - fw_m) * 0.5, max(120.0, (h - fh_m) * 0.46)
                self._draw_ui_tex("UI_Frame_Panel", fx_m, fy_m, fw_m, fh_m)
                self._draw_shadow_text("【双卡熔炼预览 · 消耗 1 能量 · 本战限 1 次】", unreal.LinearColor(1.0, 0.86, 0.42, 1.0), fx_m + 34.0, fy_m + 24.0, 1.26)
                self._draw_shadow_text(f"牺牲素材：{ca_p['name_zh']} ({ca_p['cost']}费)  +  {cb_p['name_zh']} ({cb_p['cost']}费)", unreal.LinearColor(1.0, 0.72, 0.62, 1.0), fx_m + 34.0, fy_m + 78.0, 1.08)
                self._draw_shadow_text(f"合成神卡：{f_prev['name_zh']}  [{ELEM_ZH.get(f_prev['element'], '')}行 · {f_prev['cost']}费]", unreal.LinearColor(0.62, 0.98, 0.86, 1.0), fx_m + 34.0, fy_m + 124.0, 1.22)
                self._draw_shadow_text(f"合成数值：攻 {f_prev['damage']}  |  盾 {f_prev['shield']}  |  抽 {f_prev['draw']}  （本战限定，不可再熔炼）", unreal.LinearColor(1.0, 0.94, 0.66, 1.0), fx_m + 34.0, fy_m + 168.0, 1.06)
                self._draw_shadow_text(f"效果说明：{f_prev['desc_zh']}", unreal.LinearColor(0.95, 0.94, 0.90, 1.0), fx_m + 34.0, fy_m + 208.0, 1.00)
                self._draw_ui_button("fusion_confirm", "UI_Btn_Gold", fx_m + 110.0, fy_m + fh_m - 74.0, 240.0, 48.0, "确认熔炼 (-1能量)", unreal.LinearColor(1.0, 0.98, 0.84, 1.0), 1.12)
                self._draw_ui_button("fusion_cancel", "UI_Btn_Dark", fx_m + fw_m - 310.0, fy_m + fh_m - 74.0, 200.0, 48.0, "取消返回", unreal.LinearColor(0.96, 0.88, 0.82, 1.0), 1.12)

        # 10B. ORNATE DUAL-PATH MAP NODE CHOICE OVERLAY!
        sess.map_choice_rects = []
        if sess.phase == "MAP_CHOICE":
            self.draw_rect(unreal.LinearColor(0.04, 0.03, 0.02, 0.78), 0.0, 80.0, w, h - 80.0)
            nw, nh = 410.0, 236.0
            gap = 56.0
            nx0 = (w - (nw * 2 + gap)) * 0.5
            ny0 = max(235.0, (h - nh) * 0.52)
            nodes = [
                ("路线 A：玄铁神铸坊", "永久提升 +1 能量上限", "立刻锻造 1 张全新五行言灵神卡！", unreal.LinearColor(1.05, 0.96, 0.88, 1.0)),
                ("路线 B：灵泉淬锋台", "英雄立即恢复 +35 生命值", "永久强化所有攻击牌 +4 基础伤害！", unreal.LinearColor(0.88, 1.04, 1.02, 1.0)),
            ]
            for i, (t1, t2, t3, tint_c) in enumerate(nodes):
                x = nx0 + i * (nw + gap)
                is_hov = (sess.hovered_map_idx == i)
                y = ny0 - (14.0 if is_hov else 0.0)
                sess.map_choice_rects.append((x, y, nw, nh))
                if is_hov:
                    self.draw_rect(unreal.LinearColor(1.0, 0.88, 0.32, 0.92), x - 4.0, y - 4.0, nw + 8.0, nh + 8.0)
                self._draw_ui_tex("UI_Frame_Panel", x, y, nw, nh, tint_c)
                self._draw_shadow_text(t1, unreal.LinearColor(1.0, 0.90, 0.54, 1.0), x + 32.0, y + 38.0, 1.44)
                self._draw_shadow_text(t2, unreal.LinearColor(0.98, 0.98, 0.95, 1.0), x + 32.0, y + 98.0, 1.32)
                self._draw_shadow_text(t3, unreal.LinearColor(0.60, 0.96, 0.76, 1.0), x + 32.0, y + 148.0, 1.28)

        # 10C. ORNATE LOL HEXTECH ARAM 3-CHOICE AUGMENT TABLETS!
        sess.hex_choice_rects = []
        if sess.phase == "HEX_CHOICE" and sess.hex_choices:
            self.draw_rect(unreal.LinearColor(0.03, 0.02, 0.06, 0.82), 0.0, 80.0, w, h - 80.0)
            if sess.hex_trigger_reason:
                self._draw_shadow_text(sess.hex_trigger_reason, unreal.LinearColor(0.95, 0.86, 1.0, 1.0), w * 0.5 - 230.0, 212.0, 1.48)
            hw, hh = min(350.0, (w - 140.0) / 3.0), 278.0
            hgap = 28.0
            hx0 = (w - (hw * 3.0 + hgap * 2.0)) * 0.5
            hy0 = max(260.0, (h - hh) * 0.54)
            for i, aug in enumerate(sess.hex_choices):
                x = hx0 + i * (hw + hgap)
                is_hov = (sess.hovered_hex_idx == i)
                y = hy0 - (18.0 if is_hov else 0.0)
                sess.hex_choice_rects.append((x, y, hw, hh))
                if aug["tier"] == "PRISMATIC":
                    tcol, tint_c = unreal.LinearColor(1.0, 0.78, 1.0, 1.0), unreal.LinearColor(1.08, 0.92, 1.15, 1.0)
                elif aug["tier"] == "GOLD":
                    tcol, tint_c = unreal.LinearColor(1.0, 0.92, 0.54, 1.0), unreal.LinearColor(1.12, 1.02, 0.84, 1.0)
                else:
                    tcol, tint_c = unreal.LinearColor(0.84, 0.94, 1.0, 1.0), unreal.LinearColor(0.90, 0.98, 1.08, 1.0)
                if is_hov:
                    self.draw_rect(unreal.LinearColor(1.0, 0.92, 0.42, 0.94), x - 4.0, y - 4.0, hw + 8.0, hh + 8.0)
                self._draw_ui_tex("UI_Frame_HexCard", x, y, hw, hh, tint_c)
                self._draw_shadow_text(aug["tier_zh"], tcol, x + 26.0, y + 26.0, 1.32)
                self._draw_shadow_text(aug["name"], unreal.LinearColor(1.0, 0.98, 0.92, 1.0), x + 26.0, y + 70.0, 1.46)
                self._draw_shadow_text(aug["desc1"], unreal.LinearColor(0.94, 0.94, 0.96, 1.0), x + 26.0, y + 128.0, 1.20)
                self._draw_shadow_text(aug["desc2"], unreal.LinearColor(0.58, 0.98, 0.76, 1.0), x + 26.0, y + 170.0, 1.22)
                self._draw_shadow_text("点击立即装备此剑铭", unreal.LinearColor(1.0, 0.88, 0.42, 1.0), x + 26.0, y + 226.0, 1.14)

        # 11. SONG-DYNASTY BREAK & CELEBRATION SCROLL BANNER (zero missing-glyph boxes, zero English BREAK, >=14px above plaques!)
        if sess.phase not in {"VICTORY", "DEFEAT", "REWARD", "ACT_MAP", "SHOP"} and sess.banner_active:
            if sess.banner_active == "UI_Banner_Break":
                ban_w = min(w * 0.44, round(660.0 * s))
                ban_h = round(60.0 * s)
                ban_x = (w - ban_w) * 0.5
                ban_y = top_h + round(4.0 * s)
                self._draw_ui_tex("T_UI_Tooltip_Scroll", ban_x, ban_y, ban_w, ban_h)
                self._center_text("五行相克破防 · 敌势尽破！", gold_hi, ban_x + 20.0 * s, ban_y + 6.0 * s, ban_w - 40.0 * s, max(1.12, 1.32 * s))
                self._center_text("敌方本回合跳过攻击 · 承受 1.5 倍易伤 · 返还 +1 能量与矿石", ivory, ban_x + 20.0 * s, ban_y + 34.0 * s, ban_w - 40.0 * s, max(0.88, 1.04 * s))
            elif sess.banner_active in sess.banner_cache and not (getattr(sess, "d2_balance", False) and getattr(sess, "_d2_fx", [])):
                tex = sess.banner_cache[sess.banner_active]
                b_scale = min(1.05, (w - 40.0) / 760.0)
                self.draw_texture_simple(tex, (w - 760.0 * b_scale) * 0.5, 86.0, b_scale, False)

        if sess.phase in {"VICTORY", "DEFEAT"}:
            self.draw_rect(unreal.LinearColor(.035, .025, .02, .90), 0, 0, w, h)
            sw, sh = 600.0, 332.0
            sx0, sy0 = (w - sw) * 0.5, max(238.0, (h - sh) * 0.52)
            self._draw_ui_tex("UI_Frame_Panel", sx0, sy0, sw, sh)
            if sess.phase == "VICTORY" and (sess.stats["bagua_triggers"] >= 2 or sess.weapon_level >= 4):
                dao_title = "【天阶 · 五行剑仙】"
            elif sess.phase == "VICTORY" or sess.weapon_level >= 3:
                dao_title = "【地阶 · 渡劫神匠】"
            elif sess.stats["skins_stolen"] >= 2:
                dao_title = "【玄阶 · 画皮鬼师】"
            else:
                dao_title = "【黄阶 · 兰若游侠】"
            self._draw_shadow_text(f"除魔功德竹简  ·  {dao_title}", unreal.LinearColor(1.0, 0.88, 0.36, 1.0), sx0 + 38.0, sy0 + 30.0, 1.46)
            sc_lines = [
                f"单击最高神伤:  {sess.stats['max_single_dmg']}  |  出牌总数: {sess.stats['cards_played']} 张",
                f"八卦连爆触发:  {sess.stats['bagua_triggers']} 次  |  斩妖剥皮: {sess.stats['skins_stolen']} 次",
                f"最终神兵锻阶:  {WEAPON_TIERS[min(sess.weapon_level, len(WEAPON_TIERS) - 1)]['name']}  (Lv.{sess.hero_level})",
                f"剑铭数:  {len(sess.hex_augments)} 枚  |  通关波次: 第 {sess.wave_idx + 1} / {len(WAVES_CONFIG)} 波",
                "按 [R] 或点右下角按钮立刻重入兰若古刹！",
            ]
            sy_l = sy0 + 92.0
            for si, sln in enumerate(sc_lines):
                col_s = unreal.LinearColor(0.55, 0.98, 0.76, 1.0) if si == 4 else unreal.LinearColor(0.96, 0.93, 0.86, 1.0)
                self._draw_shadow_text(sln, col_s, sx0 + 40.0, sy_l, 1.22)
                sy_l += 42.0

            self._draw_ui_button("end","UI_Btn_Gold",w-226,h-100,212,56,"再来一局 [R]",
                                 unreal.LinearColor(1,.98,.88,1),1.28)
            return

        # Phase D5.2: Hide combat side consoles cleanly whenever a between-combat or full-screen modal is open!
        if (
            sess.phase in {"REWARD", "ACT_MAP", "SHOP", "REST", "DECK_PICK", "EVENT_CHOICE", "HEX_CHOICE", "MAP_CHOICE"}
            or sess.map_preview_open
            or sess.bag_view_open
            or sess.pile_view_mode is not None
        ):
            return

        # 11B. PHASE 12 SLEEK NON-BLOCKING TOP-LEFT INK-SCROLL CALLOUT RIBBON (Never obscures 3D Hero/Boss!)
        if sess.cutin_anim is not None and not (getattr(sess,"d2_balance",False) and getattr(sess,"_d2_fx",[])):
            ci = sess.cutin_anim
            cp = min(1.0, ci["t"] / max(0.01, ci["duration"]))
            if cp < 0.18:
                slide_k = 1.0 - (1.0 - cp / 0.18) ** 3
                ca_alpha = slide_k
            elif cp < 0.76:
                slide_k = 1.0
                ca_alpha = 1.0
            else:
                slide_k = 1.0
                ca_alpha = max(0.0, 1.0 - (cp - 0.76) / 0.24)
            band_x = 18.0 - (1.0 - slide_k) * 180.0
            band_y = 122.0
            band_w = min(w * 0.46, 520.0)
            band_h = 74.0
            ac = ci["accent"]
            self.draw_rect(unreal.LinearColor(ac.r, ac.g, ac.b, 0.92 * ca_alpha), band_x - 3.0, band_y - 3.0, band_w + 6.0, band_h + 6.0)
            self.draw_rect(unreal.LinearColor(0.06, 0.04, 0.04, 0.86 * ca_alpha), band_x, band_y, band_w, band_h)
            self._draw_shadow_text(ci["title"], unreal.LinearColor(ac.r, ac.g, ac.b, ca_alpha), band_x + 18.0, band_y + 10.0, 1.32)
            self._draw_shadow_text(ci["subtitle"], unreal.LinearColor(0.98, 0.95, 0.88, ca_alpha), band_x + 20.0, band_y + 44.0, 0.98)

        # 12. PHASE D5-OVERNIGHT: SILHOUETTE-DRIVEN SONG LACQUER ACTION CONSOLE (Icons + 4-State Lacquer + Circular Bronze Keycaps!)
        btn_bright = unreal.LinearColor(0.95, 0.92, 0.86, 1.0)
        btn_muted = unreal.LinearColor(0.68, 0.66, 0.62, 0.88)
        bw = round(248.0 * s)
        bx = w - bw - round(16.0 * s)
        cta_h = round(70.0 * s)
        sec_h = round(50.0 * s)
        sec_gap = round(7.0 * s)
        ry_cursor = h - cta_h - round(16.0 * s)

        if sess.tutorial.is_active and sess.phase == "DEFEAT":
            btn_lbl, btn_hk = "重试本关", "R"
        elif sess.phase in {"VICTORY", "DEFEAT"}:
            btn_lbl, btn_hk = "再来一局", "R"
        else:
            btn_lbl, btn_hk = "结束回合", "空"
        end_pulse = (
            (sess.tutorial.is_active and sess.phase == "PLAYER_TURN" and (sess.energy <= 0 or (sess.tutorial.stage == TutorialStage.T2_DEFEND and sess.hero_shield > 0)))
            or (not sess.tutorial.is_active and sess.wave_idx == 0 and sess.tutorial_step == 2 and sess.phase == "PLAYER_TURN")
        )
        self._draw_ui_button("end", "T_UI_Btn_EndTurn_Seal", bx, ry_cursor, bw, cta_h, btn_lbl, ivory, max(1.26, 1.52 * s), pulse_highlight=end_pulse, centered=True, hotkey_badge=btn_hk)
        ry_cursor -= (sec_h + sec_gap)

        if sess.is_unlocked("forge"):
            max_w = sess.weapon_level >= len(WEAPON_TIERS) - 1
            if not max_w:
                nxt_cost = int(WEAPON_TIERS[sess.weapon_level + 1]["ore_cost"])
                can_upg = sess.forge_ore >= nxt_cost
                w_lbl = f"打铁 +{sess.weapon_level + 1} ({nxt_cost}矿)"
                self._draw_ui_button("forge", "T_UI_Btn_Lacquer_Idle", bx, ry_cursor, bw, sec_h, w_lbl, gold_hi if can_upg else btn_muted, max(1.02, 1.18 * s), pulse_highlight=(can_upg and sess.wave_idx == 1 and sess.weapon_level == 0), hotkey_badge="U", icon_key="T_Icon_Skill_Forge", disabled=not can_upg, ready_glow=can_upg)
                ry_cursor -= (sec_h + sec_gap)

        if sess.is_unlocked("tribulation"):
            can_trib = sess.forge_ore >= 2
            self._draw_ui_button("tribulation", "T_UI_Btn_Lacquer_Idle", bx, ry_cursor, bw, sec_h, "引雷渡劫 2矿", gold_hi if can_trib else btn_muted, max(1.02, 1.18 * s), hotkey_badge="T", icon_key="T_Icon_Skill_Thunder", disabled=not can_trib, ready_glow=can_trib)
            ry_cursor -= (sec_h + sec_gap)

        if sess.is_unlocked("fusion"):
            f_lbl = "任点两张手牌" if sess.fusion_mode else "双卡熔炼"
            self._draw_ui_button("fusion", "T_UI_Btn_Lacquer_Idle", bx, ry_cursor, bw, sec_h, f_lbl, gold_hi if sess.fusion_mode else btn_bright, max(1.04, 1.20 * s), pulse_highlight=sess.fusion_mode, hotkey_badge="C", icon_key="T_Icon_Skill_Forge", ready_glow=sess.fusion_mode)
            ry_cursor -= (sec_h + sec_gap)

        if sess.is_unlocked("ultimate"):
            ult_ready = sess.forge_charge >= 3
            self._draw_ui_button("ultimate", "T_UI_Btn_Lacquer_Idle", bx, ry_cursor, bw, sec_h, f"铁砧大招 {sess.forge_charge}/3", gold_hi if ult_ready else btn_muted, max(1.02, 1.18 * s), pulse_highlight=ult_ready, hotkey_badge="E", icon_key="T_Icon_Skill_Anvil", disabled=not ult_ready, ready_glow=ult_ready)
            ry_cursor -= (sec_h + sec_gap)

        if getattr(sess, "dev_overlay_enabled", False) and sess.is_unlocked("aigc_forge"):
            self._draw_ui_button("aigc_forge", "T_UI_Btn_Lacquer_Idle", bx, ry_cursor, bw, sec_h, "言灵造牌", gold_hi, max(1.02, 1.18 * s), hotkey_badge="F", icon_key="T_Icon_Skill_Forge")

        # 13. PHASE D5-OVERNIGHT: BOTTOM-LEFT SCULPTED LACQUER TABLETS + COMPACT DECK TOKENS + SCULPTED JADE ORB
        lx_left = round(16.0 * s)
        lbw = round(254.0 * s)
        lsh = round(48.0 * s)
        lgap = round(7.0 * s)
        ly_cursor = h - lsh - round(16.0 * s)

        if sess.phase in {"PLAYER_TURN", "ENEMY_TURN", "END_RESOLVE"}:
            if vis["show_piles"]:
                draw_w = round(150.0 * s)
                disc_w = lbw - draw_w - round(6.0 * s)
                self._draw_ui_button("pile_draw", "T_UI_Btn_Lacquer_Idle", lx_left, ly_cursor, draw_w, lsh, f"抽 {len(sess.draw_pile)}", jade_hi, max(0.98, 1.12 * s), hotkey_badge="D", icon_key="T_Icon_Deck_Draw")
                self._draw_ui_button("pile_discard", "T_UI_Btn_Lacquer_Idle", lx_left + draw_w + round(6.0 * s), ly_cursor, disc_w, lsh, f"弃 {len(sess.discard_pile)}", btn_bright, max(0.98, 1.12 * s), icon_key="T_Icon_Deck_Discard")
                ly_cursor -= (lsh + lgap)

            if vis["show_shift_elem"]:
                shift_ready = (sess.phase == "PLAYER_TURN") and (not sess.shift_used_this_turn) and (sess.energy >= 1)
                self._draw_ui_button("shift_elem", "T_UI_Btn_Lacquer_Idle", lx_left, ly_cursor, lbw, lsh, "五行转象 1费" if shift_ready else "本回合已转行", btn_bright if shift_ready else btn_muted, max(1.00, 1.16 * s), hotkey_badge="X" if shift_ready else "", icon_key="T_Icon_Skill_Shift", disabled=not shift_ready)
                ly_cursor -= (lsh + lgap)

        if vis["show_mulligan"]:
            mull_ready = (sess.phase == "PLAYER_TURN") and (not sess.mulligan_used_this_turn)
            self._draw_ui_button("mulligan", "T_UI_Btn_Lacquer_Idle", lx_left, ly_cursor, lbw, lsh, "八卦换牌 +5盾" if mull_ready else "本回合已换牌", jade_hi if mull_ready else btn_muted, max(1.00, 1.16 * s), hotkey_badge="V" if mull_ready else "", icon_key="T_Icon_Skill_Swap", disabled=not mull_ready)
            ly_cursor -= (lsh + lgap)

        if not sess.tutorial.is_active and sess.is_unlocked("skin"):
            skin_ready = (sess.stolen_skin is not None) and (not sess.skin_used_this_turn)
            sk_lbl = sess.stolen_skin["name"] if sess.stolen_skin else "画皮夺舍"
            self._draw_ui_button("skin", "T_UI_Btn_Lacquer_Idle", lx_left, ly_cursor, lbw, lsh, sk_lbl, gold_hi if skin_ready else btn_muted, max(1.00, 1.16 * s), pulse_highlight=skin_ready, hotkey_badge="Q" if skin_ready else "", icon_key="T_Icon_Skill_Judge", disabled=not skin_ready, ready_glow=skin_ready)
            ly_cursor -= (lsh + lgap)

        # Prominent Sculpted Jade Bagua Energy Orb right above bottom-left skills
        if sess.phase in {"PLAYER_TURN", "ENEMY_TURN", "END_RESOLVE"}:
            orb_d = round(84.0 * s)
            orb_lx = lx_left + round((lbw - orb_d) * 0.5)
            orb_ly = ly_cursor - (orb_d - lsh) - round(6.0 * s)
            sess.hud_btn_rects["energy_orb"] = (orb_lx, orb_ly, orb_d, orb_d)
            orb_tex = sess.ui_tex_cache.get("T_UI_Energy_Orb_Sculpted") or sess.ui_tex_cache.get("T_InkEnergy_Orb")
            if orb_tex is not None:
                self.draw_texture(
                    orb_tex, orb_lx, orb_ly, orb_d, orb_d, 0.0, 0.0, 1.0, 1.0,
                    unreal.LinearColor(1.0, 1.0, 1.0, 1.0) if sess.energy > 0 else unreal.LinearColor(0.52, 0.56, 0.58, 0.90),
                    unreal.BlendMode.BLEND_TRANSLUCENT, 1.0, False, 0.0, unreal.Vector2D(0.5, 0.5),
                )
            else:
                self.draw_rect(bronze, orb_lx, orb_ly, orb_d, orb_d)
                self.draw_rect(unreal.LinearColor(0.14, 0.40, 0.36, 0.96), orb_lx + 3.0, orb_ly + 3.0, orb_d - 6.0, orb_d - 6.0)
            en_sc = max(1.24, 1.54 * s)
            self._center_text(f"{sess.energy}/{sess.max_energy}", ivory, orb_lx, orb_ly + (orb_d - 20.0 * en_sc * 0.85) * 0.5, orb_d, en_sc)

        if not sess.tutorial.is_active and getattr(sess, "dev_overlay_enabled", False):
            self._draw_ui_button("unlock_all", "T_InkBtn_Idle", 14.0 * s, h - 40.0 * s, 180.0 * s, 32.0 * s, "全功能已解锁 [F9]" if sess.unlock_all_mode else "开发全解锁 [F9]", gold_hi, max(0.84, 0.92 * s), centered=True)
            self._draw_ui_button("agent", "T_InkBtn_Idle", 200.0 * s, h - 40.0 * s, 140.0 * s, 32.0 * s, "研发管线 [G]", gold_hi, max(0.84, 0.92 * s), centered=True)

        if getattr(sess, "d2_balance", False) and sess.phase == "PLAYER_TURN" and not sess.tutorial.is_active:
            self._draw_d2_guidance(sess, w, h)

        # Log complete D3 HUD bounding boxes for automated zero-overlap / zero-clip geometric verification
        d3_audit_rects = dict(sess.hud_btn_rects)
        d3_audit_rects.update(plaque_rects_audit)
        self._layout_audit("d3_hud_regions", d3_audit_rects, w, h)

        # 14A. RELIC / AUGMENT BADGE HOVER SCROLL TOOLTIP!
        hov_rel = getattr(sess, "hovered_relic_tip", None)
        if hov_rel is not None:
            (rx_r, ry_r, rw_r, rh_r), r_title, r_desc = hov_rel
            from aegis_tools.rift_game.presentation import fit_lines
            tip_w = min(w * 0.36, round(420.0 * s))
            t_sc = max(0.90, 1.02 * s)
            r_lines = fit_lines(r_desc, tip_w - 36.0 * s, t_sc, glyph_width=19.0, max_lines=3)
            tip_h = round(50.0 * s + len(r_lines) * 26.0 * s)
            tip_x = min(w - tip_w - 16.0 * s, max(16.0 * s, rx_r))
            tip_y = ry_r + rh_r + 8.0 * s
            self._draw_ui_tex("T_InkTooltip_Scroll", tip_x, tip_y, tip_w, tip_h)
            self._draw_shadow_text(f"【{r_title}】", gold_hi, tip_x + 18.0 * s, tip_y + 12.0 * s, max(0.94, 1.12 * s))
            rly = tip_y + 42.0 * s
            for rln in r_lines:
                self._draw_shadow_text(rln, ivory, tip_x + 18.0 * s, rly, t_sc)
                rly += 26.0 * s

        # 14A-2. PHASE D5 「剑胚四相」 SWORD SLOT HOVER XUAN-PAPER SCROLL TOOLTIP!
        hov_sl = getattr(sess, "hovered_sword_slot", None) or getattr(sess, "pinned_sword_slot", None)
        sf_tip = getattr(sess, "sword_forge", None)
        if hov_sl and sf_tip is not None and hov_sl in getattr(sess, "sword_slot_rects", {}):
            from apps.liaozhai_combat_kernel.sword_forge import (
                SWORD_SLOT_ZH, SWORD_SLOT_ROLE_ZH, SPIRIT_NAME_ZH, SPIRIT_SHORT_ZH, get_slot_effect_info
            )
            from aegis_tools.rift_game.presentation import fit_lines
            rx_s, ry_s, rw_s, rh_s = sess.sword_slot_rects[hov_sl]
            sp_el = sf_tip.slots.get(hov_sl)
            eff = get_slot_effect_info(hov_sl, sp_el)
            ult_art = sf_tip.get_ultimate_art()
            tip_w = min(w * 0.40, round(532.0 * s))
            t_sc = max(0.90, 1.04 * s)
            hdr_t = f"【{SWORD_SLOT_ZH[hov_sl]} · {SWORD_SLOT_ROLE_ZH[hov_sl]}】 {SPIRIT_NAME_ZH.get(sp_el, '空槽') if sp_el else '空槽'}"
            body_txt = f"{eff['name']} · {eff['desc']}"
            if hov_sl in sf_tip.locked_slots:
                body_txt = f"已被黑山老妖封锁（需打出【{SPIRIT_SHORT_ZH.get(sf_tip.locked_slots[hov_sl], '木')}】牌或相生净化）！原效果为{eff['name']} · {eff['desc']}"
            lines_t = [self._sanitize_hud_line(ln) for ln in fit_lines(body_txt, tip_w - 64.0 * s, t_sc, glyph_width=19.5, max_lines=3)]
            lines_t.append(f"满剑意剑诀 · {ult_art['name']}（点击槽位顺时针调换）")
            tip_h = round(58.0 * s + len(lines_t) * 26.0 * s)
            tip_x = min(w - tip_w - 16.0 * s, rx_s + rw_s + 14.0 * s)
            tip_y = max(top_h + 12.0 * s, min(h - tip_h - 16.0 * s, ry_s - 10.0 * s))
            self._draw_ui_tex("T_UI_Tooltip_Scroll", tip_x, tip_y, tip_w, tip_h)
            self._draw_shadow_text(hdr_t, gold_hi, tip_x + 28.0 * s, tip_y + 14.0 * s, max(0.96, 1.12 * s))
            ly_t = tip_y + 46.0 * s
            for tl in lines_t:
                self._draw_shadow_text(tl, ivory, tip_x + 28.0 * s, ly_t, t_sc)
                ly_t += 26.0 * s

        # 14B. LIVE HOVER TOOLTIP FOR ALL BOTTOM-LEFT / BOTTOM-RIGHT / TOP BUTTONS!
        if sess.hovered_hud_btn and sess.hovered_hud_btn in sess.hud_btn_rects:
            btn_tips = {
                "end": ("结束回合 [空格]", "结算灼烧并进入妖魔行动回合，随后恢复能量并重新抽牌。"),
                "forge": ("稳健打铁 [U]", "消耗玄铁矿石安全提升神兵锻阶，永久增加所有攻击牌基础伤害。"),
                "tribulation": ("引雷渡劫 [T]", "消耗 2 矿石高风险淬锋：成功直冲 +2 阶并雷劈敌阵！"),
                "fusion": ("双卡熔炼 [C]", "开启后依次点击 2 张手牌，将其合成为 1 张高伤/高盾五行神卡！"),
                "ultimate": ("铁砧大招 [E]", "出牌攒满 3/3 充能后释放，对全体妖魔造成毁灭性重击并破防！"),
                "aigc_forge": ("言灵造牌 [F]", "调用 AI 锻造工坊生成全新词条神卡加入手牌。"),
                "mulligan": ("八卦换牌 [V]", "每回合 1 次：弃置当前手牌重抽等量新牌，并立即获得 +5 护盾！"),
                "shift_elem": ("五行转象 [X]", "消耗 1 能量将当前手牌属性转为克制/相生五行，轻松打出 ×1.65！"),
                "skin": ("画皮夺舍 [Q]", "斩杀妖魔剥获画皮后激活，每回合可释放 1 次对应妖魔专属绝技！"),
                "energy_orb": ("八卦灵力珠", "当前可用灵力点数 / 每回合最大灵力上限。"),
                "pile_draw": ("抽牌堆 [D]", "点击查看剩余待抽卡牌及五行张数分布。"),
                "pile_discard": ("弃牌堆", "点击查看本战已打出的弃牌列表。"),
                "map_view": ("秘境地图 [Tab]", "随时查看 10 层兰若秘境全景路线、当前进度与后续 Boss。"),
                "bag_view": ("随身行囊 [I]", "打开背包服用回春丹/护心符/引灵散，查看神兵、遗物与牌库分布。"),
                "bgm": ("古琴配乐 [M]", "一键切换背景古琴氛围音轨静音/开启。"),
                "skip_tutorial": ("跳过教程 [F8]", "立即跳过新手教学进入三流派正式 10 层肉鸽模式。"),
                "unlock_all": ("全功能解锁 [F9]", "开发演示开关：立即显示全部 5 波进阶功能按钮。"),
                "agent": ("研发管线 [G]", "开关 AI Agent / AIGC 资产与 CRN 审计遥测浮窗。"),
            }
            tip = btn_tips.get(sess.hovered_hud_btn)
            if tip is not None:
                rx, ry, rw, rh = sess.hud_btn_rects[sess.hovered_hud_btn]
                tip_w = min(w - 40.0 * s, round(430.0 * s))
                tip_h = round(78.0 * s)
                tip_x = min(w - tip_w - 16.0 * s, max(16.0 * s, rx if rx < w * 0.5 else rx + rw - tip_w))
                tip_y = (ry + rh + 10.0 * s) if ry < h * 0.25 else max(top_h + 10.0 * s, ry - tip_h - 10.0 * s)
                self._draw_ui_tex("T_InkTooltip_Scroll", tip_x, tip_y, tip_w, tip_h)
                self._draw_shadow_text(f"【{tip[0]}】", gold_hi, tip_x + 16.0 * s, tip_y + 12.0 * s, max(0.92, 1.08 * s))
                self._draw_shadow_text(tip[1], ivory, tip_x + 16.0 * s, tip_y + 44.0 * s, max(0.86, 0.96 * s))


@unreal.uclass()
class RiftTableGameMode(unreal.GameModeBase):
    def _post_init(self) -> None:
        self.set_editor_property("player_controller_class", RiftTableController)
        self.set_editor_property("hud_class", RiftTableHUD)
        self.set_editor_property("default_pawn_class", None)


def wire_world_gamemode() -> bool:
    cdo = unreal.get_default_object(RiftTableGameMode)
    cdo.set_editor_property("player_controller_class", RiftTableController)
    cdo.set_editor_property("hud_class", RiftTableHUD)
    cdo.set_editor_property("default_pawn_class", None)

    asub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    acts = asub.get_all_level_actors()
    if not acts:
        return False
    ws_list = unreal.GameplayStatics.get_all_actors_of_class(acts[0], unreal.WorldSettings)
    if not ws_list:
        return False
    ws_list[0].set_editor_property("default_game_mode", RiftTableGameMode)
    try:
        from aegis_tools import phase13_liaozhai_25d_stage
        phase13_liaozhai_25d_stage.ensure_editor_world_phase13_upgraded()
    except Exception:
        pass
    return True
