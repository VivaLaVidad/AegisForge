"""Phase 13 — Focused Verification Suite for 「荒祠狐魅」 Assets, 2.5D State Machine, Events & Audio Binding."""

from __future__ import annotations

import hashlib
import json
import sys
import wave
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
UE_PY_ROOT = REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
if str(UE_PY_ROOT) not in sys.path:
    sys.path.insert(0, str(UE_PY_ROOT))

from aegis_tools import _headless_unreal_shim  # noqa: E402

sys.modules.setdefault("unreal", _headless_unreal_shim)

from aegis_tools import rift_table_game  # noqa: E402
from aegis_tools.phase13_liaozhai_25d_stage import (  # noqa: E402
    FOX_AUDIO_MAP,
    Phase13Liaozhai25DStageManager,
)

ART_P13 = REPO_ROOT / "artifacts" / "phase13"
RAW_P13 = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "Phase13_FoxSpirit"


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _resolve_repo_path(raw: str) -> Path:
    norm = raw.replace("\\", "/")
    for prefix in ("D:/Workspace/AegisForge/", "D:/Workspace/AegisForge"):
        if norm.startswith(prefix):
            rel = norm[len(prefix) :].lstrip("/")
            return REPO_ROOT / rel if rel else REPO_ROOT
    return Path(raw)


def test_p13_character_and_vfx_assets_manifest_and_pot_integrity() -> None:
    manifest_p = ART_P13 / "assets_qa_manifest.json"
    assert manifest_p.is_file()
    data = json.loads(manifest_p.read_text(encoding="utf-8"))
    assert data["qa_passed"] is True
    assert data["pot_verified"] is True
    assert data["atlas"]["size"] == [2048, 2048]
    assert data["atlas"]["grid"] == [4, 4]
    assert data["atlas"]["total_frames"] == 16
    assert len(data["frames"]) == 16

    atlas_p = _resolve_repo_path(data["atlas"]["path"])
    assert atlas_p.is_file()
    assert _sha256(atlas_p) == data["atlas"]["sha256"]

    vfx_p = _resolve_repo_path(data["vfx_assets"]["foxfire_atlas"]["path"])
    assert vfx_p.is_file()
    assert data["vfx_assets"]["foxfire_atlas"]["size"] == [2048, 1024]
    assert _sha256(vfx_p) == data["vfx_assets"]["foxfire_atlas"]["sha256"]

    tail_p = _resolve_repo_path(data["spirit_tail_layer"]["path"])
    assert tail_p.is_file()
    assert _sha256(tail_p) == data["spirit_tail_layer"]["sha256"]


def test_p13_dedicated_fox_audio_suite_zero_clipping_and_present() -> None:
    audio_m = json.loads((ART_P13 / "audio_qa_manifest.json").read_text(encoding="utf-8"))
    assert audio_m["total_assets"] == 8
    assert audio_m["all_zero_clipping"] is True
    assert len(FOX_AUDIO_MAP) == 8

    for item in audio_m["assets"]:
        wav_p = RAW_P13 / "Audio" / item["file"]
        rev_p = ART_P13 / "audio" / item["file"]
        assert wav_p.is_file() and rev_p.is_file()
        assert _sha256(wav_p) == item["sha256"]
        with wave.open(str(wav_p), "rb") as wf:
            assert wf.getframerate() == 44100
            assert wf.getnframes() > 20000


