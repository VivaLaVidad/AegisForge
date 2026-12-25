"""Strict, backward-compatible Canonical Game Entity Schemas for 《聊斋志异 · 五行铸剑》.

NOTE: Schema validation enforces data structure, enums, ranges, and dangerous-key rejection;
it does NOT prove combat balance or runtime gameplay correctness, which require deterministic
rule validation, combat kernel tests, and paired CRN statistical simulation.
"""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

GAME_DATA_SCHEMA_VERSION = "liaozhai-game-data-v1"

EntityElement = Literal["METAL", "WOOD", "WATER", "FIRE", "EARTH", "PACT_GOLD"]
EnemyElement = Literal["METAL", "WOOD", "WATER", "FIRE", "EARTH"]
CardTarget = Literal["SINGLE_ENEMY", "ALL_ENEMIES", "SELF"]
CardCategory = Literal["ATTACK", "DEFENSE", "SKILL", "PACT"]
EventTint = Literal["JADE", "GOLD", "CRIMSON", "PURPLE"]

# Empirically verified against all 24 real cards in card_catalog.json & liaozhai_combat_kernel/resolver.py
SupportedStatusCmd = Literal[
    "NONE",
    "MARK_FIRE",
    "MARK_WATER",
    "MARK_WATER_ALL",
    "MARK_METAL",
    "MARK_WOOD",
    "MARK_EARTH",
    "CHAIN_6",
    "SHATTER_SHIELD",
    "DOUBLE_BURN",
    "FLOW_DRAW",
    "KILL_MAXHP",
    "SELF_BURN_3",
    "SHIELD_SLAM",
    "SHIFT_WEAK",
    "TEMPER",
    "THORNS_12",
]

# Dangerous control/injection/typo keys that MUST NEVER be silently accepted or stored as extensions
_FORBIDDEN_ENTITY_KEYS: frozenset[str] = frozenset({
    "git_branch_override",
    "execution_payload_override",
    "simulate_failure",
    "simulate_error",
    "simulate_sleep_sec",
    "simulate_l4_failure",
    "__proto__",
    "constructor",
    "prototype",
    "eval",
    "exec",
    "shell_cmd",
    "python_code",
    "hp_cost",  # Known schema typo for real field `self_cost_hp` -> explicitly reject!
})


def _partition_safe_extensions(
    raw: Any,
    known_fields: frozenset[str],
) -> Any:
    """Reject dangerous/forbidden keys loudly; preserve benign legacy extension keys losslessly."""
    if not isinstance(raw, dict):
        return raw
    data = dict(raw)
    existing_ext = dict(data.get("extensions") or {})
    cleaned: dict[str, Any] = {}
    for k, v in data.items():
        kl = str(k).lower()
        if (
            kl in _FORBIDDEN_ENTITY_KEYS
            or kl == "override"
            or kl.endswith("_override")
            or kl.startswith("simulate_")
            or kl.startswith("__")
        ):
            raise ValueError(f"Forbidden or unsafe entity field '{k}' is rejected by schema policy.")
        if k in known_fields:
            cleaned[k] = v
        else:
            existing_ext[str(k)] = v
    if existing_ext:
        for ek in existing_ext:
            ekl = str(ek).lower()
            if (
                ekl in _FORBIDDEN_ENTITY_KEYS
                or ekl == "override"
                or ekl.endswith("_override")
                or ekl.startswith("simulate_")
                or ekl.startswith("__")
            ):
                raise ValueError(f"Forbidden or unsafe extension field '{ek}' is rejected by schema policy.")
        cleaned["extensions"] = existing_ext
    return cleaned


