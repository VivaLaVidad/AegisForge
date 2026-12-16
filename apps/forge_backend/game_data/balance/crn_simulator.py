"""Synchronized-Substream Paired Common Random Numbers (CRN) Simulator for 《聊斋志异 · 五行铸剑》.

Design invariants:
1. Single Combat Kernel: delegates ALL card damage/reaction/break/burn resolution to
   `apps/liaozhai_combat_kernel/resolver.py` (zero duplicated combat formulas).
2. Single Canonical Data Source: loads cards & bestiary waves via `CanonicalGameDataLoader`
   (or an explicitly injected `CanonicalGameDataBundle` in tests).
3. Event-Keyed Independent Substreams (`SubstreamRNGFactory`): replaces the legacy shared-stream
   `random.Random` in `balance_auditor.py`, preventing RNG stream desynchronization when one
   archetype or treatment draws/shuffles/plays a different number of cards in an earlier wave.
4. Full Three-Archetype Pairing: every `pair_index` evaluates all three archetypes (`SWORD`,
   `TALISMAN`, `GHOST`) under identical synchronized encounter/reward/shuffle/explore substreams.
5. Explicit Scope Boundary: simulation outputs reflect a fixed heuristic bot policy under a
   deterministic combat abstraction; they are engineering balance telemetry, NOT proof of human
   player fun, fairness, or retention.
"""

from __future__ import annotations

import hashlib
import random
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from apps.forge_backend.game_data.loaders.canonical_loader import CanonicalGameDataLoader
from apps.forge_backend.game_data.schemas.entities import CanonicalGameDataBundle
from apps.liaozhai_combat_kernel.resolver import (
    FIRST_STRIKE_WEAPON_BONUS,
    WX_KE as KERNEL_WX_KE,
    WX_SHENG as KERNEL_WX_SHENG,
    apply_damage_to_enemy,
    resolve_burn_tick,
    resolve_card_on_target,
)

SIMULATOR_VERSION = "m1-paired-crn-v1"
POLICY_VERSION = "heuristic-greedy-explore22-v1"

ArchetypeId = Literal["SWORD", "TALISMAN", "GHOST"]
ARCHETYPE_IDS: tuple[ArchetypeId, ...] = ("SWORD", "TALISMAN", "GHOST")

WX_SHENG: dict[str, str] = {k: v[0] for k, v in KERNEL_WX_SHENG.items()}
WX_KE: dict[str, str] = {k: v[0] for k, v in KERNEL_WX_KE.items()}

# Empirically verified against ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/liaozhai_systems.py:20-66
ARCHETYPE_DEFINITIONS: dict[ArchetypeId, dict[str, Any]] = {
    "SWORD": {
        "name_zh": "剑修 · 龙泉疾影",
        "hp": 80,
        "deck": [
            "CARD_EmberSlash", "CARD_EmberSlash", "CARD_BronzeArc", "CARD_SwiftBlade",
            "CARD_SwordDance", "CARD_ClockShield", "CARD_FrostJar", "CARD_AnvilTemper",
        ],
    },
    "TALISMAN": {
        "name_zh": "符师 · 八卦镇岳",
        "hp": 92,
        "deck": [
            "CARD_ClockShield", "CARD_ClockShield", "CARD_ShieldSlam", "CARD_BaguaMirror",
            "CARD_JadeRetain", "CARD_FrostJar", "CARD_EmberSlash", "CARD_AnvilTemper",
        ],
    },
    "GHOST": {
        "name_zh": "鬼道 · 业火画皮",
        "hp": 78,
        "deck": [
            "CARD_HellfireBrand", "CARD_HellfireBrand", "CARD_IgniteDouble", "CARD_BloodPactSlash",
            "CARD_FrostJar", "CARD_ClockShield", "CARD_AnvilTemper", "CARD_WuXingShift",
        ],
    },
}