def test_p13_fox_spirit_runtime_state_machine_structured_events_and_audio_binding() -> None:
    pc = _headless_unreal_shim.PlayerController()
    sess = rift_table_game.RiftTableRuntime(pc, enable_onboarding=False)
    sess.enable_phase13_fox = True
    sess.start_new_run(open_class_select=False)

    assert len(sess.enemies) >= 1
    fox = sess.enemies[0]
    assert fox["name"] == "荒祠狐魅"
    assert fox["element"] == "FIRE" and fox["weakness"] == "WATER"
    assert fox["intent_type"] == "FOX_FIRE"

    p13: Phase13Liaozhai25DStageManager = sess.p13_stage
    assert p13 is not None
    assert 0 in p13.enemy_slots and p13.enemy_slots[0]["is_fox"] is True

    # 1. Verify Idle does NOT misfire Fox-Fire skill SFX before skill triggers
    pre_keys = [a["audio_key"] for a in p13.audio_trigger_log]
    assert "FOXFIRE_SPAWN" not in pre_keys
    assert "FOXFIRE_IMPACT" not in pre_keys

    # 2. Observe telegraph -> FOX_OBSERVE_TELEGRAPH + FOX_CHARGE
    p13.set_fox_observe(0, trigger_audio=True)
    assert p13.enemy_slots[0]["state"] == "OBSERVE"

    # 3. Fox-Fire 4-stage skill progression (Prep -> Launch -> Flight -> Impact -> Dissipate)
    p13.trigger_fox_fire_skill(0)
    assert p13.enemy_slots[0]["state"] == "ATTACK"
    for _ in range(32):
        sess.elapsed_time += 0.05
        p13.tick(0.05)

    # 4. Hit React on non-lethal damage
    sess._damage_enemy(fox, 10, "WATER", " 测试寒水")
    assert fox["hp"] > 0
    assert p13.enemy_slots[0]["state"] == "HIT_REACT"

    # 5. Death on lethal damage + dissolve ticks
    sess._damage_enemy(fox, fox["hp"] + 20, "WATER", " 测试斩魅", big=True)
    assert fox["hp"] == 0
    assert p13.enemy_slots[0]["state"] == "DEATH"
    assert p13.enemy_slots[0]["dead"] is True
    for _ in range(25):
        sess.elapsed_time += 0.08
        p13.tick(0.08)

    # Verify required structured event protocol fields on EVERY event
    required_fields = {
        "event_id", "event_type", "source_id", "target_id",
        "position", "direction", "skill_id", "animation_state",
        "timestamp", "sequence_number",
    }
    ev_types = set()
    seqs = []
    for ev in p13.structured_event_log:
        assert required_fields.issubset(ev.keys())
        ev_types.add(ev["event_type"])
        seqs.append(ev["sequence_number"])
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    assert {
        "ENTITY_SPAWNED",
        "FOX_OBSERVE_TELEGRAPH",
        "FOX_FIRE_CAST_START",
        "FOX_FIRE_PROJECTILE_LAUNCH",
        "FOX_FIRE_IMPACT",
        "FOX_FIRE_DISSIPATE",
        "ENTITY_HIT_REACT",
        "ENTITY_DEATH",
    }.issubset(ev_types)

    # Verify all Fox combat audio cues bound strictly to real combat lifecycle
    audio_keys = {a["audio_key"] for a in p13.audio_trigger_log}
    assert {"FOX_CHARGE", "FOXFIRE_SPAWN", "FOXFIRE_FLIGHT", "FOXFIRE_IMPACT", "FOX_HIT", "FOX_DEATH"}.issubset(audio_keys)

    # Verify all 5 core animation states logged
    states_seen = {s["state"] for s in p13.fox_state_history}
    assert {"IDLE", "OBSERVE", "ATTACK", "HIT_REACT", "DEATH"}.issubset(states_seen)


def test_p13_real_ue5_pie_evidence_and_comparison_artifacts_exist() -> None:
    ev_p = ART_P13 / "phase13_pie_acceptance_evidence.json"
    assert ev_p.is_file()
    ev = json.loads(ev_p.read_text(encoding="utf-8"))
    assert ev["status"] == "PASSED"
    assert ev["fox_rig_active"] is True
    assert ev["human_playtest_performed"] is False
    assert ev["video_frames_count"] >= 10
    assert (ART_P13 / "before" / "01_before_wave1_ordinary_combat_p121.png").is_file()
    assert (ART_P13 / "comparison_before_vs_after.png").is_file()
    assert (ART_P13 / "video" / "phase13_fox_spirit_combat.gif").is_file()
    for name, spath in ev["captured_shots"].items():
        assert _resolve_repo_path(spath).is_file(), f"Missing PIE shot: {name}"
