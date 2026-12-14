"""Painterly 512x768 3D Card Art, Engraved Playmat, Chinese HUD Banners & Procedural PBR Normal/Albedo Maps.

Generates handcrafted Copper-Kettle & Painted Brass visual assets on disk for direct import
into UE 5.9 (true PBR Albedo + Tangent-Space Normal maps via NumPy height-to-normal, rich
layered painterly card illustrations, and stitched-leather & inlaid-brass playmat).
"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT_BOLD_PATH = "C:/Windows/Fonts/msyhbd.ttc"
FONT_REG_PATH = "C:/Windows/Fonts/msyh.ttc"

ELEMENT_PALETTES: dict[str, dict[str, tuple[int, int, int]]] = {
    "METAL": {
        "bg_top": (54, 58, 76),
        "bg_bot": (16, 18, 28),
        "accent": (236, 214, 134),
        "glow": (255, 248, 206),
        "trim": (238, 206, 112),
    },
    "WOOD": {
        "bg_top": (18, 68, 42),
        "bg_bot": (10, 26, 18),
        "accent": (74, 214, 128),
        "glow": (196, 255, 216),
        "trim": (164, 218, 136),
    },
    "WATER": {
        "bg_top": (16, 54, 84),
        "bg_bot": (10, 22, 38),
        "accent": (82, 206, 246),
        "glow": (214, 248, 255),
        "trim": (168, 220, 242),
    },
    "FIRE": {
        "bg_top": (94, 24, 16),
        "bg_bot": (30, 10, 10),
        "accent": (252, 106, 36),
        "glow": (255, 206, 112),
        "trim": (234, 170, 74),
    },
    "EARTH": {
        "bg_top": (76, 52, 24),
        "bg_bot": (26, 18, 11),
        "accent": (224, 166, 68),
        "glow": (255, 226, 148),
        "trim": (236, 184, 88),
    },
    "PACT_GOLD": {
        "bg_top": (92, 58, 16),
        "bg_bot": (40, 12, 16),
        "accent": (255, 208, 72),
        "glow": (255, 244, 184),
        "trim": (255, 218, 102),
    },
    # Legacy aliases kept for backwards compatibility
    "ELECTRO": {"bg_top": (54, 58, 76), "bg_bot": (16, 18, 28), "accent": (236, 214, 134), "glow": (255, 248, 206), "trim": (238, 206, 112)},
    "FROST": {"bg_top": (16, 54, 84), "bg_bot": (10, 22, 38), "accent": (82, 206, 246), "glow": (214, 248, 255), "trim": (168, 220, 242)},
    "BRASS": {"bg_top": (76, 52, 24), "bg_bot": (26, 18, 11), "accent": (224, 166, 68), "glow": (255, 226, 148), "trim": (236, 184, 88)},
}

CARD_CATALOG: list[dict[str, Any]] = [
    {
        "card_id": "CARD_EmberSlash",
        "name_zh": "离火焚天斩",
        "tag_zh": "【火行】克金 · 木生火×2",
        "element": "FIRE",
        "cost": 1,
        "target": "SINGLE_ENEMY",
        "damage": 14,
        "shield": 0,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "MARK_FIRE",
        "temper_mult": 1.0,
        "desc_zh": "造成14点离火伤害并挂【火印】。\n火克金破防！对【木印】触发木生火×2！",
        "starter_count": 2,
    },
    {
        "card_id": "CARD_LavaBurst",
        "name_zh": "赤霄天火阵",
        "tag_zh": "【火行】全体 · 克金破防",
        "element": "FIRE",
        "cost": 2,
        "target": "ALL_ENEMIES",
        "damage": 14,
        "shield": 0,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "MARK_FIRE",
        "temper_mult": 1.0,
        "desc_zh": "全体14点火伤并挂【火印】。\n引爆全场【木印】触发木生烈火×2！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_BronzeArc",
        "name_zh": "庚金裂空剑",
        "tag_zh": "【金行】克木 · 土生金×2",
        "element": "METAL",
        "cost": 1,
        "target": "SINGLE_ENEMY",
        "damage": 11,
        "shield": 0,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "CHAIN_6",
        "temper_mult": 1.0,
        "desc_zh": "11点庚金剑伤+6点剑气连锁+挂【金印】。\n金克木破防！对【土印】土生金碎盾×2！",
        "starter_count": 2,
    },
    {
        "card_id": "CARD_Superconduct",
        "name_zh": "太白破军剑",
        "tag_zh": "【金行】碎盾 · 抽牌爆发",
        "element": "METAL",
        "cost": 2,
        "target": "SINGLE_ENEMY",
        "damage": 19,
        "shield": 0,
        "draw": 1,
        "energy_gain": 0,
        "apply_status": "SHATTER_SHIELD",
        "temper_mult": 1.0,
        "desc_zh": "造成19点金伤、抽1牌并粉碎护盾。\n对【土印】触发土生锐金×2暴击！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_FrostJar",
        "name_zh": "玄水寒渊诀",
        "tag_zh": "【水行】克火 · 金生水×2",
        "element": "WATER",
        "cost": 1,
        "target": "SINGLE_ENEMY",
        "damage": 8,
        "shield": 6,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "MARK_WATER",
        "temper_mult": 1.0,
        "desc_zh": "8点玄水伤害+6护盾+挂【水印】。\n水克火破防！对【金印】金生水减攻×2！",
        "starter_count": 2,
    },
    {
        "card_id": "CARD_GlacierWall",
        "name_zh": "玄冥沧澜阵",
        "tag_zh": "【水行】全体 · 冰潮护体",
        "element": "WATER",
        "cost": 1,
        "target": "ALL_ENEMIES",
        "damage": 6,
        "shield": 14,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "MARK_WATER_ALL",
        "temper_mult": 1.0,
        "desc_zh": "+14厚重水盾，全体6水伤并挂【水印】。\n克制火系敌军，为【水生木】铺垫！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_ClockShield",
        "name_zh": "厚土金钟罩",
        "tag_zh": "【土行】克水 · 火生土×2",
        "element": "EARTH",
        "cost": 1,
        "target": "SINGLE_ENEMY",
        "damage": 10,
        "shield": 12,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "MARK_EARTH",
        "temper_mult": 1.0,
        "desc_zh": "10点厚土镇压+12护盾+挂【土印】。\n土克水破防！对【火印】火生土再+10盾！",
        "starter_count": 2,
    },
    {
        "card_id": "CARD_AnvilTemper",
        "name_zh": "青木生息诀",
        "tag_zh": "【木行】克土 · 水生木×2",
        "element": "WOOD",
        "cost": 1,
        "target": "SINGLE_ENEMY",
        "damage": 9,
        "shield": 0,
        "draw": 1,
        "energy_gain": 0,
        "apply_status": "TEMPER",
        "temper_mult": 1.5,
        "desc_zh": "9点青木伤+抽1牌+下击×1.5+挂【木印】。\n木克土破防！对【水印】水生木回8血！",
        "starter_count": 2,
    },
    {
        "card_id": "CARD_Overclock",
        "name_zh": "万木回春阵",
        "tag_zh": "【木行】0费 · 回能抽牌",
        "element": "WOOD",
        "cost": 0,
        "target": "SELF",
        "damage": 0,
        "shield": 0,
        "draw": 2,
        "energy_gain": 1,
        "apply_status": "SELF_BURN_3",
        "temper_mult": 1.0,
        "desc_zh": "0费！立刻+1能量并抽2张牌。\n代价：燃木耗血3点。",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_PactForge_Storm",
        "name_zh": "言灵·五行天雷",
        "tag_zh": "【太极金卡】全五行破防",
        "element": "PACT_GOLD",
        "cost": 1,
        "target": "ALL_ENEMIES",
        "damage": 22,
        "shield": 8,
        "draw": 1,
        "energy_gain": 0,
        "apply_status": "MARK_WATER_ALL",
        "temper_mult": 1.0,
        "self_cost_hp": 4,
        "desc_zh": "【太极言灵】全体22伤+全体水印\n+8盾+抽1牌。反噬：自损4生命。",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_PactForge_Phoenix",
        "name_zh": "言灵·朱雀涅槃",
        "tag_zh": "【太极金卡】全五行破防",
        "element": "PACT_GOLD",
        "cost": 1,
        "target": "SINGLE_ENEMY",
        "damage": 28,
        "shield": 0,
        "draw": 1,
        "energy_gain": 1,
        "apply_status": "MARK_FIRE",
        "temper_mult": 1.0,
        "self_cost_hp": 5,
        "desc_zh": "【太极言灵】单体28朱雀烈焰暴击\n回1能量抽1牌。反噬：自损5生命。",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_PactForge_Aegis",
        "name_zh": "言灵·八卦反震",
        "tag_zh": "【太极金卡】全五行破防",
        "element": "PACT_GOLD",
        "cost": 1,
        "target": "ALL_ENEMIES",
        "damage": 12,
        "shield": 16,
        "draw": 1,
        "energy_gain": 0,
        "apply_status": "TEMPER",
        "temper_mult": 1.4,
        "self_cost_hp": 3,
        "desc_zh": "【太极言灵】+16八卦盾+全体12伤\n下击×1.4倍！反噬：自损3生命。",
        "starter_count": 0,
    },
    # === NEW 12 ARCHETYPE-DEFINING CARDS (盾反流 / 业火翻倍流 / 0费循环流 / 五行可控战术) ===
    {
        "card_id": "CARD_ShieldSlam",
        "name_zh": "太极震岳掌",
        "tag_zh": "【土行·盾反核】护盾转伤",
        "element": "EARTH",
        "cost": 1,
        "target": "SINGLE_ENEMY",
        "damage": 6,
        "shield": 0,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "SHIELD_SLAM",
        "temper_mult": 1.0,
        "desc_zh": "造成等同于【当前护盾值】的巨额土伤(保底6)！\n叠高护盾后一掌秒杀妖魔！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_BaguaMirror",
        "name_zh": "八门金锁镜",
        "tag_zh": "【金行·反伤盾】受击反震",
        "element": "METAL",
        "cost": 2,
        "target": "SELF",
        "damage": 0,
        "shield": 18,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "THORNS_12",
        "temper_mult": 1.0,
        "desc_zh": "获得18点护盾，本回合每当受到敌方攻击\n自动反震12点金行真伤！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_JadeRetain",
        "name_zh": "青冥守心诀",
        "tag_zh": "【木行·保留】稳健留牌",
        "element": "WOOD",
        "cost": 1,
        "target": "SELF",
        "damage": 0,
        "shield": 11,
        "draw": 1,
        "energy_gain": 0,
        "apply_status": "NONE",
        "retain": True,
        "temper_mult": 1.0,
        "desc_zh": "【保留】回合结束可留在手中。\n获得11点护盾并抽1张牌！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_HellfireBrand",
        "name_zh": "业火焚心印",
        "tag_zh": "【火行·灼烧流】叠6层业火",
        "element": "FIRE",
        "cost": 1,
        "target": "SINGLE_ENEMY",
        "damage": 6,
        "shield": 0,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "MARK_FIRE",
        "apply_burn": 6,
        "temper_mult": 1.0,
        "desc_zh": "造成6点火伤并施加6层【灼烧】(回合末掉血)。\n配合【火上浇油】瞬间引爆高额持续伤！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_IgniteDouble",
        "name_zh": "火上浇油诀",
        "tag_zh": "【火行·业火爆】灼烧翻倍!",
        "element": "FIRE",
        "cost": 2,
        "target": "SINGLE_ENEMY",
        "damage": 6,
        "shield": 0,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "DOUBLE_BURN",
        "temper_mult": 1.0,
        "desc_zh": "将目标身上的【灼烧】层数直接翻倍\n并立刻提前引爆结算一次全部灼烧伤害！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_BloodPactSlash",
        "name_zh": "血祭画皮刃",
        "tag_zh": "【木行·卖血流】燃血重斩",
        "element": "WOOD",
        "cost": 1,
        "target": "SINGLE_ENEMY",
        "damage": 18,
        "shield": 0,
        "draw": 1,
        "energy_gain": 0,
        "apply_status": "MARK_WOOD",
        "self_cost_hp": 6,
        "temper_mult": 1.0,
        "desc_zh": "自损6点生命，造成18点高额木伤+挂【木印】\n并抽1牌！血量越低越显锋芒！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_SwiftBlade",
        "name_zh": "青萍疾刺",
        "tag_zh": "【金行·0费循环】疾速连击",
        "element": "METAL",
        "cost": 0,
        "target": "SINGLE_ENEMY",
        "damage": 6,
        "shield": 0,
        "draw": 1,
        "energy_gain": 0,
        "apply_status": "MARK_METAL",
        "temper_mult": 1.0,
        "desc_zh": "0费！疾刺造成6点金伤、挂【金印】并抽1牌。\n极速叠高连击倍率与八卦链！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_FlowingWater",
        "name_zh": "行云流水步",
        "tag_zh": "【水行·过牌核】连出回能",
        "element": "WATER",
        "cost": 1,
        "target": "SELF",
        "damage": 0,
        "shield": 5,
        "draw": 2,
        "energy_gain": 0,
        "apply_status": "FLOW_DRAW",
        "temper_mult": 1.0,
        "desc_zh": "获得5护盾并抽2张牌。\n若本回合已打出至少3张牌，立刻返还+1能量！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_SwordDance",
        "name_zh": "万剑归元舞",
        "tag_zh": "【金行·多段】三连剑气斩",
        "element": "METAL",
        "cost": 2,
        "target": "SINGLE_ENEMY",
        "damage": 6,
        "hits": 3,
        "shield": 0,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "MARK_METAL",
        "temper_mult": 1.0,
        "desc_zh": "连续斩出3道龙泉剑气，每段造成6点金伤！\n配合连击倍率与暴击收益翻倍！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_WuXingShift",
        "name_zh": "五行易象符",
        "tag_zh": "【太极·0费控行】推进八卦",
        "element": "PACT_GOLD",
        "cost": 0,
        "target": "SELF",
        "damage": 0,
        "shield": 4,
        "draw": 1,
        "energy_gain": 0,
        "apply_status": "SHIFT_WEAK",
        "temper_mult": 1.0,
        "desc_zh": "0费！抽1牌、+4护盾、八卦阵自动推进1格，\n且下张攻击牌必定视为克制目标弱点！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_SoulHarvest",
        "name_zh": "幽冥摄魂斩",
        "tag_zh": "【水行·成长】斩杀加血上限",
        "element": "WATER",
        "cost": 1,
        "target": "SINGLE_ENEMY",
        "damage": 10,
        "shield": 0,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "KILL_MAXHP",
        "temper_mult": 1.0,
        "desc_zh": "造成10点玄水伤害。\n若以此牌击杀妖魔，永久+6生命上限并回12血！",
        "starter_count": 0,
    },
    {
        "card_id": "CARD_EarthQuake",
        "name_zh": "山岳镇邪印",
        "tag_zh": "【土行·保留破防】重压破韧",
        "element": "EARTH",
        "cost": 2,
        "target": "ALL_ENEMIES",
        "damage": 11,
        "shield": 10,
        "draw": 0,
        "energy_gain": 0,
        "apply_status": "MARK_EARTH",
        "break_power": 2,
        "retain": True,
        "temper_mult": 1.0,
        "desc_zh": "【保留】全体11土伤+10护盾+破防值×2！\n专门留到敌方蓄力重击时破防打断！",
        "starter_count": 0,
    },
]


def _font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    path = FONT_BOLD_PATH if bold else FONT_REG_PATH
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


def _height_to_normal(height: np.ndarray, strength: float = 3.2) -> Image.Image:
    """Convert a 2D float heightmap [0..1] into a crisp UE tangent-space RGB Normal Map."""
    h = np.asarray(height, dtype=np.float32)
    dx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * np.float32(strength)
    dy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * np.float32(strength)
    inv_len = np.float32(1.0) / np.sqrt(dx * dx + dy * dy + np.float32(1.0))
    rgb = np.empty((h.shape[0], h.shape[1], 3), dtype=np.uint8)
    rgb[..., 0] = np.clip((-dx * inv_len * np.float32(0.5) + np.float32(0.5)) * np.float32(255.0), 0, 255).astype(np.uint8)
    rgb[..., 1] = np.clip((-dy * inv_len * np.float32(0.5) + np.float32(0.5)) * np.float32(255.0), 0, 255).astype(np.uint8)
    rgb[..., 2] = np.clip((inv_len * np.float32(0.5) + np.float32(0.5)) * np.float32(255.0), 0, 255).astype(np.uint8)
    return Image.fromarray(rgb, mode="RGB")


def _height_to_rgb_u8(h: np.ndarray, base: tuple[float, float, float], scale: tuple[float, float, float]) -> np.ndarray:
    rgb = np.empty((h.shape[0], h.shape[1], 3), dtype=np.uint8)
    for c in range(3):
        rgb[..., c] = np.clip(np.float32(base[c]) + h * np.float32(scale[c]), 0, 255).astype(np.uint8)
    return rgb


def generate_pbr_material_maps(root: Path) -> dict[str, str]:
    """Generate 4 seamless procedural PBR Albedo + Normal texture pairs for UE 5.9 materials."""
    out: dict[str, str] = {}
    size = 512
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    rng = np.random.default_rng(2026)

    # 1. Aged Dark Walnut Wood Grain
    u = xx * np.float32(2.0 * math.pi / size)
    v = yy * np.float32(2.0 * math.pi / size)
    warp = np.float32(0.35) * np.sin(u * np.float32(2.0) + np.sin(v * np.float32(3.0))) + np.float32(0.15) * np.sin(
        u * np.float32(5.0) - v * np.float32(2.0)
    )
    rings = np.sin((v * np.float32(14.0)) + warp * np.float32(8.0)) * np.float32(0.5) + np.float32(0.5)
    fine = rng.standard_normal((size, size), dtype=np.float32) * np.float32(0.06)
    plank_seam = ((yy % np.float32(128.0)) < np.float32(3.0)).astype(np.float32) * np.float32(-0.45)
    wood_h = np.clip(rings * np.float32(0.65) + np.float32(0.25) + fine + plank_seam, 0.0, 1.0)
    p_wa = root / "T_PBR_Wood_Albedo.png"
    p_wn = root / "T_PBR_Wood_Normal.png"
    Image.fromarray(_height_to_rgb_u8(wood_h, (36, 22, 14), (34, 22, 14))).save(p_wa)
    _height_to_normal(wood_h, strength=1.4).save(p_wn)
    out["PBR_WOOD_A"] = str(p_wa)
    out["PBR_WOOD_N"] = str(p_wn)
    del warp, rings, fine, plank_seam, wood_h

    # 2. Hand-Hammered Aged Brass (dimpled forge metal!)
    brass_h = np.full((size, size), 0.6, dtype=np.float32)
    for _ in range(260):
        cx = np.float32(rng.uniform(0, size))
        cy = np.float32(rng.uniform(0, size))
        rad = np.float32(rng.uniform(12.0, 34.0))
        dx = np.minimum(np.abs(xx - cx), np.float32(size) - np.abs(xx - cx))
        dy = np.minimum(np.abs(yy - cy), np.float32(size) - np.abs(yy - cy))
        d2 = (dx * dx + dy * dy) / (rad * rad)
        dent = np.clip(np.float32(1.0) - d2, 0.0, 1.0)
        brass_h -= dent * np.float32(0.08)
    brass_h = np.clip(brass_h + rng.standard_normal((size, size), dtype=np.float32) * np.float32(0.025), 0.0, 1.0)
    p_ba = root / "T_PBR_Brass_Albedo.png"
    p_bn = root / "T_PBR_Brass_Normal.png"
    Image.fromarray(_height_to_rgb_u8(brass_h, (168, 120, 48), (74, 64, 34))).save(p_ba)
    _height_to_normal(brass_h, strength=1.8).save(p_bn)
    out["PBR_BRASS_A"] = str(p_ba)
    out["PBR_BRASS_N"] = str(p_bn)
    del brass_h

    # 3. Carved Dungeon Masonry Stone
    brick_h = np.full((size, size), 0.72, dtype=np.float32)
    row_idx = (yy // np.float32(64.0)).astype(np.int32)
    x_shift = (xx + (row_idx % 2).astype(np.float32) * np.float32(64.0)) % np.float32(128.0)
    y_in = yy % np.float32(64.0)
    mortar = (x_shift < np.float32(5.0)) | (y_in < np.float32(5.0))
    brick_h[mortar] = np.float32(0.12)
    stone_noise = (
        np.float32(0.10) * np.sin(u * np.float32(7.0) + v * np.float32(5.0))
        + np.float32(0.08) * np.cos(u * np.float32(13.0) - v * np.float32(11.0))
        + rng.standard_normal((size, size), dtype=np.float32) * np.float32(0.05)
    )
    stone_h = np.clip(brick_h + stone_noise, 0.0, 1.0)
    p_sa = root / "T_PBR_Stone_Albedo.png"
    p_sn = root / "T_PBR_Stone_Normal.png"
    Image.fromarray(_height_to_rgb_u8(stone_h, (46, 52, 60), (44, 48, 52))).save(p_sa)
    _height_to_normal(stone_h, strength=6.5).save(p_sn)
    out["PBR_STONE_A"] = str(p_sa)
    out["PBR_STONE_N"] = str(p_sn)
    del brick_h, row_idx, x_shift, y_in, mortar, stone_noise, stone_h

    # 4. Woven Medieval Cloak Fabric
    weave = (
        (np.sin(xx * np.float32(0.55)) * np.sin(yy * np.float32(0.55))) * np.float32(0.22)
        + np.float32(0.55)
        + rng.standard_normal((size, size), dtype=np.float32) * np.float32(0.04)
    )
    cloth_h = np.clip(weave, 0.0, 1.0)
    p_ca = root / "T_PBR_Cloth_Albedo.png"
    p_cn = root / "T_PBR_Cloth_Normal.png"
    Image.fromarray(_height_to_rgb_u8(cloth_h, (182, 176, 168), (44, 42, 40))).save(p_ca)
    _height_to_normal(cloth_h, strength=3.6).save(p_cn)
    out["PBR_CLOTH_A"] = str(p_ca)
    out["PBR_CLOTH_N"] = str(p_cn)

    return out


def _draw_vertical_gradient(
    img: Image.Image, top: tuple[int, int, int], bot: tuple[int, int, int]
) -> None:
    w, h = img.size
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        c = (
            int(top[0] + (bot[0] - top[0]) * t),
            int(top[1] + (bot[1] - top[1]) * t),
            int(top[2] + (bot[2] - top[2]) * t),
        )
        draw.line([(0, y), (w, y)], fill=c)


_VFX_ART_CACHE: dict[str, Image.Image] = {}


def _load_vfx_card_backdrop(element: str) -> Image.Image | None:
    """Load real Nano Banana Chinese Gongbi VFX art to composite inside card art windows."""
    key_map = {
        "FIRE": "T_VFX_SlashFire.png",
        "METAL": "T_VFX_SlashMetal.png",
        "ELECTRO": "T_VFX_SlashMetal.png",
        "WOOD": "T_VFX_SlashWoodWater.png",
        "WATER": "T_VFX_SlashWoodWater.png",
        "FROST": "T_VFX_SlashWoodWater.png",
        "EARTH": "T_VFX_BaguaShield.png",
        "BRASS": "T_VFX_BaguaShield.png",
        "PACT_GOLD": "T_VFX_BaguaShield.png",
    }
    fname = key_map.get(element, "T_VFX_SlashMetal.png")
    if fname not in _VFX_ART_CACHE:
        p = Path("D:/Workspace/AegisForge/ue5_rift_echoes/RawAssets/TabletopArt") / fname
        if p.is_file():
            try:
                _VFX_ART_CACHE[fname] = Image.open(p).convert("RGBA")
            except Exception:
                return None
    return _VFX_ART_CACHE.get(fname)


def _paint_card_illustration(card_id: str, element: str, accent: tuple[int, int, int], glow: tuple[int, int, int]) -> Image.Image:
    """Paint a museum-grade Chinese Gongbi ink-wash + Nano Banana luminous VFX card illustration (428x322)."""
    w, h = 428, 322
    seed = sum(ord(ch) * (i + 3) for i, ch in enumerate(card_id))
    rng = random.Random(seed)
    base = Image.new("RGBA", (w, h), (14, 11, 10, 255))

    # 1. Layered Moonlit Ink-Wash Mountain Silhouette Backdrop (远山墨韵 + 幽月)
    bg_draw = ImageDraw.Draw(base)
    moon_x = rng.randint(110, 318)
    moon_y = rng.randint(62, 110)
    bg_draw.ellipse([moon_x - 44, moon_y - 44, moon_x + 44, moon_y + 44], fill=(*glow, 48))
    bg_draw.ellipse([moon_x - 28, moon_y - 28, moon_x + 28, moon_y + 28], fill=(250, 240, 206, 92))
    # Distant misty ink mountain ridges
    for layer_i, (base_y, amp, alpha_m) in enumerate([(220, 48, 120), (255, 36, 175)]):
        pts = [(0, h)]
        for x in range(0, w + 24, 24):
            y = int(base_y - abs(math.sin((x + seed * 7 + layer_i * 80) * 0.014)) * amp - math.cos(x * 0.032 + layer_i) * 14)
            pts.append((x, y))
        pts.append((w, h))
        bg_draw.polygon(pts, fill=(10 + layer_i * 6, 9 + layer_i * 5, 12 + layer_i * 5, alpha_m))

    # Radial atmospheric element halo
    cx, cy = w // 2, h // 2
    glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow_layer)
    for r, alpha in [(185, 62), (132, 92), (82, 130)]:
        gdraw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*accent, alpha))
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=22))
    base = Image.alpha_composite(base, glow_layer)

    # 2. Composite REAL Nano Banana Chinese Gongbi VFX Artwork with unique per-card framing & angle!
    vfx_src = _load_vfx_card_backdrop(element)
    if vfx_src is not None:
        angle = (seed % 7 - 3) * 14
        rot_vfx = vfx_src.resize((400, 400), Image.Resampling.BILINEAR).rotate(angle, resample=Image.Resampling.BILINEAR)
        # Tint subtly for WOOD vs WATER differentiation
        if element == "WOOD":
            r_c, g_c, b_c, a_c = rot_vfx.split()
            g_c = g_c.point(lambda v: min(255, int(v * 1.18)))
            r_c = r_c.point(lambda v: int(v * 0.78))
            rot_vfx = Image.merge("RGBA", (r_c, g_c, b_c, a_c))
        elif element in {"WATER", "FROST"}:
            r_c, g_c, b_c, a_c = rot_vfx.split()
            b_c = b_c.point(lambda v: min(255, int(v * 1.20)))
            r_c = r_c.point(lambda v: int(v * 0.72))
            rot_vfx = Image.merge("RGBA", (r_c, g_c, b_c, a_c))
        elif element == "PACT_GOLD":
            r_c, g_c, b_c, a_c = rot_vfx.split()
            r_c = r_c.point(lambda v: min(255, int(v * 1.25)))
            g_c = g_c.point(lambda v: min(255, int(v * 1.05)))
            b_c = b_c.point(lambda v: int(v * 0.60))
            rot_vfx = Image.merge("RGBA", (r_c, g_c, b_c, a_c))
        ox = (w - 400) // 2 + rng.randint(-12, 12)
        oy = (h - 400) // 2 + rng.randint(-10, 10)
        vfx_canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        vfx_canvas.paste(rot_vfx, (ox, oy), rot_vfx)
        base = Image.alpha_composite(base, vfx_canvas)

    # 3. Calligraphic Ink-Gold Brush Strokes, Traditional Seal Stamp (朱砂五行印) & Gold Foil Sparks!
    fg = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(fg)
    draw.ellipse([cx - 134, cy - 134, cx + 134, cy + 134], outline=(*glow, 72), width=2)
    # Sweeping dynamic calligraphic sword/cloud arcs
    for k in range(2):
        a0 = (seed * 37 + k * 145) % 360
        draw.arc([cx - 155 + k * 18, cy - 118 + k * 12, cx + 155 - k * 18, cy + 118 - k * 12], a0, a0 + 130, fill=(*glow, 185), width=5 - k)

    # Gold-foil Xuan paper flecks (洒金宣纸火花)
    for _ in range(42):
        px, py = rng.randint(14, w - 14), rng.randint(14, h - 14)
        pr = rng.randint(1, 4)
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(*glow, rng.randint(110, 240)))

    # Traditional Chinese Cinnabar Red Element Seal Stamp (朱砂五行印章) at bottom-right of illustration!
    elem_seal = {"METAL": "金", "WOOD": "木", "WATER": "水", "FIRE": "火", "EARTH": "土", "PACT_GOLD": "玄"}.get(element, "道")
    draw.rounded_rectangle([w - 64, h - 64, w - 14, h - 14], radius=6, fill=(176, 36, 28, 228), outline=(248, 206, 126, 240), width=2)
    draw.text((w - 53, h - 59), elem_seal, font=_font(32, True), fill=(255, 242, 212, 255))

    bloom = fg.filter(ImageFilter.GaussianBlur(radius=4))
    combined = Image.alpha_composite(base, bloom)
    combined = Image.alpha_composite(combined, fg)
    return combined.convert("RGB")


def render_card_png(card: dict[str, Any], out_path: Path) -> Path:
    """Render one crisp 512x768 painterly fantasy tabletop card face PNG with Chinese text."""
    w, h = 512, 768
    pal = ELEMENT_PALETTES.get(card["element"], ELEMENT_PALETTES["BRASS"])
    img = Image.new("RGB", (w, h), pal["bg_bot"])
    _draw_vertical_gradient(img, pal["bg_top"], pal["bg_bot"])
    draw = ImageDraw.Draw(img)

    # Outer beveled hammered-brass frame + corner rivets
    draw.rectangle([8, 8, w - 8, h - 8], outline=pal["trim"], width=10)
    draw.rectangle([22, 22, w - 22, h - 22], outline=pal["glow"], width=2)
    for rx, ry in [(22, 22), (w - 22, 22), (22, h - 22), (w - 22, h - 22)]:
        draw.ellipse([rx - 10, ry - 10, rx + 10, ry + 10], fill=pal["trim"], outline=pal["glow"], width=2)

    # Paste layered painterly illustration inside framed art window (compact 284px tall so text gets HUGE room!)
    art = _paint_card_illustration(card["card_id"], card["element"], pal["accent"], pal["glow"]).resize(
        (w - 84, 282), Image.Resampling.BILINEAR
    )
    img.paste(art, (42, 102))
    draw.rectangle([42, 102, w - 42, 384], outline=pal["trim"], width=5)

    # Header ribbon + GIANT crisp card title (50pt bold!)
    draw.rounded_rectangle([114, 18, w - 24, 96], radius=10, fill=(20, 14, 10), outline=pal["trim"], width=4)
    title_str = str(card["name_zh"])
    t_size = 50 if len(title_str) <= 6 else (42 if len(title_str) <= 8 else 36)
    draw.text((130, 26 if t_size >= 48 else 32), title_str, font=_font(t_size, True), fill=(255, 245, 218))

    # Top-left sculpted energy gem with GIANT 64pt readable cost number
    draw.ellipse([10, 8, 122, 120], fill=pal["accent"], outline=(255, 248, 214), width=6)
    draw.ellipse([26, 20, 66, 44], fill=(255, 255, 245))
    draw.text((44, 24), str(card["cost"]), font=_font(64, True), fill=(18, 12, 8))

    # Sub-type brass plaque (30pt bold!)
    draw.rectangle([34, 392, w - 34, 446], fill=(28, 19, 14), outline=pal["trim"], width=3)
    tag_str = str(card["tag_zh"])
    tag_size = 30 if len(tag_str) <= 13 else 24
    draw.text((48, 401 if tag_size >= 28 else 405), tag_str, font=_font(tag_size, True), fill=pal["glow"])

    # Warm high-contrast parchment rules panel with GIANT 33pt bold Chinese rules text
    draw.rounded_rectangle([32, 454, w - 32, h - 28], radius=14, fill=(250, 240, 218), outline=pal["trim"], width=4)
    draw.rounded_rectangle([38, 460, w - 38, h - 34], radius=10, outline=(206, 182, 142), width=2)
    wrapped_lines: list[str] = []
    for raw_ln in str(card["desc_zh"]).split("\n"):
        s = raw_ln.strip()
        while len(s) > 13:
            wrapped_lines.append(s[:13])
            s = s[13:]
        if s:
            wrapped_lines.append(s)
    y = 474
    r_font_size = 33 if len(wrapped_lines) <= 3 else 28
    r_step = 46 if len(wrapped_lines) <= 3 else 39
    for line in wrapped_lines[:4]:
        draw.text((48, y), line, font=_font(r_font_size, True), fill=(20, 14, 10))
        y += r_step

    # Bottom GIANT stat badge strip (33pt bold!)
    stats = []
    if card.get("damage", 0) > 0:
        stats.append(f"攻击 {card['damage']}")
    if card.get("shield", 0) > 0:
        stats.append(f"护盾 +{card['shield']}")
    if card.get("draw", 0) > 0:
        stats.append(f"抽牌 +{card['draw']}")
    if card.get("energy_gain", 0) > 0:
        stats.append(f"能量 +{card['energy_gain']}")
    if stats:
        draw.rounded_rectangle([42, h - 108, w - 42, h - 42], radius=10, fill=(30, 20, 14), outline=pal["trim"], width=3)
        stat_str = " | ".join(stats)
        s_size = 33 if len(stat_str) <= 13 else 27
        draw.text((58, h - 98 if s_size >= 30 else h - 94), stat_str, font=_font(s_size, True), fill=(255, 226, 126))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    return out_path


def render_card_back_png(out_path: Path) -> Path:
    w, h = 512, 768
    img = Image.new("RGB", (w, h), (24, 16, 12))
    _draw_vertical_gradient(img, (48, 32, 20), (18, 12, 9))
    draw = ImageDraw.Draw(img)
    draw.rectangle([12, 12, w - 12, h - 12], outline=(224, 172, 76), width=9)
    draw.rectangle([30, 30, w - 30, h - 30], outline=(156, 114, 52), width=3)
    cx, cy = w // 2, h // 2
    for r in (166, 130, 82):
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(232, 182, 86), width=4)
    draw.text((cx - 86, cy - 26), "裂隙契约", font=_font(42, True), fill=(248, 210, 118))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    return out_path


def render_table_playmat_png(out_path: Path) -> Path:
    """Render a rich 1024x1024 stitched-leather & inlaid-brass alchemy tabletop playmat with vignette."""
    w, h = 1024, 1024
    sw, sh = 256, 256
    yy, xx = np.ogrid[0:sh, 0:sw]
    yy = yy.astype(np.float32)
    xx = xx.astype(np.float32)
    rng = np.random.default_rng(77)

    dist = np.sqrt(((xx - sw / 2) / (sw / 2)) ** 2 + ((yy - sh / 2) / (sh / 2)) ** 2)
    vig = np.clip(np.float32(1.18) - dist * np.float32(0.62), np.float32(0.36), np.float32(1.15))
    grain = (
        np.sin(yy * np.float32(0.55) + np.sin(xx * np.float32(0.12)) * np.float32(2.0)) * np.float32(6.0)
        + rng.normal(0.0, 3.5, (sh, sw)).astype(np.float32)
    )
    r = np.clip((np.float32(64.0) + grain) * vig, 14, 130).astype(np.uint8)
    g = np.clip((np.float32(42.0) + grain * np.float32(0.7)) * vig, 10, 92).astype(np.uint8)
    b = np.clip((np.float32(28.0) + grain * np.float32(0.5)) * vig, 8, 66).astype(np.uint8)
    img = Image.fromarray(np.stack([r, g, b], axis=-1), mode="RGB").resize((w, h), Image.Resampling.BILINEAR)
    draw = ImageDraw.Draw(img)

    # Subtle wood plank seams
    for y in range(64, h, 96):
        draw.line([(0, y), (w, y)], fill=(20, 13, 9), width=3)

    # Double ornate inlaid-brass borders + corner brackets
    draw.rectangle([32, 32, w - 32, h - 32], outline=(212, 160, 72), width=9)
    draw.rectangle([54, 54, w - 54, h - 54], outline=(144, 104, 48), width=3)
    for bx, by in [(32, 32), (w - 92, 32), (32, h - 92), (w - 92, h - 92)]:
        draw.rectangle([bx, by, bx + 60, by + 60], fill=(168, 122, 52), outline=(242, 200, 108), width=3)

    # Central alchemy forge compass
    cx, cy = w // 2, h // 2
    for rad, width in [(268, 6), (226, 2), (146, 4), (56, 3)]:
        draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=(206, 154, 70), width=width)
    for deg in range(0, 360, 30):
        a = math.radians(deg)
        r0 = 146 if deg % 60 == 0 else 226
        draw.line([(cx + math.cos(a) * r0, cy + math.sin(a) * r0), (cx + math.cos(a) * 268, cy + math.sin(a) * 268)], fill=(176, 130, 58), width=3)

    # Glowing Hero & Enemy summoning rune rings
    for zx, zy, col in [(250, 520, (96, 194, 224)), (730, 365, (218, 78, 58)), (730, 675, (218, 78, 58))]:
        draw.ellipse([zx - 102, zy - 102, zx + 102, zy + 102], outline=col, width=6)
        draw.ellipse([zx - 78, zy - 78, zx + 78, zy + 78], outline=(214, 162, 74), width=3)
        draw.ellipse([zx - 50, zy - 50, zx + 50, zy + 50], outline=col, width=2)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    return out_path


def _draw_guofeng_ornate_box(
    img: Image.Image,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    top_col: tuple[int, int, int, int],
    bot_col: tuple[int, int, int, int],
    gold_col: tuple[int, int, int, int] = (232, 186, 94, 255),
    inner_col: tuple[int, int, int, int] = (158, 118, 54, 210),
    corner_len: int = 18,
    scroll_rollers: bool = False,
) -> None:
    """Draw a high-craft Chinese dark-lacquer & gilded-bronze filigree UI box (回字纹鎏金包角 + 漆木渐变)."""
    draw = ImageDraw.Draw(img)
    w_box = max(1, x1 - x0)
    h_box = max(1, y1 - y0)

    # Soft outer drop shadow
    draw.rounded_rectangle([x0 + 3, y0 + 4, x1 + 3, y1 + 5], radius=10, fill=(0, 0, 0, 125))

    # Vertical lacquer gradient fill
    grad = Image.new("RGBA", (w_box, h_box), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for row in range(h_box):
        t = row / max(1, h_box - 1)
        r = int(top_col[0] + (bot_col[0] - top_col[0]) * t)
        g = int(top_col[1] + (bot_col[1] - top_col[1]) * t)
        b = int(top_col[2] + (bot_col[2] - top_col[2]) * t)
        a = int(top_col[3] + (bot_col[3] - top_col[3]) * t)
        # Subtle silk-grain modulation every 3px
        if row % 3 == 0:
            r = min(255, r + 4)
            g = min(255, g + 3)
            b = min(255, b + 2)
        gd.line([(0, row), (w_box, row)], fill=(r, g, b, a))
    # Top luminous lacquer highlight band
    gd.rectangle([4, 2, w_box - 4, max(4, h_box // 6)], fill=(255, 240, 200, 18))

    mask = Image.new("L", (w_box, h_box), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w_box - 1, h_box - 1], radius=8, fill=255)
    img.paste(grad, (x0, y0), mask)

    # Outer & inset double gilded borders
    draw.rounded_rectangle([x0, y0, x1, y1], radius=8, outline=gold_col, width=3)
    draw.rounded_rectangle([x0 + 5, y0 + 5, x1 - 5, y1 - 5], radius=5, outline=inner_col, width=1)

    # Traditional Chinese gilded corner fretwork brackets (回字纹鎏金包角)
    cl = min(corner_len, w_box // 4, h_box // 3)
    hl = max(4, cl // 2)
    bright_gold = (255, 224, 144, 255)
    # Top-left
    draw.line([(x0 + 2, y0 + cl), (x0 + 2, y0 + 2), (x0 + cl, y0 + 2)], fill=bright_gold, width=3)
    draw.line([(x0 + 7, y0 + hl + 4), (x0 + 7, y0 + 7), (x0 + hl + 4, y0 + 7)], fill=gold_col, width=2)
    # Top-right
    draw.line([(x1 - cl, y0 + 2), (x1 - 2, y0 + 2), (x1 - 2, y0 + cl)], fill=bright_gold, width=3)
    draw.line([(x1 - hl - 4, y0 + 7), (x1 - 7, y0 + 7), (x1 - 7, y0 + hl + 4)], fill=gold_col, width=2)
    # Bottom-left
    draw.line([(x0 + 2, y1 - cl), (x0 + 2, y1 - 2), (x0 + cl, y1 - 2)], fill=bright_gold, width=3)
    draw.line([(x0 + 7, y1 - hl - 4), (x0 + 7, y1 - 7), (x0 + hl + 4, y1 - 7)], fill=gold_col, width=2)
    # Bottom-right
    draw.line([(x1 - cl, y1 - 2), (x1 - 2, y1 - 2), (x1 - 2, y1 - cl)], fill=bright_gold, width=3)
    draw.line([(x1 - hl - 4, y1 - 7), (x1 - 7, y1 - 7), (x1 - 7, y1 - hl - 4)], fill=gold_col, width=2)

    # Optional carved rosewood scroll rollers (书画紫檀卷轴两端)
    if scroll_rollers:
        for rx in (x0 - 8, x1 - 4):
            draw.rounded_rectangle([rx, y0 - 4, rx + 12, y1 + 4], radius=5, fill=(78, 38, 22, 255), outline=bright_gold, width=2)
            draw.ellipse([rx + 1, y0 - 8, rx + 11, y0 + 2], fill=gold_col, outline=(255, 240, 180, 255), width=1)
            draw.ellipse([rx + 1, y1 - 2, rx + 11, y1 + 8], fill=gold_col, outline=(255, 240, 180, 255), width=1)


def generate_guofeng_ui_frames(output_dir: Path) -> dict[str, str]:
    """Generate ornate Chinese dark-lacquer, Xuan-paper & gilded-bronze UI frames for UE 5.9 HUD."""
    frames: dict[str, str] = {}
    specs = [
        # (name, w, h, top_col, bot_col, gold_col, corner_len, scroll_rollers)
        ("UI_Frame_TopBar", 1280, 86, (26, 17, 13, 242), (12, 8, 7, 246), (228, 180, 88, 255), 22, False),
        ("UI_Frame_EnemyPlaque", 320, 118, (30, 18, 16, 242), (14, 9, 9, 246), (220, 168, 82, 255), 16, False),
        ("UI_Frame_Panel", 620, 360, (28, 19, 15, 244), (13, 9, 8, 248), (236, 190, 96, 255), 28, True),
        ("UI_Frame_HexCard", 360, 290, (34, 18, 44, 246), (14, 9, 22, 250), (228, 174, 255, 255), 22, False),
        ("UI_Frame_Tutorial", 760, 114, (36, 24, 15, 244), (18, 12, 9, 248), (246, 202, 102, 255), 20, True),
        ("UI_Btn_Gold", 240, 62, (124, 72, 24, 248), (64, 34, 12, 252), (248, 206, 108, 255), 14, False),
        ("UI_Btn_Crimson", 240, 62, (132, 34, 24, 248), (68, 16, 14, 252), (244, 188, 94, 255), 14, False),
        ("UI_Btn_Jade", 240, 62, (24, 92, 78, 248), (12, 46, 42, 252), (112, 236, 198, 255), 14, False),
        ("UI_Btn_Purple", 240, 62, (98, 34, 128, 248), (48, 16, 68, 252), (224, 154, 255, 255), 14, False),
        ("UI_Btn_Dark", 240, 62, (36, 28, 24, 232), (18, 14, 13, 238), (146, 118, 76, 190), 12, False),
    ]
    for name, w, h, tc, bc, gc, cl, rollers in specs:
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        pad_x = 14 if rollers else 5
        pad_y = 10 if rollers else 5
        _draw_guofeng_ornate_box(img, pad_x, pad_y, w - pad_x, h - pad_y, tc, bc, gold_col=gc, corner_len=cl, scroll_rollers=rollers)
        # Decorative center diamond crest on TopBar & Tutorial & Panel
        draw = ImageDraw.Draw(img)
        if name in {"UI_Frame_TopBar", "UI_Frame_Panel", "UI_Frame_Tutorial"}:
            cx = w // 2
            draw.polygon([(cx, pad_y - 3), (cx + 12, pad_y + 4), (cx, pad_y + 11), (cx - 12, pad_y + 4)], fill=gc, outline=(255, 242, 192, 255))
        if name == "UI_Frame_EnemyPlaque":
            # Subtle cinnabar red seal accent dot at top-left
            draw.rounded_rectangle([14, 14, 22, 34], radius=2, fill=(196, 46, 36, 230))
        p = output_dir / f"{name}.png"
        img.save(p, "PNG")
        frames[name] = str(p)
    return frames


def render_hud_banner_png(text: str, subtext: str, accent: tuple[int, int, int], out_path: Path) -> Path:
    """Render an ornate Chinese antique scroll banner PNG cleanly fitted inside 760x124."""
    w, h = 760, 124
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    _draw_guofeng_ornate_box(
        img,
        16,
        12,
        w - 16,
        h - 12,
        (34, 22, 15, 244),
        (16, 10, 8, 248),
        gold_col=(*accent, 255),
        inner_col=(accent[0] // 2 + 50, accent[1] // 2 + 40, accent[2] // 2 + 20, 210),
        corner_len=20,
        scroll_rollers=True,
    )
    draw = ImageDraw.Draw(img)
    f1 = _font(28, True)
    f2 = _font(20, True)
    b1 = draw.textbbox((0, 0), text, font=f1)
    b2 = draw.textbbox((0, 0), subtext, font=f2)
    draw.text(((w - (b1[2] - b1[0])) // 2, 24), text, font=f1, fill=(255, 240, 192, 255))
    draw.text(((w - (b2[2] - b2[0])) // 2, 68), subtext, font=f2, fill=(228, 214, 186, 255))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    return out_path


def generate_all_tabletop_art(output_dir: str | Path) -> dict[str, str]:
    """Generate all painterly card PNGs, playmat, ornate Guofeng UI frames, Chinese banners, AND 4 PBR maps."""
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, str] = {}
    for card in CARD_CATALOG:
        p = render_card_png(card, root / f"T_{card['card_id']}.png")
        manifest[card["card_id"]] = str(p)
    manifest["CARD_BACK"] = str(render_card_back_png(root / "T_CardBack.png"))
    manifest["TABLE_PLAYMAT"] = str(render_table_playmat_png(root / "T_TablePlaymat.png"))
    manifest.update(generate_pbr_material_maps(root))
    manifest.update(generate_guofeng_ui_frames(root))

    banners = [
        ("UI_Banner_Guide", "《聊斋志异 · 五行铸剑》相生×2暴击 · 相克破防！", "相生:木→火→土→金→水→木 | 相克:金克木克土克水克火克金 | U打铁升剑 · E铁砧大招", (232, 182, 86)),
        ("UI_Banner_Quench", "☯️ 五行相生 ×2.0 天地共鸣！能量 +1！", "木生火·火生土·土生金·金生水·水生木，顺生连招爆发并返还能量！", (248, 162, 56)),
        ("UI_Banner_Superconduct", "⚔️ 五行相克 · 破甲诛邪 ×1.85！能量 +1！", "金克木·木克土·土克水·水克火·火克金，精准克制击溃敌军护盾！", (82, 218, 255)),
        ("UI_Banner_Overdrive", "🌋☯️ 八卦天罚 · 五行过载爆发！全屏毁灭打击！", "连击倍率拉满，五行真气席卷整个古风玄阵牌桌！", (255, 196, 62)),
        ("UI_Banner_AIGC_Forged", "✨ AI Agent 实时造牌完成！已通过100局CRN平衡仿真", "受限DSL编译 → 防永动机校验 → 实时生成五行神卡并洗入你的手牌！", (255, 216, 88)),
        ("UI_Banner_Fusion", "⚗️ AI 双卡融合成功！全新太极神卡已注入手牌！", "两张五行手牌融合成破防×2双行金卡，经CRN平衡校准并实时重绘卡面！", (255, 202, 74)),
        ("UI_Banner_Break", "💥 五行相克破防 · BREAK 硬直！敌方必杀被打断！", "敌方本回合跳过攻击、承受 1.5倍 易伤，并立刻返还 +1 能量与矿石！", (255, 168, 48)),
        ("UI_Banner_Reward", "🏆 斩妖胜利 · 点击挑选一张五行秘籍或太极言灵卡", "AI导演已动态调权下一波妖魔，选中新卡继续闯关！", (242, 194, 86)),
        ("UI_Banner_MapChoice", "🗺️ 秘境岔路抉择 · 选择你的下一站机缘", "左路【玄铁神铸坊】: +1能量上限+AI造牌 | 右路【灵泉淬锋台】: 回35血+全卡强化", (244, 198, 92)),
        ("UI_Banner_BossEnrage", "🔥👻 黑山老妖进入二阶段妖化狂暴！", "幽冥鬼火护盾 +30 已激活！四面招魂黑幡齐动，蓄力释放镇魂重锤！", (255, 88, 42)),
        ("UI_Banner_HexDrop", "💎 海克斯棱彩强化降临 · 三选一质变词条！", "英雄升级或斩妖惊喜掉落海克斯核心，任选 1 项永久改变你的五行流派！", (196, 122, 255)),
        ("UI_Banner_WeaponForge", "⚒️ 锻造大师 · 古风汉剑神铸进阶成功！", "手中 3D 神剑已进化发光！全卡伤害飙升并解锁全新五行剑气特效！", (255, 194, 62)),
        ("UI_Banner_Victory", "👑 斩妖功成 · 黑山老妖已伏诛，兰若重见天日！", "按 R 键或点击右下角按钮立即开启新一轮聊斋除魔", (110, 226, 138)),
        ("UI_Banner_Defeat", "💀 真气耗尽 · 本轮秘境试炼终止", "按 R 键或点击右下角按钮立刻重整卡组再战", (220, 74, 68)),
    ]
    for bid, title, sub, col in banners:
        p = render_hud_banner_png(title, sub, col, root / f"{bid}.png")
        manifest[bid] = str(p)
    return manifest
