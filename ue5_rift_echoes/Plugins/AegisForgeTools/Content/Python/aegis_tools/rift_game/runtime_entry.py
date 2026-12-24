"""Phase D-1 Modular Package: Unified Runtime Entry Facade."""
from __future__ import annotations

from aegis_tools.rift_game.combat_flow import resolve_boss_intent_cycle
from aegis_tools.rift_game.juice_audio import (
    PENTATONIC_SEMITONES,
    FlowMusicController,
    JuiceFeedbackController,
    pentatonic_pitch_multiplier,
)
from aegis_tools.rift_game.map_economy import (
    compute_capped_max_hp,
    evaluate_event_tradeoff_summary,
)
from aegis_tools.rift_game.state import ELEM_ZH_MAP, WUXING_ELEMENTS, RunTelemetrySnapshot
from aegis_tools.rift_game.ui_hud import (
    SONG_STAMP_LABELS,
    DamagePopupSpec,
    build_damage_popup_spec,
    build_wuxing_compass_state,
)

__all__ = [
    "ELEM_ZH_MAP",
    "WUXING_ELEMENTS",
    "RunTelemetrySnapshot",
    "PENTATONIC_SEMITONES",
    "FlowMusicController",
    "JuiceFeedbackController",
    "pentatonic_pitch_multiplier",
    "resolve_boss_intent_cycle",
    "compute_capped_max_hp",
    "evaluate_event_tradeoff_summary",
    "SONG_STAMP_LABELS",
    "DamagePopupSpec",
    "build_damage_popup_spec",
    "build_wuxing_compass_state",
]
