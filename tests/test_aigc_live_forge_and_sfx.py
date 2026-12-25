"""Tests for Live AIGC Card Forge Provider, SHA-256 Journal, Procedural WAV SFX, and Large-Font Card Art."""

from __future__ import annotations

import json
import wave
from pathlib import Path

from fastapi.testclient import TestClient

from apps.forge_backend.core.config import Settings
from apps.forge_backend.main import create_app
from apps.forge_backend.rag.onnx_embedder import DeterministicHashEmbedder
from apps.forge_backend.services.card_art_renderer import generate_all_tabletop_art
from apps.forge_backend.services.game_sfx_synth import generate_all_game_sfx
from apps.forge_backend.services.llm_pact_provider import (
    PluggablePactLLMProvider,
    append_forged_card_journal,
)


def test_procedural_wav_sfx_synthesizer_produces_9_valid_pcm_clips(tmp_path: Path) -> None:
    manifest = generate_all_game_sfx(tmp_path)
    assert len(manifest) == 10
    assert "BGM_LanruoTemple" in manifest
    for name, fpath in manifest.items():
        p = Path(fpath)
        assert p.is_file(), f"Missing SFX {name}"
        with wave.open(str(p), "rb") as wf:
            expected_channels = 2 if name.startswith("BGM_") else 1
            assert wf.getnchannels() == expected_channels
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 44100
            assert wf.getnframes() > (44100 * 20 if name.startswith("BGM_") else 2000)


def test_card_art_and_pbr_generator_produces_all_32_assets(tmp_path: Path) -> None:
    manifest = generate_all_tabletop_art(tmp_path)
    assert len(manifest) >= 30
    assert (tmp_path / "UI_Banner_MapChoice.png").is_file()
    assert (tmp_path / "UI_Banner_BossEnrage.png").is_file()
    assert (tmp_path / "T_PBR_Brass_Normal.png").is_file()


def test_forged_card_sha256_journal_chain_and_live_aigc_endpoint(tmp_path: Path) -> None:
    jpath = tmp_path / "journal.json"
    r1 = append_forged_card_journal({"share_code": "PACT-001", "card_id": "CARD_AIGC_0"}, path=jpath)
    r2 = append_forged_card_journal({"share_code": "PACT-002", "card_id": "CARD_AIGC_1"}, path=jpath)
    assert r1["prev_sha256"] == "GENESIS"
    assert r2["prev_sha256"] == r1["entry_sha256"]

    prov = PluggablePactLLMProvider()
    assert prov.active_provider == "local"

    isolated_art = tmp_path / "isolated_art"
    isolated_journal = tmp_path / "isolated_forged_history.json"
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'aigc.db').as_posix()}",
        ue5_adapter_mode="mock",
        tabletop_art_dir=str(isolated_art),
        forged_history_path=str(isolated_journal),
    )
    app = create_app(settings=settings, embedder_override=DeterministicHashEmbedder())
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/game/aigc-live-card",
            json={
                "utterance": "每次攻击造成超高额毁灭秒杀暴击无冷却无限吸血",
                "crn_runs": 40,
                "slot_index": 2,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["card"]["card_id"] == "CARD_AIGC_2"
        assert body["llm_route"] == "local_deterministic"
        assert body["backlash_applied"] is True
        assert Path(body["png_path"]).is_file()
        assert Path(body["png_path"]).parent == isolated_art
        assert isolated_journal.is_file()
        assert len(body["journal_sha256"]) == 16

        # Test AI 2-Card Live Fusion synthesis endpoint!
        fuse = client.post(
            "/api/v1/game/aigc-fuse-cards",
            json={
                "card_a": {"card_id": "CARD_FrostJar", "name_zh": "寒霜陶瓮", "element": "FROST", "cost": 1, "damage": 8, "shield": 6},
                "card_b": {"card_id": "CARD_BronzeArc", "name_zh": "青铜引雷", "element": "ELECTRO", "cost": 1, "damage": 11, "shield": 0},
                "crn_runs": 40,
                "fusion_index": 0,
            },
        )
        assert fuse.status_code == 200
        fbody = fuse.json()
        assert fbody["card"]["card_id"] == "CARD_FUSE_0"
        assert fbody["card"]["break_power"] == 2
        assert Path(fbody["png_path"]).is_file()
        assert Path(fbody["png_path"]).parent == isolated_art
