"""Phase 12.1 — High-Craft Eastern Dark-Fantasy Music & Physical Five-Element Combat SFX Synthesizer.

Produces 12 playable 44.1kHz 16-bit PCM WAV files into BOTH:
  - D:/Workspace/AegisForge/ue5_rift_echoes/RawAssets/TabletopAudio/
  - D:/Workspace/AegisForge/artifacts/phase12_1/audio/

Tracks (seamless crossfade loops):
  1. AMB_DeepMountainWind.wav   (18s: pine wind, distant temple bronze bell, mountain night insects)
  2. BGM_NormalCombat.wav       (20s: D minor pentatonic Guqin + woodblock + frame drum, 108 BPM)
  3. BGM_EliteCombat.wav        (20s: TreeDemon Elite — urgent Pipa tremolo + bamboo Dizi + syncopated drums, 126 BPM)
  4. BGM_BossPhase1.wav         (20s: Black Mountain Phase 1 — low Xiao + heavy Taiko + netherworld bronze bell, 96 BPM)
  5. BGM_BossPhase2.wav         (20s: Black Mountain Phase 2 Blood-Moon — 144 BPM double-time war ostinato + brassy drone + cymbals)
Combat & 5-Element SFX:
  6. SFX_Elem_Metal.wav         (Longquan Jian steel ring + razor sword-qi air slice)
  7. SFX_Elem_Wood.wav          (Whipping thorn vine growth + snapping ancient bark)
  8. SFX_Elem_Water.wav         (Cold wave surge + crystalline frost freeze & shatter)
  9. SFX_Elem_Fire.wav          (Cinnabar paper talisman ignite + roaring flame detonation)
 10. SFX_Elem_Earth.wav         (Seismic sub-bass ground crack + erupting obsidian rock pillars)
 11. SFX_ShieldClang.wav        (Octagonal bronze Bagua shield resonant parry)
 12. SFX_BossHeavySlam.wav      (Colossal obsidian warhammer seismic smash)
"""

from __future__ import annotations

import hashlib
import json
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, lfilter

SR = 44100
RAW_AUDIO_DIR = Path(r"D:\Workspace\AegisForge\ue5_rift_echoes\RawAssets\TabletopAudio")
ART_AUDIO_DIR = Path(r"D:\Workspace\AegisForge\artifacts\phase12_1\audio")


def _butter_filter(sig: np.ndarray, cutoff, btype: str = "low", order: int = 3) -> np.ndarray:
    nyq = 0.5 * SR
    if isinstance(cutoff, (tuple, list)):
        wn = [max(0.001, min(0.99, c / nyq)) for c in cutoff]
    else:
        wn = max(0.001, min(0.99, cutoff / nyq))
    b, a = butter(order, wn, btype=btype)
    return lfilter(b, a, sig)


def _save_wav(name: str, sig: np.ndarray) -> dict:
    peak = float(np.max(np.abs(sig))) if sig.size else 1.0
    if peak > 1e-6:
        sig = sig / max(peak, 1.0) * 0.88
    pcm = np.clip(sig * 32767.0, -32768, 32767).astype(np.int16)
    RAW_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    ART_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    paths = [RAW_AUDIO_DIR / name, ART_AUDIO_DIR / name]
    for p in paths:
        with wave.open(str(p), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SR)
            wf.writeframes(pcm.tobytes())
    raw_bytes = paths[0].read_bytes()
    return {
        "file": name,
        "duration_sec": round(len(pcm) / SR, 2),
        "bytes": len(raw_bytes),
        "sha256": hashlib.sha256(raw_bytes).hexdigest()[:16],
        "playable_path": str(paths[1]),
    }