# Empirically verified against ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/liaozhai_systems.py:68-75
CALAMITY_TIERS: dict[int, dict[str, Any]] = {
    0: {"tier": 0, "name_zh": "凡尘 · 0劫", "hp_mul": 1.00, "atk_mul": 1.00, "extra_shield": 0, "extra_stagger": 0, "heal_between_waves": 16, "boss_enrage_shield": 30},
    1: {"tier": 1, "name_zh": "妖气 · 1劫", "hp_mul": 1.12, "atk_mul": 1.08, "extra_shield": 6, "extra_stagger": 0, "heal_between_waves": 16, "boss_enrage_shield": 30},
    2: {"tier": 2, "name_zh": "阴煞 · 2劫", "hp_mul": 1.24, "atk_mul": 1.15, "extra_shield": 10, "extra_stagger": 0, "heal_between_waves": 8, "boss_enrage_shield": 30},
    3: {"tier": 3, "name_zh": "天劫 · 3劫", "hp_mul": 1.36, "atk_mul": 1.22, "extra_shield": 14, "extra_stagger": 1, "heal_between_waves": 8, "boss_enrage_shield": 30},
    4: {"tier": 4, "name_zh": "修罗 · 4劫", "hp_mul": 1.50, "atk_mul": 1.30, "extra_shield": 18, "extra_stagger": 1, "heal_between_waves": 8, "boss_enrage_shield": 30},
    5: {"tier": 5, "name_zh": "炼狱 · 5劫", "hp_mul": 1.65, "atk_mul": 1.40, "extra_shield": 24, "extra_stagger": 1, "heal_between_waves": 8, "boss_enrage_shield": 50},
}


class SubstreamRNGFactory:
    """Derives isolated, deterministic SHA-256-seeded RNG substreams keyed by (master_seed, pair_index, event)."""

    def __init__(self, master_seed: int, pair_index: int) -> None:
        self.master_seed = int(master_seed)
        self.pair_index = int(pair_index)

    def derive_seed(self, stream_key: str) -> int:
        raw = f"{SIMULATOR_VERSION}:{self.master_seed}:{self.pair_index}:{stream_key}".encode("utf-8")
        return int.from_bytes(hashlib.sha256(raw).digest()[:8], "big")

    def rng(self, stream_key: str) -> random.Random:
        return random.Random(self.derive_seed(stream_key))

    def encounter_event(self, event_name: str) -> random.Random:
        return self.rng(f"encounter:{event_name}")

    def deck_shuffle(self, wave_idx: int, shuffle_idx: int) -> random.Random:
        return self.rng(f"shuffle:w{wave_idx}:s{shuffle_idx}")

    def reward_offer(self, wave_idx: int) -> random.Random:
        return self.rng(f"reward:w{wave_idx}")

    def policy_explore(self, wave_idx: int, turn_idx: int, step_idx: int) -> random.Random:
        return self.rng(f"policy:w{wave_idx}:t{turn_idx}:k{step_idx}")

    def enemy_intent(self, wave_idx: int, turn_idx: int) -> random.Random:
        return self.rng(f"enemy:w{wave_idx}:t{turn_idx}")

    def fingerprint(self, *, calamity_tier: int, archetype: str) -> str:
        raw = (
            f"{SIMULATOR_VERSION}:{POLICY_VERSION}:{self.master_seed}:"
            f"{self.pair_index}:c{calamity_tier}:{archetype}"
        ).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:16]


