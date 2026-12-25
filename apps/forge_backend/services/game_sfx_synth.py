"""AAA Studio Warm-Mastered Ancient Chinese Guofeng BGM & Combat SFX Synthesizer (44.1kHz PCM WAV).

Studio Audio Mastering Standard (Anti-Fatigue & Zero Harsh Treble):
- Every clip passes through a 2-pole warm mastering lowpass filter (12dB/oct <= 3.1kHz) + analog tanh
  soft-saturation + anti-click attack/release envelope + calibrated per-category headroom (0.26..0.62),
  eliminating ALL piercing 3kHz-9kHz digital spikes on laptop speakers and headphones!
- BGM_LanruoTemple.wav (32s seamless stereo loop): warm Karplus-Strong silk Guqin + mellow Xiao flute
  + distant deep temple bell + soft mountain breeze.
- 9 warm, weighty Guofeng combat SFX (soft parchment hover, silk-sleeve card play, deep furnace boom,
  rolling low thunder, mellow jade chime, warm bronze Bagua shield, regal low-mid Bianzhong arpeggio,
  deep anvil hammer + soft quench hiss, heavy Taiko war-drum hit).
"""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 44100


def _one_pole_lowpass(x: np.ndarray, cutoff_hz: float) -> np.ndarray:
    rc = 1.0 / (2.0 * math.pi * max(20.0, cutoff_hz))
    dt = 1.0 / SAMPLE_RATE
    alpha = dt / (rc + dt)
    out = np.empty_like(x, dtype=np.float32)
    y = 0.0
    for i in range(len(x)):
        y += alpha * (float(x[i]) - y)
        out[i] = y
    return out


def _two_pole_warm_lpf(x: np.ndarray, cutoff_hz: float) -> np.ndarray:
    """12dB/oct warm analog rolloff removing harsh metallic upper harmonics."""
    return _one_pole_lowpass(_one_pole_lowpass(x, cutoff_hz), cutoff_hz * 1.15)


