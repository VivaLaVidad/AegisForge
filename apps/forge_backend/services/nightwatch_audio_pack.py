"""Procedural high-clarity dark-folklore WAV SFX pack generator for 《夜巡司：百鬼档案》.

Produces 8 distinct, warm, non-clipping 44.1 kHz 16-bit PCM WAV sound effects for UE 5.9 import:
  - SFX_NW_Slash.wav        (whoosh + metallic blade ring)
  - SFX_NW_Hit.wav          (crisp muffled impact thump + bronze overtone)
  - SFX_NW_Dodge.wav        (low airy dash sweep)
  - SFX_NW_LanternSkill.wav (pentatonic bronze bell + warm spirit resonance)
  - SFX_NW_ClueInspect.wav  (delicate guzheng/chime discovery arpeggio)
  - SFX_NW_EnemyAttack.wav  (eerie spectral hiss + low pulse)
  - SFX_NW_BossPhase2.wav   (deep temple gong + rising ominous chord)
  - SFX_NW_Victory.wav      (resolving Chinese pentatonic cadence)
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path
from typing import Callable

SAMPLE_RATE = 44100


def _write_wav(path: Path, duration: float, sample_fn: Callable[[float, float, random.Random], float], seed: int = 42) -> dict[str, object]:
    path.parent.mkdir(parents=True, exist_ok=True)
    n_samples = int(SAMPLE_RATE * duration)
    rng = random.Random(seed)
    frames = bytearray()
    peak = 0.0
    raw_samples: list[float] = []
    for i in range(n_samples):
        t = i / SAMPLE_RATE
        u = t / max(duration, 1e-6)
        v = sample_fn(t, u, rng)
        raw_samples.append(v)
        peak = max(peak, abs(v))
    gain = 0.72 / max(peak, 1e-4)
    for v in raw_samples:
        clamped = max(-0.98, min(0.98, v * gain))
        frames.extend(struct.pack("<h", int(clamped * 32767.0)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(bytes(frames))
    return {"file": str(path), "duration_sec": round(duration, 3), "bytes": path.stat().st_size}


def generate_nightwatch_sfx_pack(out_dir: Path) -> list[dict[str, object]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, object]] = []

    # 1. Slash: blade whoosh + metallic shimmer
    def _slash(t: float, u: float, rng: random.Random) -> float:
        env = math.sin(min(1.0, u * 4.5) * math.pi * 0.5) * math.exp(-u * 6.5)
        freq = 580.0 - 360.0 * u
        tone = 0.55 * math.sin(2.0 * math.pi * freq * t) + 0.25 * math.sin(2.0 * math.pi * (freq * 2.13) * t)
        air = 0.35 * (rng.random() * 2.0 - 1.0) * (1.0 - u)
        return env * (tone + air)

    # 2. Hit: punchy sub-thump + bronze resonance
    def _hit(t: float, u: float, rng: random.Random) -> float:
        env = math.exp(-u * 10.0)
        body = math.sin(2.0 * math.pi * (170.0 * math.exp(-u * 3.5) + 55.0) * t)
        clang = 0.28 * math.sin(2.0 * math.pi * 640.0 * t) * math.exp(-u * 16.0)
        return env * (body + clang)

    # 3. Dodge: low-pass wind dash
    def _dodge(t: float, u: float, rng: random.Random) -> float:
        env = math.sin(u * math.pi) * math.exp(-u * 2.2)
        whoosh = math.sin(2.0 * math.pi * (140.0 + 190.0 * (1.0 - u)) * t)
        noise = 0.4 * (rng.random() * 2.0 - 1.0) * (1.0 - 0.5 * u)
        return env * (0.65 * whoosh + noise)

    # 4. Spirit Lantern Skill: bronze temple bell + pentatonic overtone
    def _lantern(t: float, u: float, rng: random.Random) -> float:
        env = min(1.0, u * 18.0) * math.exp(-u * 3.2)
        f0 = 329.63  # E4
        return env * (
            0.55 * math.sin(2.0 * math.pi * f0 * t)
            + 0.30 * math.sin(2.0 * math.pi * (f0 * 1.5) * t)
            + 0.20 * math.sin(2.0 * math.pi * (f0 * 2.0) * t) * math.exp(-u * 4.0)
            + 0.12 * math.sin(2.0 * math.pi * (f0 * 2.756) * t) * math.exp(-u * 6.0)
        )

    # 5. Clue Inspect: 3-note pentatonic chime arpeggio (D5 -> E5 -> A5)
    def _clue(t: float, u: float, rng: random.Random) -> float:
        notes = [(0.0, 587.33), (0.11, 659.25), (0.22, 880.00)]
        val = 0.0
        for start, freq in notes:
            if t >= start:
                dt = t - start
                e = min(1.0, dt * 80.0) * math.exp(-dt * 7.5)
                val += e * (0.7 * math.sin(2.0 * math.pi * freq * dt) + 0.3 * math.sin(2.0 * math.pi * freq * 2.0 * dt))
        return val

    # 6. Enemy Attack: dark ghostly hiss + low sweep
    def _enemy_atk(t: float, u: float, rng: random.Random) -> float:
        env = math.sin(min(1.0, u * 5.0) * math.pi * 0.5) * math.exp(-u * 5.0)
        wail = math.sin(2.0 * math.pi * (240.0 + 110.0 * math.sin(u * math.pi * 2.0)) * t)
        hiss = 0.22 * (rng.random() * 2.0 - 1.0)
        return env * (0.75 * wail + hiss)

    # 7. Boss Phase 2: deep gong + ominous minor fifth drone
    def _boss_p2(t: float, u: float, rng: random.Random) -> float:
        env = min(1.0, u * 14.0) * math.exp(-u * 2.1)
        gong = (
            0.60 * math.sin(2.0 * math.pi * 92.5 * t)
            + 0.35 * math.sin(2.0 * math.pi * 138.6 * t)
            + 0.22 * math.sin(2.0 * math.pi * 220.0 * t) * math.exp(-u * 3.0)
            + 0.14 * math.sin(2.0 * math.pi * 311.1 * t) * math.exp(-u * 4.5)
        )
        return env * gong

    # 8. Victory: pentatonic resolving fanfare (D4 -> F#4 -> A4 -> D5)
    def _victory(t: float, u: float, rng: random.Random) -> float:
        notes = [(0.0, 293.66), (0.14, 369.99), (0.28, 440.00), (0.44, 587.33)]
        val = 0.0
        for start, freq in notes:
            if t >= start:
                dt = t - start
                e = min(1.0, dt * 60.0) * math.exp(-dt * 4.2)
                val += e * (0.65 * math.sin(2.0 * math.pi * freq * dt) + 0.25 * math.sin(2.0 * math.pi * freq * 2.0 * dt))
        return val

    specs = [
        ("SFX_NW_Slash.wav", 0.22, _slash, 101),
        ("SFX_NW_Hit.wav", 0.18, _hit, 102),
        ("SFX_NW_Dodge.wav", 0.24, _dodge, 103),
        ("SFX_NW_LanternSkill.wav", 0.55, _lantern, 104),
        ("SFX_NW_ClueInspect.wav", 0.52, _clue, 105),
        ("SFX_NW_EnemyAttack.wav", 0.30, _enemy_atk, 106),
        ("SFX_NW_BossPhase2.wav", 0.95, _boss_p2, 107),
        ("SFX_NW_Victory.wav", 0.95, _victory, 108),
    ]
    for fname, dur, fn, seed in specs:
        results.append(_write_wav(out_dir / fname, dur, fn, seed=seed))
    return results


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[3]
    out = repo / "ue5_rift_echoes" / "RawAssets" / "NightWatchAudio"
    res = generate_nightwatch_sfx_pack(out)
    print(f"Generated {len(res)} NightWatch WAV SFX in {out}")
