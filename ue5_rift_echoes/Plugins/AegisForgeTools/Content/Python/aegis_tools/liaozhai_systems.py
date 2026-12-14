"""Pure-Python Core Gameplay Systems for《聊斋志异 · 五行铸剑》Golden Roguelike Overhaul.

Provides:
- 3 Starter Daoist Archetypes (剑修 / 符师 / 鬼道)
- 6 Calamity Difficulty Tiers (0劫·凡尘 .. 5劫·炼狱)
- 10-Layer Slay-the-Spire Branching Act Map DAG Generator (Combat / Elite / Shop / Event / Rest / Boss)
- Single-Card Upgrade (+1 精炼) & Lanruo Black-Market Shop Inventory Generator
- Golden Roguelike Combat Constants (First-Strike Sword Intent, Tightened Combo/WuXing Multipliers)
"""

from __future__ import annotations

import copy
import random
from typing import Any

# First-Strike Sword Intent bonus (applies ONLY to the 1st attack card played each turn -> tactical ordering!)
FIRST_STRIKE_WEAPON_BONUS = [0, 5, 10, 16, 22, 30]

ARCHETYPES: list[dict[str, Any]] = [
    {
        "id": "SWORD",
        "name": "剑修 · 龙泉疾影",
        "badge": "【金火快攻 · 0费循环】",
        "hp": 80,
        "gold": 65,
        "relic": {"id": "SWORD_MIND", "name": "剑意通明 (每回合首张金/火牌+4伤)", "flash": 0.0},
        "desc1": "主打0费疾刺、多段剑舞与连击过牌，爆发节奏凌厉。",
        "desc2": "起手含【青萍疾刺】【万剑归元舞】【离火焚天斩】。",
        "tint": "GOLD",
        "deck": [
            "CARD_EmberSlash", "CARD_EmberSlash", "CARD_BronzeArc", "CARD_SwiftBlade",
            "CARD_SwordDance", "CARD_ClockShield", "CARD_FrostJar", "CARD_AnvilTemper",
        ],
    },
    {
        "id": "TALISMAN",
        "name": "符师 · 八卦镇岳",
        "badge": "【盾反镇压 · 保留控场】",
        "hp": 92,
        "gold": 65,
        "relic": {"id": "TAIJI_MIRROR", "name": "太极护心镜 (每战开局+10护盾)", "flash": 0.0},
        "desc1": "主打高额护盾反震、护盾转伤与【保留】关键牌控场。",
        "desc2": "起手含【太极震岳掌】【八门金锁镜】【青冥守心诀】。",
        "tint": "JADE",
        "deck": [
            "CARD_ClockShield", "CARD_ClockShield", "CARD_ShieldSlam", "CARD_BaguaMirror",
            "CARD_JadeRetain", "CARD_FrostJar", "CARD_EmberSlash", "CARD_AnvilTemper",
        ],
    },
    {
        "id": "GHOST",
        "name": "鬼道 · 业火画皮",
        "badge": "【灼烧翻倍 · 燃血控行】",
        "hp": 78,
        "gold": 65,
        "relic": {"id": "GHOST_EMBER", "name": "幽冥火种 (敌方回合末自动+2灼烧)", "flash": 0.0},
        "desc1": "主打叠高【灼烧】翻倍引爆、卖血重斩与0费五行易象。",
        "desc2": "起手含【业火焚心印】【火上浇油诀】【血祭画皮刃】【五行易象符】。",
        "tint": "PURPLE",
        "deck": [
            "CARD_HellfireBrand", "CARD_HellfireBrand", "CARD_IgniteDouble", "CARD_BloodPactSlash",
            "CARD_FrostJar", "CARD_ClockShield", "CARD_AnvilTemper", "CARD_WuXingShift",
        ],
    },
]