def _warm_master(
    samples: np.ndarray,
    lpf_hz: float = 2800.0,
    target_peak: float = 0.56,
    attack_s: float = 0.008,
    release_s: float = 0.035,
) -> np.ndarray:
    """Apply studio warm EQ rolloff, soft tape saturation, anti-click fades, and calibrated headroom."""
    if samples.ndim == 2:
        l_ch = _warm_master(samples[:, 0], lpf_hz=lpf_hz, target_peak=target_peak, attack_s=attack_s, release_s=release_s)
        r_ch = _warm_master(samples[:, 1], lpf_hz=lpf_hz, target_peak=target_peak, attack_s=attack_s, release_s=release_s)
        return np.stack([l_ch, r_ch], axis=-1)

    sig = _two_pole_warm_lpf(samples.astype(np.float32), lpf_hz)
    # Remove any DC offset
    sig = sig - float(np.mean(sig))
    # Anti-click soft attack & release envelope
    n = len(sig)
    att_n = min(n // 3, max(1, int(attack_s * SAMPLE_RATE)))
    rel_n = min(n // 2, max(1, int(release_s * SAMPLE_RATE)))
    sig[:att_n] *= np.linspace(0.0, 1.0, att_n, dtype=np.float32) ** 0.8
    sig[-rel_n:] *= np.linspace(1.0, 0.0, rel_n, dtype=np.float32) ** 1.2
    # Gentle analog tanh saturation for round, weighty punch
    peak = float(np.max(np.abs(sig))) + 1e-9
    sig = np.tanh((sig / peak) * 1.35) / math.tanh(1.35)
    return (sig * target_peak).astype(np.float32)


def _write_wav(path: Path, samples: np.ndarray) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(samples, -0.95, 0.95)
    pcm = (clipped * 32767.0).astype(np.int16)
    channels = 2 if pcm.ndim == 2 and pcm.shape[1] == 2 else 1
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())
    return path


def _bandpass_noise(n: int, low_hz: float, high_hz: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(n).astype(np.float32)
    lp_hi = _one_pole_lowpass(white, high_hz)
    lp_lo = _one_pole_lowpass(lp_hi, low_hz)
    return lp_hi - lp_lo


def _temple_reverb(sig: np.ndarray, wet: float = 0.28, decay: float = 0.44) -> np.ndarray:
    """Warm, darkened temple hall reverb (reverb tail lowpassed at 1800Hz for lush depth)."""
    tail = _one_pole_lowpass(sig.astype(np.float32), 1850.0)
    out = sig.astype(np.float32).copy()
    taps = [(0.039, 0.40), (0.074, 0.31), (0.129, 0.24), (0.197, 0.17), (0.293, 0.11)]
    for delay_s, gain in taps:
        d = int(delay_s * SAMPLE_RATE)
        if d < len(out):
            out[d:] += tail[:-d] * (gain * wet * (decay / 0.45))
    return out


def _karplus_strong_guqin(freq: float, dur_s: float, brightness: float = 0.32, seed: int = 1) -> np.ndarray:
    """Physical Karplus-Strong plucked silk string model with warm paulownia wood body (古琴丝弦)."""
    n = int(dur_s * SAMPLE_RATE)
    period = max(2, int(round(SAMPLE_RATE / max(40.0, freq))))
    rng = np.random.default_rng(seed)
    exc = rng.uniform(-1.0, 1.0, period).astype(np.float32)
    exc = _one_pole_lowpass(exc, 650.0 + brightness * 1350.0)
    buf = np.zeros(n, dtype=np.float32)
    buf[:period] = exc
    damp = 0.9962 if freq < 300.0 else 0.9940
    b = 0.56 + (1.0 - brightness) * 0.22
    a = 1.0 - b
    for i in range(period, n):
        buf[i] = damp * (a * buf[i - period] + b * buf[i - period - 1])
    t = np.linspace(0.0, dur_s, n, endpoint=False, dtype=np.float32)
    att = np.minimum(1.0, t / 0.018)
    rel = np.minimum(1.0, (dur_s - t) / 0.10)
    body = 0.22 * np.sin(2.0 * math.pi * freq * t) * np.exp(-t * 2.1)
    return (buf * att * rel + body).astype(np.float32)


def _xiao_flute_note(freq: float, dur_s: float, seed: int = 7) -> np.ndarray:
    """Mellow low-register bamboo Xiao (洞箫) tone with velvety vibrato and soft breath."""
    n = int(dur_s * SAMPLE_RATE)
    t = np.linspace(0.0, dur_s, n, endpoint=False, dtype=np.float32)
    vib = 1.0 + 0.006 * np.sin(2.0 * math.pi * 4.2 * t) * np.minimum(1.0, t / 0.65)
    phase = 2.0 * math.pi * freq * np.cumsum(vib) / SAMPLE_RATE
    tone = 0.80 * np.sin(phase) + 0.16 * np.sin(2.0 * phase) + 0.06 * np.sin(3.0 * phase)
    breath = _bandpass_noise(n, freq * 0.75, min(2600.0, freq * 2.5), seed) * 0.18
    env = np.minimum(1.0, t / 0.42) * np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.55))
    return ((tone + breath) * env * 0.30).astype(np.float32)


def _warm_bronze_bell(base_freq: float, dur_s: float) -> np.ndarray:
    """Soft felt-mallet Chinese bronze Bianzhong / temple bell (warm fundamental, gentle muted overtones)."""
    n = int(dur_s * SAMPLE_RATE)
    t = np.linspace(0.0, dur_s, n, endpoint=False, dtype=np.float32)
    partials = [(1.0, 0.68, 1.3), (2.005, 0.22, 2.8), (2.75, 0.10, 4.6), (3.98, 0.04, 7.2)]
    sig = np.zeros(n, dtype=np.float32)
    for mult, amp, dec in partials:
        sig += amp * np.sin(2.0 * math.pi * (base_freq * mult) * t) * np.exp(-t * dec)
    att = np.minimum(1.0, t / 0.014)  # Soft wooden/felt mallet strike — zero sharp metallic click!
    return (sig * att).astype(np.float32)


def _mix_into(dst: np.ndarray, src: np.ndarray, start_s: float, gain: float = 1.0) -> None:
    i0 = int(start_s * SAMPLE_RATE)
    if i0 >= len(dst):
        return
    ln = min(len(src), len(dst) - i0)
    dst[i0 : i0 + ln] += src[:ln] * gain


