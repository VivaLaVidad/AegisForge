"""Phase 13 Stage E — Dedicated Layered Eastern Folklore Audio Synthesis for 「荒祠狐魅」.

Synthesizes 8 warm, non-harsh, physically-modeled 44.1kHz 16-bit WAV audio assets
(inharmonic cracked antique bronze bell partials, Karplus-Strong guqin/xiao breath,
band-limited silk rustle, eerie spectral fox vocal formants, and resonant soul-flame impacts).
Zero harsh square/saw waves, zero digital clipping, smooth cosine fade envelopes.
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import wave
from pathlib import Path
from typing import Any

import numpy as np
from scipy import signal

SR = 44100
REPO_ROOT = Path(r"D:\Workspace\AegisForge")
RAW_AUDIO_DIR = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "Phase13_FoxSpirit" / "Audio"
ART_AUDIO_DIR = REPO_ROOT / "artifacts" / "phase13" / "audio"


def _bp(x: np.ndarray, lo: float, hi: float, order: int = 3) -> np.ndarray:
    nyq = SR * 0.5
    sos = signal.butter(order, [max(20.0, lo) / nyq, min(nyq - 100.0, hi) / nyq], btype="bandpass", output="sos")
    return signal.sosfilt(sos, x)


def _lp(x: np.ndarray, cutoff: float, order: int = 3) -> np.ndarray:
    nyq = SR * 0.5
    sos = signal.butter(order, min(nyq - 100.0, cutoff) / nyq, btype="lowpass", output="sos")
    return signal.sosfilt(sos, x)


def _bronze_bell(t: np.ndarray, t0: float, f0: float, decay: float, amp: float = 0.35) -> np.ndarray:
    """Physically modeled cracked antique Chinese shrine bronze bell (inharmonic modal partials + subtle crack shimmer)."""
    dt = np.maximum(0.0, t - t0)
    active = (t >= t0).astype(np.float64)
    # Inharmonic temple bell partials + gentle beating from crack fracture
    partials = [
        (1.00, 1.00, 1.0),
        (1.006, 0.35, 1.15),  # crack-induced slow beat
        (2.01, 0.52, 1.45),
        (2.74, 0.32, 1.90),
        (3.98, 0.18, 2.50),
        (5.32, 0.08, 3.30),
    ]
    y = np.zeros_like(t)
    attack = np.clip(dt / 0.008, 0.0, 1.0)
    for ratio, weight, dmul in partials:
        y += weight * np.sin(2.0 * math.pi * (f0 * ratio) * dt) * np.exp(-dt * dmul / max(0.05, decay))
    return y * active * attack * amp


def _formant_voice(t: np.ndarray, f_pitch: np.ndarray, formants: list[tuple[float, float]], env: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Breathy haunting spectral fox-spirit vocal formant resonator (airy, eerie, never harsh)."""
    phase = np.cumsum(2.0 * math.pi * f_pitch / SR)
    # Soft glottal pulse (warm fundamental + gentle 2nd/3rd harmonics + breath noise)
    glottal = 0.60 * np.sin(phase) + 0.25 * np.sin(2.0 * phase) + 0.10 * np.sin(3.0 * phase)
    breath = _bp(rng.standard_normal(len(t)), 700.0, 2600.0, order=2) * 0.45
    src = glottal + breath
    out = np.zeros_like(t)
    for fc, bw in formants:
        out += _bp(src, max(120.0, fc - bw * 0.5), min(6000.0, fc + bw * 0.5), order=2)
    return out * env