CALAMITY_TIERS: list[dict[str, Any]] = [
    {"tier": 0, "name": "凡尘 · 0劫", "hp_mul": 1.00, "atk_mul": 1.00, "extra_shield": 0, "extra_stagger": 0, "desc": "标准黄金肉鸽难度 (CRN校准 52% 通关率)"},
    {"tier": 1, "name": "妖气 · 1劫", "hp_mul": 1.12, "atk_mul": 1.08, "extra_shield": 6, "extra_stagger": 0, "desc": "妖魔生命+12%、攻击+8%、额外+6护盾"},
    {"tier": 2, "name": "阴煞 · 2劫", "hp_mul": 1.24, "atk_mul": 1.15, "extra_shield": 10, "extra_stagger": 0, "desc": "妖魔生命+24%、攻击+15%、战后回血减半"},
    {"tier": 3, "name": "天劫 · 3劫", "hp_mul": 1.36, "atk_mul": 1.22, "extra_shield": 14, "extra_stagger": 1, "desc": "妖魔韧性+1、生命+36%、攻击+22%"},
    {"tier": 4, "name": "修罗 · 4劫", "hp_mul": 1.50, "atk_mul": 1.30, "extra_shield": 18, "extra_stagger": 1, "desc": "高难修罗试炼：妖魔生命+50%、攻击+30%"},
    {"tier": 5, "name": "炼狱 · 5劫", "hp_mul": 1.65, "atk_mul": 1.40, "extra_shield": 24, "extra_stagger": 1, "desc": "终极炼狱劫：黑山老妖二阶段+50鬼盾！"},
]

SHOP_RELIC_POOL: list[dict[str, Any]] = [
    {"id": "BRONZE_BAGUA", "name": "古铜八卦盘 (每回合八卦换牌额外+6盾)", "price": 85},
    {"id": "FOX_TAIL", "name": "九尾灵狐尾 (每回合首张0费牌额外抽1牌)", "price": 90},
    {"id": "CINNABAR_PEN", "name": "朱砂镇魂笔 (破防敌人额外造成14真伤)", "price": 95},
    {"id": "SOUL_LANTERN", "name": "兰若引魂灯 (每次触发五行反应回4生命)", "price": 90},
    {"id": "IRON_LOTUS", "name": "玄铁青莲座 (所有护盾牌额外+4护盾)", "price": 85},
]

NODE_TYPE_META: dict[str, dict[str, Any]] = {
    "COMBAT": {"label": "斩妖", "icon": "⚔", "tint": "CRIMSON", "desc": "普通妖魔战 · 获牌+铜钱+矿石"},
    "ELITE": {"label": "精英", "icon": "💀", "tint": "PURPLE", "desc": "高危精英战 · 高概率掉海克斯+重赏"},
    "SHOP": {"label": "黑市", "icon": "🏮", "tint": "GOLD", "desc": "兰若黑市 · 焚毁删牌 / 精炼+1 / 买秘宝"},
    "EVENT": {"label": "奇遇", "icon": "📜", "tint": "JADE", "desc": "《聊斋》奇遇 · 结契灵侍 / 因果抉择"},
    "REST": {"label": "灵泉", "icon": "🔥", "tint": "JADE", "desc": "灵泉淬锋 · 回复40%生命 或 免费精炼1张牌"},
    "BOSS": {"label": "老妖", "icon": "👹", "tint": "CRIMSON", "desc": "终局 BOSS · 《黑山老妖》百鬼夜行"},
}