def _synth_bgm_lanruo_temple() -> np.ndarray:
    """32-second seamless stereo loop: Velvety Lanruo Temple Guqin + low Xiao + distant deep bronze bell."""
    dur = 32.0
    n = int(dur * SAMPLE_RATE)
    left = np.zeros(n, dtype=np.float32)
    right = np.zeros(n, dtype=np.float32)

    # 1. Soft distant mountain breeze (warm low-mid bed)
    wind_l = _bandpass_noise(n, 110.0, 560.0, 101) * 0.045
    wind_r = _bandpass_noise(n, 130.0, 520.0, 202) * 0.045
    t_all = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    swell = 0.65 + 0.35 * np.sin(2.0 * math.pi * t_all / 8.0)
    left += wind_l * swell
    right += wind_r * (1.25 - swell * 0.5)

    # 2. Warm D-Yu Pentatonic Guqin melody
    guqin_phrase = [
        (0.0, 146.83, 4.2, 0.28), (1.0, 220.00, 3.2, 0.32), (2.2, 261.63, 2.8, 0.34), (3.5, 293.66, 3.8, 0.36),
        (5.0, 261.63, 2.6, 0.30), (6.2, 220.00, 3.4, 0.32), (7.5, 196.00, 3.6, 0.28),
        (8.0, 146.83, 4.5, 0.26), (9.4, 349.23, 3.0, 0.34), (10.8, 293.66, 3.2, 0.34), (12.2, 261.63, 2.8, 0.30),
        (13.5, 220.00, 3.6, 0.32), (15.0, 174.61, 3.8, 0.28),
        (16.0, 196.00, 4.4, 0.28), (17.2, 293.66, 3.2, 0.34), (18.6, 392.00, 3.0, 0.36), (20.0, 349.23, 3.4, 0.34),
        (21.5, 293.66, 2.8, 0.32), (22.8, 220.00, 3.6, 0.30),
        (24.0, 146.83, 4.8, 0.26), (25.5, 220.00, 3.2, 0.30), (27.0, 196.00, 3.2, 0.28), (28.5, 174.61, 3.4, 0.28),
        (29.8, 146.83, 2.2, 0.26),
    ]
    for idx, (st, fq, nd, br) in enumerate(guqin_phrase):
        note = _karplus_strong_guqin(fq, nd, brightness=br, seed=500 + idx)
        pan_l = 0.60 if idx % 2 == 0 else 0.42
        _mix_into(left, note, st, 0.44 * pan_l)
        _mix_into(right, note, st, 0.44 * (1.0 - pan_l))

    # 3. Mellow lower-register Xiao flute (down a full octave from harsh highs: D4-G4 range!)
    xiao_notes = [
        (3.6, 293.66, 4.2), (9.6, 349.23, 3.8), (13.6, 293.66, 3.2),
        (18.8, 392.00, 3.8), (23.0, 329.63, 3.4), (26.6, 293.66, 4.6),
    ]
    for idx, (st, fq, nd) in enumerate(xiao_notes):
        xn = _xiao_flute_note(fq, nd, seed=900 + idx)
        _mix_into(left, xn, st, 0.26)
        _mix_into(right, xn, st, 0.32)

    # 4. Distant deep Lanruo temple bronze bell (98Hz G2)
    bell = _warm_bronze_bell(98.0, 6.2)
    for bt in (0.0, 8.0, 16.0, 24.0):
        _mix_into(left, bell, bt, 0.24)
        _mix_into(right, bell, bt + 0.018, 0.22)

    left = _temple_reverb(left, wet=0.38, decay=0.50)
    right = _temple_reverb(right, wet=0.40, decay=0.52)
    stereo = np.stack([left, right], axis=-1)
    return _warm_master(stereo, lpf_hz=2400.0, target_peak=0.42, attack_s=0.22, release_s=0.25)


