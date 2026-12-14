"""Strict Pydantic v2 schemas for AegisForge V2 Roguelike DataTables."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RarityType = Literal["COMMON", "RARE", "LEGENDARY", "CURSED"]
TriggerEventType = Literal[
    "ON_HIT",
    "ON_KILL",
    "ON_TAKE_DAMAGE",
    "ON_STATUS_COMBO",
    "ON_DODGE",
]
EffectType = Literal[
    "APPLY_WET",
    "CHAIN_SHOCK",
    "SELF_DAMAGE_CRIT",
    "HEAL_HP",
    "GRANT_SHIELD",
    "GRAVITY_PULL",
    "BONUS_GOLD",
    "BACKFIRE_BLAST",
]
DamageBucketType = Literal["FLAT", "ADDITIVE", "MULTIPLICATIVE"]
EntityKindType = Literal["BASE_ENEMY", "ELITE_AFFIX"]
ElementWeaknessType = Literal["ELECTRO_CHARGED", "MELT", "OVERLOAD", "NONE"]
RoomType = Literal["COMBAT", "MYSTERY_EVENT", "BLACK_MARKET", "BOSS_LAIR"]
PropElementType = Literal["ELECTRO", "FROST", "FIRE", "CLEANSE", "PHYSICAL", "POISON"]


class RelicSynergyRow(BaseModel):
    """DT_RelicsAndSynergies row contract."""

    model_config = ConfigDict(extra="forbid")

    row_name: str = Field(..., min_length=5, max_length=64)
    display_name: str = Field(..., min_length=1, max_length=48)
    rarity: RarityType
    trigger_event: TriggerEventType
    effect_type: EffectType
    emitted_trigger_events: list[TriggerEventType] = Field(default_factory=list)
    damage_bucket: DamageBucketType
    magnitude: float = Field(..., gt=0.0, le=500.0)
    internal_cooldown_sec: float = Field(..., ge=0.0, le=30.0)
    mutex_tags: list[str] = Field(default_factory=list)
    buy_price_gold: int = Field(..., ge=30, le=5000)
    sell_price_gold: int = Field(..., ge=1, le=5000)

    @field_validator("row_name")
    @classmethod
    def validate_prefix(cls, value: str) -> str:
        if not value.startswith("RLC_"):
            raise ValueError("DT_RelicsAndSynergies row_name must start with 'RLC_'")
        if not all(ch.isalnum() or ch == "_" for ch in value):
            raise ValueError("row_name must contain only ASCII letters, digits, or '_'")
        return value


class EnemyAffixRow(BaseModel):
    """DT_EnemiesAndAffixes row contract."""

    model_config = ConfigDict(extra="forbid")

    row_name: str = Field(..., min_length=5, max_length=64)
    entity_kind: EntityKindType
    max_hp: float = Field(..., gt=0.0, le=15000.0)
    move_speed_cms: float = Field(..., ge=80.0, le=900.0)
    attack_dps: float = Field(..., ge=1.0, le=500.0)
    element_weakness: ElementWeaknessType
    counter_build_tag: str = Field(..., min_length=1, max_length=64)
    gold_drop: int = Field(..., ge=1, le=500)

    @field_validator("row_name")
    @classmethod
    def validate_prefix(cls, value: str) -> str:
        if not (value.startswith("ENM_") or value.startswith("AFX_")):
            raise ValueError("row_name must start with 'ENM_' or 'AFX_'")
        return value


class SemanticPropSpec(BaseModel):
    """Interactive semantic prop inside an 18m x 18m chamber."""

    model_config = ConfigDict(extra="forbid")

    prop_id: str = Field(..., min_length=5, max_length=64)
    semantic_name: str = Field(..., min_length=2, max_length=48)
    aliases: list[str] = Field(default_factory=list)
    element_tag: PropElementType
    local_xy: tuple[float, float]


class ChamberLayoutRow(BaseModel):
    """DT_ChamberLayouts row contract."""

    model_config = ConfigDict(extra="forbid")

    row_name: str = Field(..., min_length=5, max_length=64)
    room_type: RoomType
    floor_min: int = Field(..., ge=1, le=10)
    floor_max: int = Field(..., ge=1, le=10)
    semantic_props: list[SemanticPropSpec] = Field(default_factory=list)
    portal_xy: tuple[float, float]
    portal_blocked: bool = False
    enemy_pool_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_floor_bounds(self) -> ChamberLayoutRow:
        if self.floor_min > self.floor_max:
            raise ValueError("floor_min cannot exceed floor_max")
        return self


class MysteryEventPersonaRow(BaseModel):
    """DT_MysteryEventsAndPersonas row contract."""

    model_config = ConfigDict(extra="forbid")

    row_name: str = Field(..., min_length=5, max_length=64)
    display_name: str = Field(..., min_length=1, max_length=48)
    hidden_agenda_weights: dict[str, float]
    clue_contradictions: list[str] = Field(default_factory=list)
    forbidden_leak_keywords: list[str] = Field(default_factory=list)
    max_discount_pct: float = Field(..., ge=0.0, le=0.25)
    trust_thresholds: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_weights(self) -> MysteryEventPersonaRow:
        if not self.hidden_agenda_weights:
            raise ValueError("hidden_agenda_weights cannot be empty")
        total = sum(self.hidden_agenda_weights.values())
        if not (0.99 <= total <= 1.01):
            raise ValueError(f"hidden_agenda_weights must sum to 1.0, got {total:.4f}")
        return self


class DataTableBundle(BaseModel):
    """Authoritative Single Source of Truth across UE5 Runtime, SimCore, and MCP."""

    model_config = ConfigDict(extra="forbid")

    bundle_version: str = Field(default="v1.2-copper-diorama")
    art_style_preset: str = Field(default="handcrafted_clockwork_diorama")
    global_max_discount_pct: float = Field(default=0.20, ge=0.0, le=0.25)
    relics_and_synergies: list[RelicSynergyRow]
    enemies_and_affixes: list[EnemyAffixRow]
    chamber_layouts: list[ChamberLayoutRow]
    mystery_events_and_personas: list[MysteryEventPersonaRow]

    def canonical_json(self) -> str:
        return json.dumps(
            self.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

    def compute_sha256(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()

    @classmethod
    def load_from_file(cls, path: str | Path) -> DataTableBundle:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.model_validate(raw)


TABLE_NAME_MAP: dict[str, str] = {
    "DT_RelicsAndSynergies": "relics_and_synergies",
    "DT_EnemiesAndAffixes": "enemies_and_affixes",
    "DT_ChamberLayouts": "chamber_layouts",
    "DT_MysteryEventsAndPersonas": "mystery_events_and_personas",
}