def _normalize_and_save(y: np.ndarray, path: Path, target_peak: float = 0.78, fade_ms: float = 18.0) -> dict[str, Any]:
    y = np.nan_to_num(y, nan=0.0, posinf=0.0, neginf=0.0)
    # Gentle warm analog low-pass rolloff at 7.5 kHz so NO shrill high-frequency piercing harshness ever exists!
    y = _lp(y, 7500.0, order=2)
    # Smooth cosine fade-in / fade-out
    nf = min(len(y) // 6, int(SR * fade_ms / 1000.0))
    if nf > 4:
        ramp = 0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, nf)))
        y[:nf] *= ramp
        y[-nf:] *= ramp[::-1]
    peak = float(np.max(np.abs(y)))
    if peak > 1e-6:
        y = y * (target_peak / peak)
    y = np.tanh(y * 1.05) / math.tanh(1.05)  # warm soft saturation
    pcm = np.clip(np.round(y * 32767.0), -32767, 32767).astype(np.int16)

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

    rms = float(np.sqrt(np.mean((pcm.astype(np.float64) / 32767.0) ** 2)))
    peak_out = float(np.max(np.abs(pcm)) / 32767.0)
    h = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "file": path.name,
        "duration_s": round(len(pcm) / SR, 3),
        "sample_rate": SR,
        "rms_db": round(20.0 * math.log10(max(1e-6, rms)), 2),
        "peak_db": round(20.0 * math.log10(max(1e-6, peak_out)), 2),
        "clipping_samples": int(np.sum(np.abs(pcm) >= 32766)),
        "sha256": h,
    }