def generate_all_game_sfx(output_dir: str | Path) -> dict[str, str]:
    """Generate 9 warm-mastered Guofeng combat SFX + 1 seamless 32s stereo Lanruo Temple BGM WAV."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}

    # 0. Seamless 32s Lanruo Temple Guqin & Xiao BGM
    files["BGM_LanruoTemple"] = str(_write_wav(out / "BGM_LanruoTemple.wav", _synth_bgm_lanruo_temple()))

    # 1. SFX_CardHover: Ultra-gentle muted wood-block & soft Xuan-paper whisper (ZERO high-pitch beep!)
    n1 = int(0.075 * SAMPLE_RATE)
    t1 = np.linspace(0.0, 0.075, n1, endpoint=False, dtype=np.float32)
    wood_tick = np.sin(2.0 * math.pi * (460.0 - 120.0 * t1 / 0.075) * t1) * np.exp(-t1 * 48.0) * 0.45
    paper_soft = _bandpass_noise(n1, 450.0, 1650.0, 11) * np.exp(-t1 * 36.0) * 0.40
    files["SFX_CardHover"] = str(
        _write_wav(out / "SFX_CardHover.wav", _warm_master(wood_tick + paper_soft, lpf_hz=1750.0, target_peak=0.26, attack_s=0.006, release_s=0.020))
    )

    # 2. SFX_CardPlay: Silky sleeve whoosh + warm low-mid bamboo-jade pluck (NO piercing steel screech!)
    n2 = int(0.24 * SAMPLE_RATE)
    t2 = np.linspace(0.0, 0.24, n2, endpoint=False, dtype=np.float32)
    whoosh = _bandpass_noise(n2, 260.0, 1800.0, 22) * np.sin(math.pi * t2 / 0.24) * 0.65
    pluck = _karplus_strong_guqin(329.63, 0.24, brightness=0.35, seed=23) * 0.48
    files["SFX_CardPlay"] = str(
        _write_wav(out / "SFX_CardPlay.wav", _warm_master(_temple_reverb(whoosh + pluck, 0.20), lpf_hz=2300.0, target_peak=0.46, attack_s=0.010, release_s=0.040))
    )

    # 3. SFX_FireExplosion: Weighty warm furnace sub-boom + deep roaring hearth flame (cinematic, never harsh)
    n3 = int(0.66 * SAMPLE_RATE)
    t3 = np.linspace(0.0, 0.66, n3, endpoint=False, dtype=np.float32)
    roar = _bandpass_noise(n3, 75.0, 820.0, 33) * np.exp(-t3 * 4.2) * 0.85
    sub = np.sin(2.0 * math.pi * (108.0 * np.exp(-t3 * 6.0) + 40.0) * t3) * np.exp(-t3 * 4.8) * 0.88
    ember = _bandpass_noise(n3, 900.0, 2200.0, 34) * np.exp(-t3 * 7.2) * 0.20
    files["SFX_FireExplosion"] = str(
        _write_wav(out / "SFX_FireExplosion.wav", _warm_master(_temple_reverb(roar + sub + ember, 0.26), lpf_hz=2000.0, target_peak=0.60, attack_s=0.012, release_s=0.080))
    )

    # 4. SFX_ElectroZap: Deep distant thunder-clap + warm rolling rumble (NO ear-piercing 8kHz static!)
    n4 = int(0.62 * SAMPLE_RATE)
    t4 = np.linspace(0.0, 0.62, n4, endpoint=False, dtype=np.float32)
    snap = _bandpass_noise(n4, 480.0, 2400.0, 44) * (np.exp(-t4 * 18.0) + 0.45 * np.exp(-np.abs(t4 - 0.08) * 26.0)) * 0.58
    rumble = _bandpass_noise(n4, 48.0, 320.0, 45) * np.exp(-t4 * 3.0) * 0.92
    sub_th = np.sin(2.0 * math.pi * (92.0 * np.exp(-t4 * 4.2) + 38.0) * t4) * np.exp(-t4 * 4.5) * 0.55
    files["SFX_ElectroZap"] = str(
        _write_wav(out / "SFX_ElectroZap.wav", _warm_master(_temple_reverb(snap + rumble + sub_th, 0.30), lpf_hz=2200.0, target_peak=0.56, attack_s=0.010, release_s=0.080))
    )

    # 5. SFX_FrostShatter: Mellow cascading jade chimes (shifted down 1 full octave -> silky crystal water!)
    n5 = int(0.52 * SAMPLE_RATE)
    t5 = np.linspace(0.0, 0.52, n5, endpoint=False, dtype=np.float32)
    s5 = _bandpass_noise(n5, 650.0, 2200.0, 55) * np.exp(-t5 * 11.0) * 0.30
    for st_i, fq in enumerate([587.33, 698.46, 880.00, 1046.50]):
        chime = _warm_bronze_bell(fq, 0.36) * 0.28
        _mix_into(s5, chime, st_i * 0.040, 1.0)
    files["SFX_FrostShatter"] = str(
        _write_wav(out / "SFX_FrostShatter.wav", _warm_master(_temple_reverb(s5, 0.28), lpf_hz=2400.0, target_peak=0.48, attack_s=0.012, release_s=0.060))
    )

    # 6. SFX_ShieldClang: Warm ancient bronze Bagua mirror gong (deep, round, protective 220Hz resonance)
    n6 = int(0.56 * SAMPLE_RATE)
    t6 = np.linspace(0.0, 0.56, n6, endpoint=False, dtype=np.float32)
    gong = _warm_bronze_bell(220.0, 0.56) * 0.85 + _bandpass_noise(n6, 200.0, 1200.0, 66) * np.exp(-t6 * 28.0) * 0.24
    files["SFX_ShieldClang"] = str(
        _write_wav(out / "SFX_ShieldClang.wav", _warm_master(_temple_reverb(gong, 0.28), lpf_hz=2100.0, target_peak=0.50, attack_s=0.014, release_s=0.070))
    )

    # 7. SFX_ComboCrit: Regal low-mid Chinese Bianzhong (编钟) pentatonic chord (warm & heroic!)
    n7 = int(0.84 * SAMPLE_RATE)
    s7 = np.zeros(n7, dtype=np.float32)
    for idx, fq in enumerate([293.66, 349.23, 440.00, 587.33]):
        hit = _warm_bronze_bell(fq, 0.64)
        _mix_into(s7, hit, idx * 0.060, 0.45)
    files["SFX_ComboCrit"] = str(
        _write_wav(out / "SFX_ComboCrit.wav", _warm_master(_temple_reverb(s7, 0.32), lpf_hz=2400.0, target_peak=0.54, attack_s=0.014, release_s=0.090))
    )

    # 8. SFX_AnvilForge: Deep heavy hammer thump + warm singing iron (down 1 octave) + soft quench steam
    n8 = int(0.82 * SAMPLE_RATE)
    t8 = np.linspace(0.0, 0.82, n8, endpoint=False, dtype=np.float32)
    hammer_thud = np.sin(2.0 * math.pi * (125.0 * np.exp(-t8 * 8.0) + 48.0) * t8) * np.exp(-t8 * 18.0) * 0.80
    anvil_ring = _warm_bronze_bell(523.25, 0.82) * 0.58 + _warm_bronze_bell(783.99, 0.82) * 0.22
    steam = _bandpass_noise(n8, 700.0, 2300.0, 88) * np.exp(-np.maximum(0.0, t8 - 0.12) * 5.0) * (t8 > 0.10) * 0.24
    files["SFX_AnvilForge"] = str(
        _write_wav(out / "SFX_AnvilForge.wav", _warm_master(_temple_reverb(hammer_thud + anvil_ring + steam, 0.26), lpf_hz=2300.0, target_peak=0.54, attack_s=0.012, release_s=0.080))
    )

    # 9. SFX_EnemyHit: Rich Taiko war-drum (战鼓) chest thump + muted leather impact (punchy low-end!)
    n9 = int(0.38 * SAMPLE_RATE)
    t9 = np.linspace(0.0, 0.38, n9, endpoint=False, dtype=np.float32)
    drum = np.sin(2.0 * math.pi * (118.0 * np.exp(-t9 * 8.5) + 44.0) * t9) * np.exp(-t9 * 7.8) * 0.92
    crunch = _bandpass_noise(n9, 140.0, 1250.0, 99) * np.exp(-t9 * 20.0) * 0.42
    files["SFX_EnemyHit"] = str(
        _write_wav(out / "SFX_EnemyHit.wav", _warm_master(_temple_reverb(drum + crunch, 0.20), lpf_hz=1750.0, target_peak=0.60, attack_s=0.008, release_s=0.050))
    )

    return files


if __name__ == "__main__":
    res = generate_all_game_sfx(str(Path(__file__).resolve().parents[3] / "ue5_rift_echoes" / "RawAssets" / "Audio"))
    print(f"Generated {len(res)} warm-mastered Guofeng audio assets: {sorted(res.keys())}")