class CardEntitySpec(BaseModel):
    """Canonical schema matching all 19 real fields of card_catalog.json plus version/provenance."""

    model_config = ConfigDict(extra="forbid")

    card_id: str = Field(..., pattern=r"^CARD_[A-Z][A-Za-z0-9_]{2,48}$")
    name_zh: str = Field(..., min_length=2, max_length=32)
    tag_zh: str = Field(..., min_length=2, max_length=64)
    element: EntityElement
    cost: int = Field(..., ge=0, le=5)
    target: CardTarget
    damage: int = Field(default=0, ge=0, le=100)
    shield: int = Field(default=0, ge=0, le=100)
    draw: int = Field(default=0, ge=0, le=5)
    energy_gain: int = Field(default=0, ge=0, le=3)
    apply_status: SupportedStatusCmd = "NONE"
    temper_mult: float = Field(default=1.0, ge=1.0, le=3.0)
    desc_zh: str = Field(..., min_length=4, max_length=240)
    starter_count: int = Field(default=0, ge=0, le=4)

    # Optional real combat mechanics present on subsets of the 24 real cards
    hits: int | None = Field(default=None, ge=1, le=6)
    apply_burn: int | None = Field(default=None, ge=0, le=30)
    retain: bool | None = None
    break_power: int | None = Field(default=None, ge=1, le=5)
    self_cost_hp: int | None = Field(default=None, ge=0, le=30)
    fusion_elements: list[EnemyElement] | None = None

    # Metadata / version / source traceability (optional so legacy JSON loads cleanly)
    category: CardCategory | None = None
    archetype_tags: list[str] | None = None
    art_asset_ref: str | None = None
    schema_version: str | None = None
    content_version: str | None = None
    source_origin: str | None = None
    extensions: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _validate_and_capture_extensions(cls, raw: Any) -> Any:
        return _partition_safe_extensions(raw, frozenset(cls.model_fields.keys()))

    def effective_category(self) -> CardCategory:
        if self.category is not None:
            return self.category
        if self.element == "PACT_GOLD":
            return "PACT"
        if self.damage > 0:
            return "ATTACK"
        if self.shield > 0:
            return "DEFENSE"
        return "SKILL"

    def to_runtime_dict(self) -> dict[str, Any]:
        """Serialize back to runtime-compatible dict with zero loss of real or extension fields."""
        data = self.model_dump(mode="json", exclude_none=True, exclude={"extensions"})
        for k, v in self.extensions.items():
            if k not in data:
                data[k] = v
        return data


class SkinSkillSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., pattern=r"^SKIN_[A-Z0-9_]{2,32}$")
    name: str = Field(..., min_length=2, max_length=48)
    desc: str = Field(..., min_length=2, max_length=160)


class EnemyEntitySpec(BaseModel):
    """Canonical enemy schema matching all 17 real fields in data/liaozhai_bestiary.json.

    Never forces `enemy_id` or `boss` on legacy JSON; both remain optional/derived.
    """

    model_config = ConfigDict(extra="forbid")

    slot: int = Field(..., ge=0, le=4)
    name: str = Field(..., min_length=2, max_length=48)
    story: str = Field(..., min_length=2, max_length=48)
    sprite_mi: str = Field(..., min_length=4, max_length=160)
    mat: str = Field(..., min_length=4, max_length=160)
    hp: int = Field(..., ge=1, le=2000)
    shield: int = Field(default=0, ge=0, le=500)
    atk: int = Field(..., ge=0, le=200)
    element: EnemyElement
    weakness: EnemyElement
    stagger: int = Field(..., ge=1, le=12)
    xp: int = Field(..., ge=0, le=1000)
    ore: int = Field(..., ge=0, le=20)
    skin_skill: SkinSkillSpec
    base_pos: tuple[float, float, float]

    # Optional real fields present on subsets of waves
    initial_statuses: list[str] | None = None
    elite: bool | None = None

    # Optional derived/version metadata (never required in legacy JSON)
    enemy_id: str | None = Field(default=None, pattern=r"^ENM_[A-Z0-9_]{2,48}$")
    boss: bool | None = None
    schema_version: str | None = None
    content_version: str | None = None
    extensions: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _validate_and_capture_extensions(cls, raw: Any) -> Any:
        return _partition_safe_extensions(raw, frozenset(cls.model_fields.keys()))

    def resolved_enemy_id(self, wave_num: int) -> str:
        return self.enemy_id or f"ENM_W{wave_num}_S{self.slot}"

    def is_boss_entity(self) -> bool:
        if self.boss is not None:
            return self.boss
        return "BOSS" in self.name.upper()

    def to_runtime_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json", exclude_none=True, exclude={"extensions"})
        data["base_pos"] = list(self.base_pos)
        for k, v in self.extensions.items():
            if k not in data:
                data[k] = v
        return data


class WaveSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wave_num: int = Field(..., ge=1, le=20)
    title: str = Field(..., min_length=2, max_length=120)
    lore_quote: str = Field(..., min_length=2, max_length=240)
    unlock_hint: str = Field(..., min_length=2, max_length=240)
    enemies: list[EnemyEntitySpec] = Field(..., min_length=1, max_length=5)
    difficulty_scale: float | None = Field(default=None, gt=0.0, le=5.0)
    depends_on_wave: int | None = Field(default=None, ge=1, le=20)
    schema_version: str | None = None
    extensions: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _validate_and_capture_extensions(cls, raw: Any) -> Any:
        return _partition_safe_extensions(raw, frozenset(cls.model_fields.keys()))

    def to_runtime_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json", exclude_none=True, exclude={"enemies", "extensions"})
        data["enemies"] = [e.to_runtime_dict() for e in self.enemies]
        for k, v in self.extensions.items():
            if k not in data:
                data[k] = v
        return data


class BestiaryCatalogSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=2, max_length=120)
    source: str = Field(..., min_length=2, max_length=120)
    waves: list[WaveSpec] = Field(..., min_length=1)
    schema_version: str | None = None
    extensions: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _validate_and_capture_extensions(cls, raw: Any) -> Any:
        return _partition_safe_extensions(raw, frozenset(cls.model_fields.keys()))

    def to_runtime_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json", exclude_none=True, exclude={"waves", "extensions"})
        data["waves"] = [w.to_runtime_dict() for w in self.waves]
        for k, v in self.extensions.items():
            if k not in data:
                data[k] = v
        return data


class EventOptionSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(..., min_length=2, max_length=120)
    effect_desc: str = Field(..., min_length=2, max_length=240)
    action: str = Field(..., pattern=r"^[A-Z][A-Z0-9_]{2,48}$")
    tint: EventTint
    extensions: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _validate_and_capture_extensions(cls, raw: Any) -> Any:
        return _partition_safe_extensions(raw, frozenset(cls.model_fields.keys()))

    def to_runtime_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json", exclude_none=True, exclude={"extensions"})
        for k, v in self.extensions.items():
            if k not in data:
                data[k] = v
        return data


class EncounterSpec(BaseModel):
    """Canonical schema for 《聊斋志异》 narrative encounters/events in data/liaozhai_events.json."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., pattern=r"^EVT_[A-Z0-9_]{2,48}$")
    title: str = Field(..., min_length=2, max_length=120)
    lore: str = Field(..., min_length=2, max_length=400)
    options: list[EventOptionSpec] = Field(..., min_length=1, max_length=5)
    schema_version: str | None = None
    extensions: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _validate_and_capture_extensions(cls, raw: Any) -> Any:
        return _partition_safe_extensions(raw, frozenset(cls.model_fields.keys()))

    def to_runtime_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json", exclude_none=True, exclude={"options", "extensions"})
        data["options"] = [o.to_runtime_dict() for o in self.options]
        for k, v in self.extensions.items():
            if k not in data:
                data[k] = v
        return data


class EventsCatalogSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default="liaozhai-events-v1.0", min_length=2, max_length=48)
    source: str = Field(..., min_length=2, max_length=120)
    events: list[EncounterSpec] = Field(..., min_length=1)
    extensions: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _validate_and_capture_extensions(cls, raw: Any) -> Any:
        return _partition_safe_extensions(raw, frozenset(cls.model_fields.keys()))

    def to_runtime_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json", exclude_none=True, exclude={"events", "extensions"})
        data["events"] = [e.to_runtime_dict() for e in self.events]
        for k, v in self.extensions.items():
            if k not in data:
                data[k] = v
        return data


class CanonicalGameDataBundle(BaseModel):
    """Complete validated game-data snapshot combining cards, bestiary waves, and encounters."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default=GAME_DATA_SCHEMA_VERSION)
    content_version: str = Field(default="0.0.0-baseline")
    cards: list[CardEntitySpec] = Field(..., min_length=1)
    bestiary: BestiaryCatalogSpec
    events: EventsCatalogSpec

    def compute_bundle_sha256(self) -> str:
        def _norm(v: Any) -> Any:
            if v is None or isinstance(v, (bool, int)):
                return v
            if isinstance(v, float):
                if math.isnan(v) or math.isinf(v):
                    raise ValueError("Non-finite float forbidden in canonical bundle hash.")
                if v == 0.0:
                    return 0
                return int(v) if v.is_integer() else v
            if isinstance(v, str):
                return unicodedata.normalize("NFC", v)
            if isinstance(v, dict):
                return {unicodedata.normalize("NFC", str(k)): _norm(val) for k, val in sorted(v.items())}
            if isinstance(v, (list, tuple)):
                return [_norm(item) for item in v]
            raise TypeError(f"Unsupported type in canonical bundle hash: {type(v).__name__}")

        envelope = {
            "scope": "game_data_bundle",
            "name": "liaozhai_wuxing",
            "schema_version": self.schema_version,
            "payload": {
                "cards": [c.to_runtime_dict() for c in self.cards],
                "bestiary": self.bestiary.to_runtime_dict(),
                "events": self.events.to_runtime_dict(),
            },
        }
        raw = json.dumps(_norm(envelope), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()