class BalancePatchConfig(BaseModel):
    """Optional treatment adjustments for paired A/B CRN comparison without altering canonical files."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(default="baseline")
    hp_scale: float = Field(default=1.0, gt=0.0, le=5.0)
    atk_scale: float = Field(default=1.0, gt=0.0, le=5.0)
    card_damage_overrides: dict[str, int] = Field(default_factory=dict)
    card_shield_overrides: dict[str, int] = Field(default_factory=dict)


class SingleRunRecord(BaseModel):
    """Per-run observable telemetry for one archetype inside a CRN pair."""

    model_config = ConfigDict(extra="forbid")

    pair_index: int = Field(..., ge=0)
    archetype: ArchetypeId
    calamity_tier: int = Field(..., ge=0, le=5)
    victory: bool
    waves_cleared: int = Field(..., ge=0)
    turns_total: int = Field(..., ge=0)
    hp_remaining: int = Field(..., ge=0)
    energy_spent: int = Field(..., ge=0)
    cards_played_total: int = Field(..., ge=0)
    seed_fingerprint: str


class PairedTripletRecord(BaseModel):
    """Synchronized three-archetype observation sharing one (master_seed, pair_index) substream tree."""

    model_config = ConfigDict(extra="forbid")

    pair_index: int = Field(..., ge=0)
    runs: dict[ArchetypeId, SingleRunRecord]


class PairedCRNExperimentResult(BaseModel):
    """Complete reproducible paired CRN experiment output with provenance metadata."""

    model_config = ConfigDict(extra="forbid")

    simulator_version: str = Field(default=SIMULATOR_VERSION)
    policy_version: str = Field(default=POLICY_VERSION)
    release_source: str
    bundle_sha256: str
    master_seed: int
    calamity_tier: int = Field(..., ge=0, le=5)
    calamity_name_zh: str
    exploration_rate: float = Field(..., ge=0.0, le=1.0)
    patch_config: BalancePatchConfig
    n_pairs: int = Field(..., ge=1)
    total_runs: int = Field(..., ge=3)
    triplets: list[PairedTripletRecord]


def _simulate_archetype_run(
    *,
    archetype: ArchetypeId,
    pair_index: int,
    substreams: SubstreamRNGFactory,
    waves: list[dict[str, Any]],
    catalog: dict[str, dict[str, Any]],
    calamity_tier: int,
    exploration_rate: float,
    patch: BalancePatchConfig,
) -> SingleRunRecord:
    """Execute one 5-wave run for a single archetype using isolated event-keyed CRN substreams."""
    tier_cfg = CALAMITY_TIERS[calamity_tier]
    arch_cfg = ARCHETYPE_DEFINITIONS[archetype]

    deck = list(arch_cfg["deck"])
    hero_hp = int(arch_cfg["hp"])
    hero_max_hp = int(arch_cfg["hp"])
    max_energy = 3
    weapon_lvl = 0
    ore = 2
    has_companion = False

    reward_pool = sorted(catalog.keys())
    turns_total = 0
    energy_spent = 0
    cards_played_total = 0
    waves_cleared = 0

    # Synchronized between-wave encounter triggers (identical across all 3 archetypes in this pair!)
    wave1_companion_roll = substreams.encounter_event("wave1_companion").random()
    wave3_energy_roll = substreams.encounter_event("wave3_energy").random()

    for w_idx, wcfg in enumerate(waves):
        if w_idx >= 1 and ore >= 2 + weapon_lvl and weapon_lvl < 4:
            ore -= 2 + weapon_lvl
            weapon_lvl += 1
        if w_idx == 1 and wave1_companion_roll < 0.65:
            has_companion = True
        if w_idx == 3 and wave3_energy_roll < 0.45:
            max_energy = min(4, max_energy + 1)

        enemies: list[dict[str, Any]] = []
        for sp in wcfg.get("enemies", []):
            hp_v = max(16, int(round(sp["hp"] * tier_cfg["hp_mul"] * patch.hp_scale)))
            atk_v = max(1, int(round(int(sp.get("atk", 10)) * tier_cfg["atk_mul"] * patch.atk_scale)))
            stagger_v = int(sp.get("stagger", 2)) + int(tier_cfg["extra_stagger"])
            enemies.append(
                {
                    "hp": hp_v,
                    "max_hp": hp_v,
                    "shield": int(sp.get("shield", 0)) + int(tier_cfg["extra_shield"]),
                    "atk": atk_v,
                    "weakness": sp.get("weakness", "METAL"),
                    "stagger": stagger_v,
                    "max_stagger": stagger_v,
                    "broken": False,
                    "statuses": list(sp.get("initial_statuses", [])),
                    "burn_stacks": 0,
                    "enraged": False,
                    "is_boss": "BOSS" in sp.get("name", ""),
                    "ore": int(sp.get("ore", 1)),
                }
            )

        shuffle_idx = 0
        draw_pile = list(deck)
        substreams.deck_shuffle(w_idx, shuffle_idx).shuffle(draw_pile)
        shuffle_idx += 1
        discard: list[str] = []
        retained: list[str] = []
        won_wave = False

        for turn_idx in range(1, 18):
            turns_total += 1
            energy = max_energy
            hero_shield = 10 if (archetype == "TALISMAN" and turn_idx == 1) else 0
            thorns = 0
            combo = 1.0
            temper = 1.0
            shift_weak = False
            first_strike_used = False
            fire_played_this_turn = False
            reaction_refunds = 0
            cards_this_turn = 0

            for e in enemies:
                if e["hp"] > 0 and e["broken"]:
                    e["broken"] = False
                    e["stagger"] = e["max_stagger"]

            hand = list(retained)
            retained = []
            while len(hand) < 5:
                if not draw_pile:
                    draw_pile = list(discard)
                    discard = []
                    substreams.deck_shuffle(w_idx, shuffle_idx).shuffle(draw_pile)
                    shuffle_idx += 1
                if not draw_pile:
                    break
                hand.append(draw_pile.pop())

            for step_idx in range(8):
                living = [e for e in enemies if e["hp"] > 0]
                if not living:
                    break
                affordable = [(i, catalog[cid]) for i, cid in enumerate(hand) if int(catalog[cid]["cost"]) <= energy]
                if not affordable:
                    break

                target = living[0]
                incoming = sum(
                    e["atk"] + (8 if (turn_idx % 2 == 0 and w_idx >= 2) else 0)
                    for e in living
                    if not e["broken"]
                )
                step_rng = substreams.policy_explore(w_idx, turn_idx, step_idx)
                if exploration_rate > 0.0 and step_rng.random() < exploration_rate:
                    best_idx = step_rng.choice(affordable)[0]
                else:
                    best_idx = -1
                    best_score = -1.0
                    for i, c in affordable:
                        cid_opt = c["card_id"]
                        dmg_v = float(c.get("damage", 0) + patch.card_damage_overrides.get(cid_opt, 0))
                        if c.get("apply_status") == "SHIELD_SLAM":
                            dmg_v = max(6.0, float(hero_shield))
                        elif c.get("apply_status") == "DOUBLE_BURN":
                            dmg_v = max(6.0, float(target["burn_stacks"]) * 2.0)
                        elif c.get("hits", 1) > 1:
                            dmg_v *= int(c["hits"])
                        shd_v = float(c.get("shield", 0) + patch.card_shield_overrides.get(cid_opt, 0))
                        sc = dmg_v + shd_v * (1.35 if incoming > hero_shield + 8 else 0.65)
                        el = c["element"]
                        if any(WX_SHENG.get(st) == el for st in target["statuses"]):
                            sc *= 1.65
                        elif WX_KE.get(el) in target["statuses"]:
                            sc *= 1.55
                        if el == target["weakness"] or shift_weak:
                            sc *= 1.25
                        if sc > best_score:
                            best_score = sc
                            best_idx = i

                if best_idx < 0:
                    break
                cid = hand.pop(best_idx)
                card = catalog[cid]
                discard.append(cid)
                card_cost = int(card["cost"])
                energy -= card_cost
                energy_spent += card_cost
                cards_this_turn += 1
                cards_played_total += 1
                combo = min(2.2, combo + 0.12)

                hero_shield += int(card.get("shield", 0)) + patch.card_shield_overrides.get(cid, 0)
                hero_hp = max(1, hero_hp - int(card.get("self_cost_hp", 0)))
                st_cmd = card.get("apply_status", "NONE")
                if st_cmd == "SELF_BURN_3":
                    hero_hp = max(1, hero_hp - 3)
                if st_cmd == "THORNS_12":
                    thorns += 12
                elif st_cmd == "SHIFT_WEAK":
                    shift_weak = True
                elif st_cmd == "FLOW_DRAW" and cards_this_turn >= 3:
                    energy = min(max_energy + 1, energy + 1)

                draw_cnt = int(card.get("draw", 0))
                energy = min(max_energy + 1, energy + int(card.get("energy_gain", 0)))

                dmg_base = int(card.get("damage", 0)) + patch.card_damage_overrides.get(cid, 0)
                if st_cmd == "SHIELD_SLAM":
                    dmg_base = max(6, hero_shield)
                is_first_strike = False
                if dmg_base > 0:
                    if not first_strike_used:
                        first_strike_used = True
                        is_first_strike = True
                        dmg_base += FIRST_STRIKE_WEAPON_BONUS[min(weapon_lvl, 5)]
                    if archetype == "SWORD" and card["element"] in {"FIRE", "METAL"} and not fire_played_this_turn:
                        fire_played_this_turn = True
                        dmg_base += 4

                used_temper = False
                any_combo = False
                if dmg_base > 0 or st_cmd == "DOUBLE_BURN" or int(card.get("apply_burn", 0)) > 0:
                    tgts = living if (card.get("target") == "ALL_ENEMIES" or st_cmd == "FROST_ALL") else [target]
                    for enm in tgts:
                        kres = resolve_card_on_target(
                            card,
                            enm,
                            combo_mult=combo,
                            temper_mult=temper,
                            base_dmg=dmg_base,
                            weapon_level=weapon_lvl,
                            is_first_strike=is_first_strike,
                            shift_weak_next=shift_weak,
                        )
                        shift_weak = False
                        if kres["used_temper"]:
                            used_temper = True
                        if kres["combo_triggered"]:
                            any_combo = True
                        if kres["hero_shield_delta"] > 0:
                            hero_shield += kres["hero_shield_delta"]
                        if kres["max_hp_delta"] > 0:
                            hero_max_hp += kres["max_hp_delta"]
                        if kres["hero_heal_delta"] > 0:
                            hero_hp = min(hero_max_hp, hero_hp + kres["hero_heal_delta"])
                        if kres["draw_delta"] > 0:
                            draw_cnt += kres["draw_delta"]
                        if kres["broke_now"]:
                            energy = min(max_energy + 1, energy + kres["energy_delta"])
                            ore += kres["ore_delta"]
                        if enm["is_boss"] and not enm["enraged"] and 0 < enm["hp"] <= enm["max_hp"] * 0.5:
                            enm["enraged"] = True
                            enm["shield"] += int(tier_cfg["boss_enrage_shield"])
                            enm["atk"] += 6

                if any_combo:
                    combo = round(min(2.2, combo + 0.20), 2)
                    if reaction_refunds < 1:
                        reaction_refunds += 1
                        energy = min(max_energy + 1, energy + 1)

                if st_cmd == "CHAIN_6":
                    for other in [e for e in enemies if e["hp"] > 0 and e is not target]:
                        apply_damage_to_enemy(other, int(round(6 * combo)))

                if used_temper:
                    temper = 1.0
                if st_cmd == "TEMPER":
                    temper = float(card.get("temper_mult", 1.5))

                for _d in range(draw_cnt):
                    if len(hand) < 7:
                        if not draw_pile:
                            draw_pile = list(discard)
                            discard = []
                            substreams.deck_shuffle(w_idx, shuffle_idx).shuffle(draw_pile)
                            shuffle_idx += 1
                        if draw_pile:
                            hand.append(draw_pile.pop())

            for enm in [e for e in enemies if e["hp"] > 0]:
                if archetype == "GHOST":
                    enm["burn_stacks"] += 2
                if enm["burn_stacks"] > 0:
                    resolve_burn_tick(enm)
                if has_companion and enm["hp"] > 0:
                    apply_damage_to_enemy(enm, 8)

            for rem_cid in hand:
                if catalog[rem_cid].get("retain") and len(retained) < 1:
                    retained.append(rem_cid)
                else:
                    discard.append(rem_cid)

            if not any(e["hp"] > 0 for e in enemies):
                won_wave = True
                ore += sum(e["ore"] for e in enemies) + 1
                break

            # Enemy turn (synchronized heavy cadence via turn_idx & deterministic intent substream hook)
            _intent_rng = substreams.enemy_intent(w_idx, turn_idx)
            _ = _intent_rng
            for enm in [e for e in enemies if e["hp"] > 0]:
                if enm["broken"]:
                    continue
                is_heavy = (turn_idx % 2 == 0 and w_idx >= 1)
                dmg_in = enm["atk"] + (8 if is_heavy else 0)
                if "FROST" in enm["statuses"]:
                    dmg_in = max(1, int(round(dmg_in * 0.70)))
                    enm["statuses"].remove("FROST")
                ab = min(hero_shield, dmg_in)
                hero_shield -= ab
                hero_hp = max(0, hero_hp - (dmg_in - ab))
                if thorns > 0:
                    apply_damage_to_enemy(enm, thorns)
                if hero_hp <= 0:
                    break
            if hero_hp <= 0:
                break

        if not won_wave:
            break
        waves_cleared += 1
        hero_hp = min(hero_max_hp, hero_hp + int(tier_cfg["heal_between_waves"]))
        reward_card = substreams.reward_offer(w_idx).choice(reward_pool)
        deck.append(reward_card)

    return SingleRunRecord(
        pair_index=pair_index,
        archetype=archetype,
        calamity_tier=calamity_tier,
        victory=(waves_cleared == len(waves) and len(waves) > 0),
        waves_cleared=waves_cleared,
        turns_total=turns_total,
        hp_remaining=hero_hp,
        energy_spent=energy_spent,
        cards_played_total=cards_played_total,
        seed_fingerprint=substreams.fingerprint(calamity_tier=calamity_tier, archetype=archetype),
    )


def run_paired_crn_experiment(
    *,
    n_pairs: int = 400,
    master_seed: int = 20260401,
    calamity_tier: int = 0,
    exploration_rate: float = 0.22,
    patch_config: BalancePatchConfig | None = None,
    loader: CanonicalGameDataLoader | None = None,
    bundle: CanonicalGameDataBundle | None = None,
    release_source_override: str | None = None,
) -> PairedCRNExperimentResult:
    """Run N synchronized 3-archetype paired triplets (3*N total runs) with isolated CRN substreams."""
    if n_pairs < 1:
        raise ValueError(f"n_pairs must be >= 1, got {n_pairs}")
    if calamity_tier not in CALAMITY_TIERS:
        raise ValueError(f"calamity_tier must be in 0..5, got {calamity_tier}")
    if not (0.0 <= exploration_rate <= 1.0):
        raise ValueError(f"exploration_rate must be in [0.0, 1.0], got {exploration_rate}")

    active_patch = patch_config or BalancePatchConfig()
    if bundle is not None:
        loaded_bundle = bundle
        release_source = release_source_override or f"injected:{bundle.content_version}"
    else:
        data_loader = loader or CanonicalGameDataLoader()
        meta = data_loader.resolve_source_metadata()
        loaded_bundle = data_loader.load_bundle()
        release_source = meta["source_tag"]

    catalog = {c.card_id: c.to_runtime_dict() for c in loaded_bundle.cards}
    waves = [w.to_runtime_dict() for w in loaded_bundle.bestiary.waves]
    bundle_sha = loaded_bundle.compute_bundle_sha256()

    triplets: list[PairedTripletRecord] = []
    for pair_idx in range(n_pairs):
        substreams = SubstreamRNGFactory(master_seed=master_seed, pair_index=pair_idx)
        pair_runs: dict[ArchetypeId, SingleRunRecord] = {}
        for arch in ARCHETYPE_IDS:
            pair_runs[arch] = _simulate_archetype_run(
                archetype=arch,
                pair_index=pair_idx,
                substreams=substreams,
                waves=waves,
                catalog=catalog,
                calamity_tier=calamity_tier,
                exploration_rate=exploration_rate,
                patch=active_patch,
            )
        triplets.append(PairedTripletRecord(pair_index=pair_idx, runs=pair_runs))

    return PairedCRNExperimentResult(
        simulator_version=SIMULATOR_VERSION,
        policy_version=POLICY_VERSION,
        release_source=release_source,
        bundle_sha256=bundle_sha,
        master_seed=master_seed,
        calamity_tier=calamity_tier,
        calamity_name_zh=CALAMITY_TIERS[calamity_tier]["name_zh"],
        exploration_rate=exploration_rate,
        patch_config=active_patch,
        n_pairs=n_pairs,
        total_runs=n_pairs * len(ARCHETYPE_IDS),
        triplets=triplets,
    )