def _seamless_loop(sig: np.ndarray, xfade_sec: float = 0.8) -> np.ndarray:
    n_xf = min(int(xfade_sec * SR), len(sig) // 6)
    if n_xf <= 10:
        return sig
    fade_out = np.linspace(1.0, 0.0, n_xf)
    fade_in = np.linspace(0.0, 1.0, n_xf)
    head = sig[:n_xf] * fade_in + sig[-n_xf:] * fade_out
    out = sig[:-n_xf].copy()
    out[:n_xf] = head
    return out


def _karplus_pluck(freq: float, dur: float, decay: float = 0.996, brightness: float = 0.5) -> np.ndarray:
    n = int(dur * SR)
    period = max(2, int(round(SR / max(30.0, freq))))
    rng = np.random.default_rng(int(freq * 100) % 99991)
    buf = rng.uniform(-1.0, 1.0, period)
    buf -= np.mean(buf)
    buf = _butter_filter(buf, min(14000.0, 1800.0 + brightness * 9000.0), "low", 2)
    out = np.zeros(n, dtype=np.float64)
    # Fast vectorized Karplus-Strong block approx via harmonic waveguide sum for ultra-crisp Guqin/Pipa timbre
    t = np.arange(n) / SR
    for h in range(1, 9):
        hf = freq * h
        if hf > SR * 0.45:
            break
        amp = (1.0 / (h ** (1.25 - 0.45 * brightness)))
        tau = max(0.08, (dur * 0.55) / (h ** 0.75)) * (0.65 + 0.5 * (decay - 0.99) * 100.0)
        tau = max(0.07, min(dur * 1.4, tau))
        vib = 0.0025 * np.sin(2.0 * np.pi * 4.2 * t) if h <= 2 else 0.0
        out += amp * np.sin(2.0 * np.pi * hf * t * (1.0 + vib)) * np.exp(-t / tau)
    # Attack transient click
    att_n = min(n, int(0.012 * SR))
    out[:att_n] += rng.uniform(-0.35, 0.35, att_n) * np.linspace(1.0, 0.0, att_n) * brightness
    return out * np.minimum(1.0, t / 0.006)


def _xiao_flute(freq: float, dur: float, breath: float = 0.14) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(int(freq * 37) % 77773)
    vib = 1.0 + 0.008 * np.sin(2.0 * np.pi * 5.2 * t) * np.minimum(1.0, t / 0.35)
    phase = 2.0 * np.pi * np.cumsum(freq * vib) / SR
    tone = 0.75 * np.sin(phase) + 0.22 * np.sin(2.0 * phase) + 0.08 * np.sin(3.0 * phase)
    noise = _butter_filter(rng.normal(0.0, 1.0, n), (max(120.0, freq * 0.7), min(12000.0, freq * 3.8)), "band", 2)
    env = np.minimum(1.0, t / 0.14) * np.minimum(1.0, np.maximum(0.0, (dur - t) / 0.22))
    return (tone + breath * noise) * env


def _taiko_hit(dur: float = 0.65, f_start: float = 135.0, f_end: float = 48.0, punch: float = 1.0) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(int(f_start * 13))
    f_env = f_end + (f_start - f_end) * np.exp(-t / 0.055)
    phase = 2.0 * np.pi * np.cumsum(f_env) / SR
    body = np.sin(phase) * np.exp(-t / (dur * 0.34))
    slap = _butter_filter(rng.normal(0, 1, n), (300.0, 2600.0), "band", 2) * np.exp(-t / 0.018) * 0.55 * punch
    return (body + slap) * np.minimum(1.0, t / 0.003)


def _bronze_bell(freq: float = 110.0, dur: float = 3.8) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    ratios = [1.0, 2.01, 2.756, 3.89, 5.404]
    amps = [0.65, 0.42, 0.28, 0.16, 0.09]
    decays = [2.4, 1.7, 1.1, 0.65, 0.35]
    sig = np.zeros(n, dtype=np.float64)
    for r, a, d in zip(ratios, amps, decays):
        sig += a * np.sin(2.0 * np.pi * freq * r * t) * np.exp(-t / d)
    return sig * np.minimum(1.0, t / 0.005)


def _add_at(buf: np.ndarray, clip: np.ndarray, t_sec: float, gain: float = 1.0) -> None:
    idx = int(t_sec * SR)
    if idx >= len(buf):
        return
    end = min(len(buf), idx + len(clip))
    buf[idx:end] += clip[: end - idx] * gain


def _synth_amb_deep_mountain() -> np.ndarray:
    dur = 19.0
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(1201)
    # Pine mountain wind sweeping gently across resonant bandpass
    white = rng.normal(0.0, 1.0, n)
    wind_low = _butter_filter(white, (90.0, 420.0), "band", 2) * (0.35 + 0.22 * np.sin(2.0 * np.pi * 0.13 * t))
    wind_hi = _butter_filter(white, (580.0, 1600.0), "band", 2) * (0.12 + 0.09 * np.sin(2.0 * np.pi * 0.21 * t + 1.1))
    buf = wind_low + wind_hi
    # Distant ruined temple bronze bell tolls
    _add_at(buf, _bronze_bell(98.0, 4.5), 1.5, 0.28)
    _add_at(buf, _bronze_bell(110.0, 4.2), 10.2, 0.22)
    # Soft nocturnal mountain cicada / insect shimmer
    insect = np.sin(2.0 * np.pi * 4120.0 * t) * (0.5 + 0.5 * np.sin(2.0 * np.pi * 16.0 * t))
    buf += insect * 0.015 * (0.5 + 0.5 * np.sin(2.0 * np.pi * 0.25 * t))
    return _seamless_loop(buf, 1.0)


def _synth_bgm_normal() -> np.ndarray:
    # 108 BPM D minor pentatonic Guqin + woodblock + subtle drum (20.8s -> 20s loop)
    dur = 20.8
    beat = 60.0 / 108.0
    buf = np.zeros(int(dur * SR), dtype=np.float64)
    # D3=146.83, F3=174.61, G3=196.0, A3=220.0, C4=261.63, D4=293.66, F4=349.23, G4=392.0, A4=440.0
    melody = [293.66, 349.23, 392.0, 440.0, 392.0, 349.23, 293.66, 261.63, 220.0, 261.63, 293.66, 349.23, 392.0, 349.23, 293.66, 220.0]
    bass = [146.83, 146.83, 174.61, 146.83, 130.81, 146.83, 110.0, 146.83]
    for step in range(int(dur / beat)):
        t0 = step * beat
        if step % 2 == 0:
            _add_at(buf, _karplus_pluck(melody[(step // 2) % len(melody)], 1.4, 0.996, 0.55), t0, 0.42)
        if step % 4 == 0:
            _add_at(buf, _karplus_pluck(bass[(step // 4) % len(bass)], 2.2, 0.998, 0.30), t0, 0.48)
            _add_at(buf, _taiko_hit(0.45, 115.0, 48.0, 0.7), t0, 0.42)
        if step % 4 == 2:
            # Crisp wooden temple clapper
            _add_at(buf, _taiko_hit(0.10, 680.0, 420.0, 0.4), t0, 0.22)
        if step % 8 == 0:
            _add_at(buf, _xiao_flute(melody[(step // 4) % len(melody)] * 1.0, beat * 3.6, 0.14), t0 + 0.1, 0.24)
    return _seamless_loop(buf, 0.8)


def _synth_bgm_elite() -> np.ndarray:
    # 126 BPM urgent TreeDemon Elite — rapid Pipa + haunting Dizi + syncopated war drums
    dur = 20.8
    beat = 60.0 / 126.0
    buf = np.zeros(int(dur * SR), dtype=np.float64)
    riff = [293.66, 349.23, 440.0, 392.0, 349.23, 329.63, 293.66, 261.63, 293.66, 440.0, 523.25, 440.0, 392.0, 349.23, 293.66, 220.0]
    for step in range(int(dur / (beat * 0.5))):
        t0 = step * beat * 0.5
        _add_at(buf, _karplus_pluck(riff[step % len(riff)], 0.55, 0.994, 0.82), t0, 0.34 if step % 2 == 0 else 0.22)
        if step % 4 == 0 or step % 8 == 5:
            _add_at(buf, _taiko_hit(0.42, 138.0, 52.0, 0.95), t0, 0.52)
        if step % 8 == 3 or step % 8 == 7:
            _add_at(buf, _taiko_hit(0.14, 520.0, 260.0, 0.6), t0, 0.28)
        if step % 16 == 0:
            _add_at(buf, _xiao_flute(587.33 if (step // 16) % 2 == 0 else 523.25, beat * 3.5, 0.16), t0, 0.30)
            _add_at(buf, _karplus_pluck(110.0 if (step // 16) % 2 else 146.83, 2.2, 0.998, 0.35), t0, 0.50)
    return _seamless_loop(buf, 0.8)


def _synth_bgm_boss_p1() -> np.ndarray:
    # 96 BPM ominous Black Mountain Boss Phase 1 — deep bronze bell + heavy slow Taiko + low Xiao drone
    dur = 20.8
    beat = 60.0 / 96.0
    n = int(dur * SR)
    t = np.arange(n) / SR
    buf = 0.22 * np.sin(2.0 * np.pi * 73.42 * t) * (0.7 + 0.3 * np.sin(2.0 * np.pi * 0.4 * t))
    buf += 0.11 * np.sin(2.0 * np.pi * 110.0 * t)
    boss_notes = [146.83, 155.56, 146.83, 110.0, 146.83, 174.61, 155.56, 130.81]
    for step in range(int(dur / beat)):
        t0 = step * beat
        if step % 2 == 0:
            _add_at(buf, _taiko_hit(0.68, 122.0, 40.0, 1.15), t0, 0.65)
        if step % 4 == 3:
            _add_at(buf, _taiko_hit(0.32, 165.0, 62.0, 0.9), t0, 0.42)
        if step % 4 == 0:
            _add_at(buf, _karplus_pluck(boss_notes[(step // 4) % len(boss_notes)], 1.8, 0.997, 0.5), t0, 0.44)
        if step % 8 == 0:
            _add_at(buf, _bronze_bell(82.41, 3.6), t0, 0.38)
            _add_at(buf, _xiao_flute(boss_notes[(step // 4) % len(boss_notes)] * 2.0, beat * 3.8, 0.18), t0 + 0.15, 0.26)
    return _seamless_loop(buf, 0.8)


def _synth_bgm_boss_p2() -> np.ndarray:
    # 144 BPM Blood-Moon Enrage Phase 2 — ferocious double-time Taiko + relentless Pipa ostinato + brassy war horn + cymbal crashes!
    dur = 20.8
    beat = 60.0 / 144.0
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(6661)
    # Brassy Blood-Moon war-horn harmonic drone
    horn = np.tanh(2.2 * (0.6 * np.sin(2.0 * np.pi * 73.42 * t) + 0.45 * np.sin(2.0 * np.pi * 146.83 * t) + 0.28 * np.sin(2.0 * np.pi * 220.0 * t)))
    buf = horn * 0.26 * (0.65 + 0.35 * np.sin(2.0 * np.pi * 1.2 * t))
    ostinato = [293.66, 311.13, 349.23, 440.0, 466.16, 440.0, 349.23, 311.13]
    for step in range(int(dur / (beat * 0.5))):
        t0 = step * beat * 0.5
        _add_at(buf, _karplus_pluck(ostinato[step % len(ostinato)], 0.42, 0.993, 0.95), t0, 0.38)
        if step % 2 == 0:
            _add_at(buf, _taiko_hit(0.36, 155.0, 44.0, 1.25), t0, 0.62 if step % 4 == 0 else 0.44)
        if step % 8 == 0:
            # Metallic war cymbal crash
            cn = int(0.9 * SR)
            ct = np.arange(cn) / SR
            cym = _butter_filter(rng.normal(0, 1, cn), (3200.0, 12500.0), "band", 2) * np.exp(-ct / 0.28)
            _add_at(buf, cym, t0, 0.32)
            _add_at(buf, _bronze_bell(110.0, 2.2), t0, 0.34)
        if step % 16 == 0:
            _add_at(buf, _xiao_flute(587.33 if (step // 16) % 2 == 0 else 622.25, beat * 3.0, 0.20), t0, 0.32)
    return _seamless_loop(buf, 0.8)


def _synth_sfx_metal() -> np.ndarray:
    dur = 0.78
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(101)
    whoosh = _butter_filter(rng.normal(0, 1, n), (1800.0, 7500.0), "band", 2) * np.exp(-((t - 0.08) / 0.055) ** 2)
    ring = sum(a * np.sin(2.0 * np.pi * f * t) * np.exp(-t / d) for f, a, d in [(1480, 0.45, 0.42), (2640, 0.38, 0.32), (4190, 0.28, 0.22), (6210, 0.16, 0.14)])
    return whoosh * 0.75 + ring * np.minimum(1.0, t / 0.008)


def _synth_sfx_wood() -> np.ndarray:
    dur = 0.85
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(202)
    rustle = _butter_filter(rng.normal(0, 1, n), (400.0, 3200.0), "band", 2) * np.exp(-t / 0.32)
    whip_f = 220.0 + 620.0 * np.exp(-((t - 0.16) / 0.09) ** 2)
    whip = np.sin(2.0 * np.pi * np.cumsum(whip_f) / SR) * np.exp(-t / 0.22) * 0.55
    cracks = np.zeros(n)
    for ct in (0.06, 0.19, 0.34):
        _add_at(cracks, _taiko_hit(0.12, 480.0, 180.0, 0.9), ct, 0.55)
    return rustle * 0.6 + whip + cracks


def _synth_sfx_water() -> np.ndarray:
    dur = 0.90
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(303)
    wave_s = _butter_filter(rng.normal(0, 1, n), (240.0, 2200.0), "band", 2) * np.exp(-((t - 0.14) / 0.14) ** 2) * 0.7
    shatter = np.zeros(n)
    for k, cf in enumerate([2450, 3120, 4280, 5360, 6820]):
        _add_at(shatter, np.sin(2.0 * np.pi * cf * np.arange(int(0.32 * SR)) / SR) * np.exp(-np.arange(int(0.32 * SR)) / (0.09 * SR)), 0.18 + k * 0.025, 0.30)
    return wave_s + shatter


def _synth_sfx_fire() -> np.ndarray:
    dur = 1.05
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(404)
    roar = _butter_filter(rng.normal(0, 1, n), (75.0, 950.0), "band", 2) * np.exp(-t / 0.42) * 0.95
    crackle = _butter_filter(rng.normal(0, 1, n), (2600.0, 9000.0), "band", 2) * np.exp(-t / 0.25) * 0.38
    boom = _taiko_hit(0.55, 160.0, 36.0, 1.2)
    out = roar + crackle
    _add_at(out, boom, 0.04, 0.85)
    return out


def _synth_sfx_earth() -> np.ndarray:
    dur = 1.00
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(505)
    rumble = _butter_filter(rng.normal(0, 1, n), (35.0, 260.0), "band", 2) * np.exp(-t / 0.48) * 1.1
    out = rumble
    for idx, st in enumerate((0.0, 0.11, 0.24)):
        _add_at(out, _taiko_hit(0.45, 125.0 - idx * 14, 34.0, 1.3), st, 0.75)
    return out


def _synth_sfx_shield_clang() -> np.ndarray:
    dur = 0.70
    n = int(dur * SR)
    t = np.arange(n) / SR
    bell = _bronze_bell(340.0, dur)
    hit = _taiko_hit(0.14, 540.0, 210.0, 1.0)
    out = bell * 0.75
    _add_at(out, hit, 0.0, 0.65)
    return out


def _synth_sfx_boss_heavy_slam() -> np.ndarray:
    dur = 1.25
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(707)
    sub = _taiko_hit(0.95, 130.0, 28.0, 1.6)
    clang = _bronze_bell(138.0, 1.1)
    debris = _butter_filter(rng.normal(0, 1, n), (120.0, 1800.0), "band", 2) * np.exp(-t / 0.40) * 0.65
    out = debris
    _add_at(out, sub, 0.02, 1.0)
    _add_at(out, clang, 0.02, 0.48)
    return out


def main() -> None:
    manifest = []
    jobs = [
        ("AMB_DeepMountainWind.wav", _synth_amb_deep_mountain),
        ("BGM_NormalCombat.wav", _synth_bgm_normal),
        ("BGM_EliteCombat.wav", _synth_bgm_elite),
        ("BGM_BossPhase1.wav", _synth_bgm_boss_p1),
        ("BGM_BossPhase2.wav", _synth_bgm_boss_p2),
        ("SFX_Elem_Metal.wav", _synth_sfx_metal),
        ("SFX_Elem_Wood.wav", _synth_sfx_wood),
        ("SFX_Elem_Water.wav", _synth_sfx_water),
        ("SFX_Elem_Fire.wav", _synth_sfx_fire),
        ("SFX_Elem_Earth.wav", _synth_sfx_earth),
        ("SFX_ShieldClang.wav", _synth_sfx_shield_clang),
        ("SFX_BossHeavySlam.wav", _synth_sfx_boss_heavy_slam),
    ]
    for name, fn in jobs:
        info = _save_wav(name, fn())
        manifest.append(info)
        print(f"[AUDIO] {name}: {info['duration_sec']}s ({info['bytes']}B) sha256={info['sha256']}")

    out_json = ART_AUDIO_DIR / "audio_manifest.json"
    out_json.write_text(json.dumps({"sample_rate": SR, "tracks": manifest}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] Synthesized {len(manifest)} playable WAV assets -> {out_json}")


if __name__ == "__main__":
    main()