def generate_10_layer_act_map(seed: int | None = None) -> list[list[dict[str, Any]]]:
    """Generate a 10-layer branching Slay-the-Spire Act Map DAG with guaranteed valid forward paths."""
    rng = random.Random(seed if seed is not None else random.randint(1, 999999))
    # 10 layers: fixed start & boss, rich branching middle layers!
    layer_templates: list[list[tuple[str, int]]] = [
        [("COMBAT", 0)],                                              # L1: Wave 0 Intro Fight
        [("COMBAT", 1), ("EVENT", 0)],                                # L2: Fight or Xiaoqian Event
        [("SHOP", 0), ("COMBAT", 1), ("EVENT", 1)],                   # L3: Black Market / Fight / Event
        [("ELITE", 2), ("REST", 0)],                                  # L4: Tree Demon Elite or Spring Rest
        [("COMBAT", 1), ("SHOP", 0), ("EVENT", 2)],                   # L5: Mid-run branching
        [("ELITE", 2), ("COMBAT", 2)],                                # L6: Tough mid-late fight
        [("REST", 0), ("SHOP", 0), ("EVENT", 3)],                     # L7: Build polish before late elites
        [("ELITE", 3), ("COMBAT", 3)],                                # L8: Dual-Elite gauntlet
        [("SHOP", 0), ("REST", 0)],                                   # L9: Final prep before Boss!
        [("BOSS", 4)],                                                # L10: Final Boss (Black Mountain Old Demon)
    ]

    layers: list[list[dict[str, Any]]] = []
    for li, specs in enumerate(layer_templates):
        # Shuffle non-fixed layers slightly for replay variety while preserving structure
        specs_copy = list(specs)
        if li in {2, 4, 6}:
            rng.shuffle(specs_copy)
        row: list[dict[str, Any]] = []
        for ni, (ntype, wave_ref) in enumerate(specs_copy):
            row.append(
                {
                    "id": f"L{li}_N{ni}",
                    "layer": li,
                    "col": ni,
                    "type": ntype,
                    "wave_ref": wave_ref,
                    "next_ids": [],
                    "visited": False,
                }
            )
        layers.append(row)

    # Wire clean non-crossing forward DAG edges between layer li and li+1
    for li in range(len(layers) - 1):
        cur_row = layers[li]
        nxt_row = layers[li + 1]
        n_c, n_n = len(cur_row), len(nxt_row)
        for ci, cnode in enumerate(cur_row):
            if n_n == 1:
                cnode["next_ids"] = [nxt_row[0]["id"]]
            elif n_c == 1:
                cnode["next_ids"] = [n["id"] for n in nxt_row]
            else:
                # Connect to closest 1~2 nodes in next layer so every node is reachable & non-crossing
                ratio = ci / max(1, n_c - 1)
                center = ratio * (n_n - 1)
                targets = []
                for ni, nnode in enumerate(nxt_row):
                    if abs(ni - center) <= 0.85:
                        targets.append(nnode["id"])
                if not targets:
                    nearest = min(range(n_n), key=lambda k: abs(k - center))
                    targets.append(nxt_row[nearest]["id"])
                cnode["next_ids"] = targets
        # Guarantee every next-layer node has at least 1 incoming parent
        linked = {nid for cn in cur_row for nid in cn["next_ids"]}
        for ni, nnode in enumerate(nxt_row):
            if nnode["id"] not in linked:
                parent_i = min(n_c - 1, int(round((ni / max(1, n_n - 1)) * (n_c - 1))))
                cur_row[parent_i]["next_ids"].append(nnode["id"])

    return layers


def make_upgraded_card(card_def: dict[str, Any]) -> dict[str, Any]:
    """Create a +1 Refined golden upgraded version of any card (精炼强化+1)."""
    up = copy.deepcopy(card_def)
    if up["card_id"].endswith("+"):
        return up
    up["card_id"] = f"{card_def['card_id']}+"
    up["base_card_id"] = card_def["card_id"]
    up["upgraded"] = True
    up["name_zh"] = f"{card_def['name_zh']}+"
    if int(up.get("damage", 0)) > 0:
        up["damage"] = int(round(int(up["damage"]) * 1.38)) + 2
    if int(up.get("shield", 0)) > 0:
        up["shield"] = int(round(int(up["shield"]) * 1.35)) + 2
    if int(up.get("apply_burn", 0)) > 0:
        up["apply_burn"] = int(up["apply_burn"]) + 3
    if int(up.get("damage", 0)) == 0 and int(up.get("shield", 0)) == 0 and int(up.get("cost", 1)) > 0:
        up["cost"] = max(0, int(up["cost"]) - 1)
    up["desc_zh"] = f"【精炼+1】{card_def.get('desc_zh', '')}"
    return up


def generate_shop_stock(
    catalog: dict[str, dict[str, Any]],
    owned_relic_ids: set[str],
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Build Lanruo Black-Market Shop inventory (3 cards + 1 relic + burn-remove + refine+1 + ore)."""
    r = rng or random.Random()
    base_cids = [cid for cid in catalog if not cid.endswith("+") and not cid.startswith("CARD_AIGC_") and not cid.startswith("CARD_FUSE_")]
    picked_cids = r.sample(base_cids, min(3, len(base_cids)))
    cards_for_sale = [
        {
            "card_id": cid,
            "name_zh": catalog[cid]["name_zh"],
            "element": catalog[cid]["element"],
            "price": 72 if catalog[cid]["element"] == "PACT_GOLD" else r.choice([45, 55, 65]),
            "sold": False,
        }
        for cid in picked_cids
    ]
    avail_relics = [copy.deepcopy(rel) for rel in SHOP_RELIC_POOL if rel["id"] not in owned_relic_ids]
    relic_offer = r.choice(avail_relics) if avail_relics else None
    if relic_offer:
        relic_offer["sold"] = False
    return {
        "cards": cards_for_sale,
        "relic": relic_offer,
        "remove_price": 50,
        "remove_used": False,
        "upgrade_price": 60,
        "upgrade_used": False,
        "ore_price": 35,
        "ore_sold": False,
    }