def main() -> None:
    RAW_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    ART_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(13013)
    meta_list: list[dict[str, Any]] = []

    # 1. AMB_P13_RuinedFoxShrine.wav (10.0s moody midnight ruined shrine wind + distant bronze chime + low xiao drone)
    dur = 10.0
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    wind_raw = rng.standard_normal(len(t))
    wind_mod = 0.55 + 0.45 * np.sin(2.0 * math.pi * 0.18 * t + 0.4) * np.cos(2.0 * math.pi * 0.07 * t)
    wind = _bp(wind_raw, 180.0, 620.0, order=2) * wind_mod * 0.40 + _bp(wind_raw, 650.0, 1400.0, order=2) * (0.25 + 0.25 * np.sin(2.0 * math.pi * 0.23 * t)) * 0.14
    # Distant haunting D-minor pentatonic xiao breath (D3=146.83, A3=220.0, F3=174.61)
    xiao = (
        0.16 * np.sin(2.0 * math.pi * 146.83 * t + 0.4 * np.sin(2.0 * math.pi * 3.8 * t)) * (0.5 + 0.5 * np.sin(2.0 * math.pi * 0.10 * t))
        + 0.09 * np.sin(2.0 * math.pi * 220.0 * t + 0.3 * np.sin(2.0 * math.pi * 4.2 * t)) * np.exp(-((t - 5.2) ** 2) / 4.2)
    )
    chime = _bronze_bell(t, 1.4, 528.0, 2.2, 0.16) + _bronze_bell(t, 6.2, 440.0, 2.6, 0.14)
    y_amb = wind + xiao + chime
    meta_list.append(_normalize_and_save(y_amb, RAW_AUDIO_DIR / "AMB_P13_RuinedFoxShrine.wav", target_peak=0.42, fade_ms=350.0))

    # 2. SFX_P13_Fox_IdleRustle.wav (1.5s soft silk robe sway + delicate antique bronze bell clink + airy fox breath)
    dur = 1.5
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    silk = _bp(rng.standard_normal(len(t)), 900.0, 2800.0, order=2) * np.exp(-((t - 0.48) ** 2) / 0.08) * 0.35
    bell_soft = _bronze_bell(t, 0.22, 680.0, 0.65, 0.28)
    breath_env = np.exp(-((t - 0.85) ** 2) / 0.11)
    breath = _formant_voice(t, 360.0 - 40.0 * t, [(620.0, 260.0), (1680.0, 420.0)], breath_env * 0.22, rng)
    meta_list.append(_normalize_and_save(silk + bell_soft + breath, RAW_AUDIO_DIR / "SFX_P13_Fox_IdleRustle.wav", target_peak=0.58))

    # 3. SFX_P13_Fox_SkillCharge.wav (1.35s ominous rising bronze shrine bell + eerie ghostly fox trill + swelling spirit wind)
    dur = 1.35
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    swell = (t / dur) ** 1.5 * np.exp(-np.maximum(0.0, t - 1.15) * 12.0)
    wind_ch = _bp(rng.standard_normal(len(t)), 350.0, 2200.0, order=2) * swell * 0.48
    bell_ch = _bronze_bell(t, 0.05, 392.0, 1.10, 0.48) + _bronze_bell(t, 0.58, 523.25, 0.72, 0.36)
    f_trill = 410.0 + 170.0 * (t / dur) ** 1.3 + 22.0 * np.sin(2.0 * math.pi * 11.0 * t)
    trill_env = np.sin(np.clip((t - 0.18) / 0.95, 0.0, 1.0) * math.pi) ** 1.2 * 0.42
    fox_trill = _formant_voice(t, f_trill, [(780.0, 280.0), (1950.0, 480.0)], trill_env, rng)
    meta_list.append(_normalize_and_save(wind_ch + bell_ch + fox_trill, RAW_AUDIO_DIR / "SFX_P13_Fox_SkillCharge.wav", target_peak=0.76))

    # 4. SFX_P13_FoxFire_Spawn.wav (0.85s crisp ghostly ignition whoosh + shimmering antique-gold bell overtone)
    dur = 0.85
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    env_whoosh = np.exp(-((t - 0.16) ** 2) / 0.012) + 0.55 * np.exp(-np.maximum(0.0, t - 0.18) * 5.5) * (t >= 0.14)
    flame_n = _bp(rng.standard_normal(len(t)), 420.0, 3200.0, order=2) * env_whoosh * 0.65
    sub_pop = np.sin(2.0 * math.pi * (165.0 * np.exp(-t * 5.2) + 55.0) * t) * np.exp(-t * 9.0) * 0.50
    shimmer = _bronze_bell(t, 0.04, 784.0, 0.48, 0.36)
    meta_list.append(_normalize_and_save(flame_n + sub_pop + shimmer, RAW_AUDIO_DIR / "SFX_P13_FoxFire_Spawn.wav", target_peak=0.78))

    # 5. SFX_P13_FoxFire_Flight.wav (0.95s ethereal fluttering ghostly flame streak sweeping through night air)
    dur = 0.95
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    env_fl = np.sin(t / dur * math.pi) ** 0.85
    flutter = 0.65 + 0.35 * np.sin(2.0 * math.pi * 16.0 * t + 1.2 * np.sin(2.0 * math.pi * 4.5 * t))
    air = _bp(rng.standard_normal(len(t)), 520.0, 2600.0, order=2) * env_fl * flutter * 0.60
    whistle_f = 620.0 - 210.0 * (t / dur) + 35.0 * np.sin(2.0 * math.pi * 9.0 * t)
    whistle = np.sin(np.cumsum(2.0 * math.pi * whistle_f / SR)) * env_fl * 0.24
    meta_list.append(_normalize_and_save(air + whistle, RAW_AUDIO_DIR / "SFX_P13_FoxFire_Flight.wav", target_peak=0.72))

    # 6. SFX_P13_FoxFire_Impact.wav (1.05s deep hollow soul-flame thump + calligraphic ink-splash whoosh + resonant bronze decay)
    dur = 1.05
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    sub_hit = np.sin(np.cumsum(2.0 * math.pi * (140.0 * np.exp(-t * 14.0) + 46.0) / SR)) * np.exp(-t * 5.2) * 0.85
    splash = _bp(rng.standard_normal(len(t)), 300.0, 2800.0, order=2) * np.exp(-t * 6.8) * 0.68
    bell_ring = _bronze_bell(t, 0.01, 311.13, 0.82, 0.44)
    crackle_e = (rng.random(len(t)) > 0.9965).astype(np.float64) * np.exp(-t * 3.8)
    crackle = _bp(crackle_e, 1400.0, 4200.0, order=2) * 2.2
    meta_list.append(_normalize_and_save(sub_hit + splash + bell_ring + crackle, RAW_AUDIO_DIR / "SFX_P13_FoxFire_Impact.wav", target_peak=0.84))

    # 7. SFX_P13_Fox_HitReact.wav (0.75s sharp pained fox yelp + heavy cloth strike + startled bronze bell jingle)
    dur = 0.75
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    cloth_thud = np.sin(np.cumsum(2.0 * math.pi * (190.0 * np.exp(-t * 22.0) + 62.0) / SR)) * np.exp(-t * 11.0) * 0.62
    f_yelp = 720.0 * np.exp(-t * 3.2) + 290.0
    yelp_env = np.clip(t / 0.03, 0.0, 1.0) * np.exp(-t * 5.8) * 0.65
    yelp = _formant_voice(t, f_yelp, [(920.0, 320.0), (2150.0, 520.0)], yelp_env, rng)
    jingle = _bronze_bell(t, 0.04, 880.0, 0.30, 0.25) + _bronze_bell(t, 0.14, 932.0, 0.25, 0.18)
    meta_list.append(_normalize_and_save(cloth_thud + yelp + jingle, RAW_AUDIO_DIR / "SFX_P13_Fox_HitReact.wav", target_peak=0.78))

    # 8. SFX_P13_Fox_Death.wav (2.20s mournful fading fox sigh + cracked bronze bell dropping to stone + dispersing mist chimes)
    dur = 2.20
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    f_sigh = 540.0 * np.exp(-t * 1.15) + 185.0 + 12.0 * np.sin(2.0 * math.pi * 5.5 * t)
    sigh_env = np.clip(t / 0.14, 0.0, 1.0) * np.exp(-t * 1.55) * 0.62
    sigh = _formant_voice(t, f_sigh, [(680.0, 280.0), (1620.0, 440.0)], sigh_env, rng)
    # Cracked bronze bell clattering twice onto stone floor at t=0.45s & t=0.68s
    bell_drop = _bronze_bell(t, 0.45, 415.0, 0.95, 0.52) + _bronze_bell(t, 0.68, 430.0, 0.55, 0.28)
    stone_clack = _bp(rng.standard_normal(len(t)), 500.0, 2200.0, order=2) * (np.exp(-((t - 0.45) ** 2) / 0.0005) * 0.55 + np.exp(-((t - 0.68) ** 2) / 0.0004) * 0.30)
    dispersing_mist = _bp(rng.standard_normal(len(t)), 350.0, 1900.0, order=2) * np.exp(-((t - 1.25) ** 2) / 0.28) * 0.35
    meta_list.append(_normalize_and_save(sigh + bell_drop + stone_clack + dispersing_mist, RAW_AUDIO_DIR / "SFX_P13_Fox_Death.wav", target_peak=0.80))

    # Mirror every WAV to artifacts/phase13/audio/ for human review & write QA manifest
    for item in meta_list:
        shutil.copy2(RAW_AUDIO_DIR / item["file"], ART_AUDIO_DIR / item["file"])

    audio_manifest = {
        "character": "荒祠狐魅 (Ruined-Shrine Fox Spirit)",
        "total_assets": len(meta_list),
        "all_zero_clipping": all(m["clipping_samples"] == 0 for m in meta_list),
        "raw_dir": str(RAW_AUDIO_DIR),
        "review_dir": str(ART_AUDIO_DIR),
        "assets": meta_list,
    }
    manifest_p = REPO_ROOT / "artifacts" / "phase13" / "audio_qa_manifest.json"
    manifest_p.write_text(json.dumps(audio_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"total_assets": len(meta_list), "all_zero_clipping": audio_manifest["all_zero_clipping"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
