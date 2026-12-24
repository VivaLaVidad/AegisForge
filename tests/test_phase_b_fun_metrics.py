"""Phase B — Fun Metrics, Flow Music & Juice Unit Tests."""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

from apps.forge_backend.game_data.balance.phase_b_fun_metrics_benchmark import compute_order_gap_sample
from apps.forge_backend.main import app

UE5_PY = Path(__file__).resolve().parents[1] / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
if str(UE5_PY) not in sys.path:
    sys.path.insert(0, str(UE5_PY))

from aegis_tools.rift_game.juice_audio import (
    FlowMusicController,
    JuiceFeedbackController,
    pentatonic_pitch_multiplier,
)


def test_phase_b_order_gap_and_telemetry_api():
    gap = compute_order_gap_sample(2026)
    assert 0.0 <= gap <= 1.0
    client = TestClient(app)
    r = client.get("/api/telemetry/fun-metrics")
    assert r.status_code == 200
    assert "available" in r.json()


def test_phase_b_flow_music_and_juice_controllers():
    fm = FlowMusicController()
    # Silk And Mist.mp3 is present in assets/audio/phase_b_bgm
    trk = fm.switch_state("COMBAT")
    assert trk is not None and trk.is_file()
    fm.trigger_ducking(0.30)
    assert fm.current_volume < 0.5
    fm.tick(0.35)
    assert fm.current_volume == 0.75

    assert pentatonic_pitch_multiplier(0) == 1.0
    assert pentatonic_pitch_multiplier(5) == 2.0

    jc = JuiceFeedbackController()
    jc.trigger_boss_break_flash()
    assert jc.bw_flash_frames == 2
    assert jc.break_stamp_text == "破阵！"
    jc.tick(0.05)
    assert jc.bw_flash_frames == 1
