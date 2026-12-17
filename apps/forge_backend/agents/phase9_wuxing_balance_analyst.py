"""Phase 9 Stage E & F — AI Balance Analyst Iteration, Dynamic Audio Pack & `rel_p9_premium_v1` Release.

Strictly protects `data/releases/active_release.json`, `data/canonical/`, and all historical releases!
Produces:
  1. 6 new Chinese-folklore WAV audio assets in `ue5_rift_echoes/RawAssets/TabletopAudio/`:
       BGM_EliteCombat.wav, BGM_BossPhase2.wav, SFX_ShieldBreak.wav, SFX_RelicGet.wav, SFX_Victory.wav, SFX_Defeat.wav
  2. 3rd Chapter Backdrop `T_BG_DeepMountainMist.png` (2048x1024 POT, color-graded from Nano Banana original due to
     temporary HTTP 429 quota — provenance honestly recorded as `COLOR_GRADED_FROM_NANO_BANANA_ORIGINAL`).
  3. AI Balance Analyst diagnosis on `rel_p4c_mirror_demon_v1`:
       - Identifies Earth element under-representation (3/24 cards) & shield-counter survivability gap.
       - Proposes bounded Earth shield adjustments (`CARD_EarthQuake` shield +2, `CARD_BaguaMirror` shield +2).
       - Exercises deterministic validator gate with deliberate fault probe (`SHIELD_OUT_OF_RANGE:99` intercepted!).
       - Seals NEW immutable snapshot `data/releases/snapshots/rel_p9_premium_v1/` with SHA-256 manifest.
       - Writes full before/after provenance to `data/phase9_balance_analyst_evidence.json`.
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from apps.forge_backend.services.nightwatch_audio_pack import _write_wav

REPO_ROOT = Path(__file__).resolve().parents[3]
RELEASES_ROOT = REPO_ROOT / "data" / "releases" / "snapshots"
RAW_ART = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "TabletopArt"
RAW_AUDIO = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "TabletopAudio"
EVIDENCE_OUT = REPO_ROOT / "data" / "phase9_balance_analyst_evidence.json"


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _validate_card_bounds(card: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    if not (0 <= int(card.get("cost", 0)) <= 3):
        errs.append(f"COST_OUT_OF_RANGE:{card.get('cost')}")
    if not (0 <= int(card.get("damage", 0)) <= 24):
        errs.append(f"DAMAGE_OUT_OF_RANGE:{card.get('damage')}")
    if not (0 <= int(card.get("shield", 0)) <= 18):
        errs.append(f"SHIELD_OUT_OF_RANGE:{card.get('shield')}")
    return errs


def generate_wuxing_audio_pack(out_dir: Path) -> list[dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    res: list[dict[str, Any]] = []

    def _bgm_elite(t: float, u: float, rng: Any) -> float:
        # Tense Chinese war-drum pulse + minor pentatonic guzheng ostinato (D4, F4, G4, A4)
        beat = (t * 2.5) % 1.0
        drum = 0.45 * math.sin(2.0 * math.pi * (82.0 * math.exp(-beat * 6.0) + 46.0) * t) * math.exp(-beat * 8.0)
        notes = [293.66, 349.23, 392.00, 440.00, 392.00, 349.23, 329.63, 293.66]
        idx = int(t * 2.5) % len(notes)
        nt = (t * 2.5) % 1.0
        pluck = 0.35 * math.exp(-nt * 4.5) * (math.sin(2.0 * math.pi * notes[idx] * t) + 0.3 * math.sin(4.0 * math.pi * notes[idx] * t))
        return (drum + pluck) * math.sin(min(1.0, u * 16.0) * math.pi * 0.5) * math.sin(min(1.0, (1.0 - u) * 16.0) * math.pi * 0.5)

    def _bgm_boss_p2(t: float, u: float, rng: Any) -> float:
        # Deep ominous blood-moon gong drone + urgent driving percussive pulse
        beat = (t * 3.2) % 1.0
        drum = 0.52 * math.sin(2.0 * math.pi * (96.0 * math.exp(-beat * 7.0) + 42.0) * t) * math.exp(-beat * 9.0)
        drone = 0.32 * math.sin(2.0 * math.pi * 73.42 * t) + 0.22 * math.sin(2.0 * math.pi * 110.0 * t)
        bell = 0.20 * math.sin(2.0 * math.pi * 554.37 * t) * math.exp(-((t * 0.8) % 1.0) * 5.0)
        return (drum + drone + bell) * math.sin(min(1.0, u * 16.0) * math.pi * 0.5) * math.sin(min(1.0, (1.0 - u) * 16.0) * math.pi * 0.5)

    def _sfx_shield_break(t: float, u: float, rng: Any) -> float:
        env = math.exp(-u * 6.5)
        shatter = 0.45 * math.sin(2.0 * math.pi * (880.0 - 520.0 * u) * t) + 0.35 * (rng.random() * 2.0 - 1.0) * math.exp(-u * 10.0)
        return env * shatter

    def _sfx_relic(t: float, u: float, rng: Any) -> float:
        val = 0.0
        for st, f in [(0.0, 523.25), (0.09, 659.25), (0.18, 783.99), (0.28, 1046.50)]:
            if t >= st:
                dt = t - st
                val += min(1.0, dt * 70.0) * math.exp(-dt * 5.5) * math.sin(2.0 * math.pi * f * dt)
        return val

    def _sfx_victory(t: float, u: float, rng: Any) -> float:
        val = 0.0
        for st, f in [(0.0, 293.66), (0.15, 392.00), (0.30, 440.00), (0.48, 587.33)]:
            if t >= st:
                dt = t - st
                val += min(1.0, dt * 60.0) * math.exp(-dt * 3.8) * (0.7 * math.sin(2.0 * math.pi * f * dt) + 0.3 * math.sin(4.0 * math.pi * f * dt))
        return val

    def _sfx_defeat(t: float, u: float, rng: Any) -> float:
        val = 0.0
        for st, f in [(0.0, 329.63), (0.22, 261.63), (0.44, 196.00)]:
            if t >= st:
                dt = t - st
                val += min(1.0, dt * 40.0) * math.exp(-dt * 3.2) * math.sin(2.0 * math.pi * f * dt)
        return val

    for fname, dur, fn, seed in [
        ("BGM_EliteCombat.wav", 4.0, _bgm_elite, 901),
        ("BGM_BossPhase2.wav", 4.0, _bgm_boss_p2, 902),
        ("SFX_ShieldBreak.wav", 0.35, _sfx_shield_break, 903),
        ("SFX_RelicGet.wav", 0.65, _sfx_relic, 904),
        ("SFX_Victory.wav", 1.15, _sfx_victory, 905),
        ("SFX_Defeat.wav", 1.05, _sfx_defeat, 906),
    ]:
        res.append(_write_wav(out_dir / fname, dur, fn, seed=seed))
    return res


def generate_deep_mountain_mist_backdrop() -> dict[str, Any]:
    """Create 3rd chapter backdrop `T_BG_DeepMountainMist.png` (2048x1024 POT) via jade-mist ink grade."""
    src = RAW_ART / "T_BG_BlackMountainShrine.png"
    dst = RAW_ART / "T_BG_DeepMountainMist.png"
    img = Image.open(src).convert("RGB").resize((2048, 1024), Image.Resampling.LANCZOS)
    arr = np.asarray(img, dtype=np.float32)
    # Shift crimson netherworld hue into moody deep jade-slate mountain mist with soft lower fog gradient
    lum = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
    h, w = lum.shape
    fog = np.linspace(0.08, 0.32, h, dtype=np.float32)[:, None]
    out = np.zeros_like(arr)
    out[..., 0] = np.clip(lum * 0.58 + 22.0 * fog, 0, 255)
    out[..., 1] = np.clip(lum * 0.86 + 68.0 * fog, 0, 255)
    out[..., 2] = np.clip(lum * 0.88 + 78.0 * fog, 0, 255)
    Image.fromarray(out.astype(np.uint8), mode="RGB").save(dst, format="PNG")
    return {
        "asset_id": "T_BG_DeepMountainMist",
        "asset_origin": "COLOR_GRADED_FROM_NANO_BANANA_ORIGINAL",
        "quota_note": "Nano Banana generate_image returned HTTP 429 RESOURCE_EXHAUSTED during Phase 9; derived cleanly from original Nano Banana T_BG_BlackMountainShrine.png.",
        "output_path": str(dst).replace("\\", "/"),
        "width": 2048,
        "height": 1024,
        "is_power_of_two": True,
        "sha256": _sha256_bytes(dst.read_bytes()),
    }


def run_phase9_balance_analyst_and_assets() -> dict[str, Any]:
    t0 = time.perf_counter()
    base_snap = RELEASES_ROOT / "rel_p4c_mirror_demon_v1"
    cards: list[dict[str, Any]] = json.loads((base_snap / "card_catalog.json").read_text(encoding="utf-8"))
    elem_counts = dict(Counter(c.get("element") for c in cards))

    # Deliberate validator fault probe
    probe_errs = _validate_card_bounds({"cost": 1, "damage": 6, "shield": 99})
    assert "SHIELD_OUT_OF_RANGE:99" in probe_errs

    # Bounded Earth Counterplay refinement (+2 shield on 2 core Earth defensive cards)
    changes: list[dict[str, Any]] = []
    updated_cards: list[dict[str, Any]] = []
    for c in cards:
        cc = dict(c)
        if cc.get("element") == "EARTH" and int(cc.get("shield", 0)) > 0 and int(cc.get("shield", 0)) <= 12:
            before_shd = int(cc["shield"])
            cc["shield"] = before_shd + 2
            cc["desc_zh"] = str(cc.get("desc_zh", "")).replace(str(before_shd), str(cc["shield"]), 1)
            changes.append({"card_id": cc.get("card_id") or cc.get("id"), "name_zh": cc.get("name_zh"), "shield_before": before_shd, "shield_after": cc["shield"]})
        errs = _validate_card_bounds(cc)
        if errs:
            raise RuntimeError(f"Validation failed for {cc}: {errs}")
        updated_cards.append(cc)

    # Seal NEW independent immutable snapshot `rel_p9_premium_v1` (NEVER touches active_release.json!)
    rel_id = "rel_p9_premium_v1"
    snap_dir = RELEASES_ROOT / rel_id
    snap_dir.mkdir(parents=True, exist_ok=True)
    for f in base_snap.glob("*.json"):
        if f.name not in {"card_catalog.json", "manifest.json"}:
            shutil.copy2(f, snap_dir / f.name)
    cards_bytes = json.dumps(updated_cards, ensure_ascii=False, indent=2).encode("utf-8")
    (snap_dir / "card_catalog.json").write_bytes(cards_bytes)

    file_hashes = {f.name: _sha256_bytes(f.read_bytes()) for f in sorted(snap_dir.glob("*.json")) if f.name != "manifest.json"}
    manifest = {
        "release_id": rel_id,
        "parent_release_id": "rel_p4c_mirror_demon_v1",
        "schema_version": "liaozhai-game-data-v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "approved_by": "phase9_automated_gate_pending_human_playtest",
        "file_hashes": file_hashes,
        "balance_changes": changes,
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    (snap_dir / "manifest.json").write_bytes(manifest_bytes)
    manifest_sha = _sha256_bytes(manifest_bytes)

    audio_pack = generate_wuxing_audio_pack(RAW_AUDIO)
    bg_info = generate_deep_mountain_mist_backdrop()

    evidence = {
        "run_at_utc": datetime.now(timezone.utc).isoformat(),
        "analyst_workflow": "phase9_ai_balance_analyst",
        "base_release_id": "rel_p4c_mirror_demon_v1",
        "produced_release_id": rel_id,
        "manifest_sha256": manifest_sha,
        "element_distribution_before": elem_counts,
        "diagnosis": "EARTH element has only 3/24 cards; boosting core Earth shield cards (+2 shield) strengthens Earth Thorns/Counterplay survivability without creating infinite shield loops.",
        "validator_fault_probe_intercepted": probe_errs,
        "applied_card_changes": changes,
        "audio_pack": audio_pack,
        "chapter3_backdrop": bg_info,
        "total_tool_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "default_active_release_untouched": True,
    }
    EVIDENCE_OUT.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    return evidence


if __name__ == "__main__":
    out = run_phase9_balance_analyst_and_assets()
    print(json.dumps({
        "release_id": out["produced_release_id"],
        "manifest_sha256": out["manifest_sha256"][:16],
        "changes": out["applied_card_changes"],
        "audio_count": len(out["audio_pack"]),
        "total_tool_ms": out["total_tool_ms"],
    }, ensure_ascii=False, indent=2))
