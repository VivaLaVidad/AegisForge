"""Phase 10 Stage F — Five-Element Distinct SFX & Deep Mountain Ambient Soundscape Generator.

Produces 6 high-clarity 44.1kHz 16-bit PCM WAV assets for 《聊斋志异·五行铸剑》:
  - AMB_DeepMountainWind.wav (layered mountain wind + distant temple bell overtone)
  - SFX_Elem_Metal.wav       (sharp sword-qi metallic slice + high bronze ring)
  - SFX_Elem_Wood.wav        (organic vine whip + bamboo chime rustle)
  - SFX_Elem_Water.wav       (flowing ink-water rush + crystalline frost chime)
  - SFX_Elem_Fire.wav        (vermilion flame burst + warm ember crackle)
  - SFX_Elem_Earth.wav       (deep stone ground tremor + rock-armor impact)
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from apps.forge_backend.services.nightwatch_audio_pack import _write_wav

REPO_ROOT = Path(__file__).resolve().parents[3]
RAW_AUDIO = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "TabletopAudio"


def generate_phase10_audio_upgrade(out_dir: Path = RAW_AUDIO) -> list[dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    res: list[dict[str, Any]] = []

    def _amb_wind(t: float, u: float, rng: Any) -> float:
        fade = math.sin(min(1.0, u * 10.0) * math.pi * 0.5) * math.sin(min(1.0, (1.0 - u) * 10.0) * math.pi * 0.5)
        gust = 0.35 + 0.25 * math.sin(2.0 * math.pi * 0.35 * t)
        wind = gust * (0.28 * (rng.random() * 2.0 - 1.0) * 0.4 + 0.32 * math.sin(2.0 * math.pi * (125.0 + 25.0 * math.sin(t)) * t))
        bell = 0.28 * math.exp(-((t % 3.5) * 1.4)) * (
            math.sin(2.0 * math.pi * 196.0 * t) + 0.4 * math.sin(2.0 * math.pi * 293.66 * t)
        )
        return fade * (wind + bell)

    def _elem_metal(t: float, u: float, rng: Any) -> float:
        env = min(1.0, u * 30.0) * math.exp(-u * 6.0)
        freq = 1320.0 - 480.0 * u
        return env * (
            0.52 * math.sin(2.0 * math.pi * freq * t)
            + 0.32 * math.sin(2.0 * math.pi * (freq * 1.618) * t)
            + 0.18 * (rng.random() * 2.0 - 1.0) * math.exp(-u * 12.0)
        )

    def _elem_wood(t: float, u: float, rng: Any) -> float:
        env = math.sin(min(1.0, u * 6.0) * math.pi * 0.5) * math.exp(-u * 4.5)
        whip = 0.45 * math.sin(2.0 * math.pi * (280.0 + 360.0 * u) * t)
        chime = 0.30 * math.sin(2.0 * math.pi * 587.33 * t) * math.exp(-u * 5.0)
        rustle = 0.25 * (rng.random() * 2.0 - 1.0) * (1.0 - u)
        return env * (whip + chime + rustle)

    def _elem_water(t: float, u: float, rng: Any) -> float:
        env = math.sin(min(1.0, u * 5.0) * math.pi * 0.5) * math.exp(-u * 3.8)
        ripple = 0.42 * math.sin(2.0 * math.pi * (420.0 + 180.0 * math.sin(u * math.pi * 3.0)) * t)
        frost = 0.32 * math.sin(2.0 * math.pi * 1046.5 * t) * math.exp(-u * 7.5)
        spray = 0.22 * (rng.random() * 2.0 - 1.0) * (1.0 - u)
        return env * (ripple + frost + spray)

    def _elem_fire(t: float, u: float, rng: Any) -> float:
        env = min(1.0, u * 22.0) * math.exp(-u * 4.2)
        boom = 0.55 * math.sin(2.0 * math.pi * (145.0 * math.exp(-u * 3.0) + 48.0) * t)
        crackle = 0.42 * (rng.random() * 2.0 - 1.0) * (0.4 + 0.6 * math.exp(-u * 6.0))
        return env * (boom + crackle)

    def _elem_earth(t: float, u: float, rng: Any) -> float:
        env = min(1.0, u * 25.0) * math.exp(-u * 4.8)
        rumble = 0.65 * math.sin(2.0 * math.pi * (88.0 * math.exp(-u * 2.5) + 38.0) * t)
        stone = 0.28 * math.sin(2.0 * math.pi * 210.0 * t) * math.exp(-u * 10.0)
        return env * (rumble + stone)

    specs = [
        ("AMB_DeepMountainWind.wav", 4.0, _amb_wind, 1001),
        ("SFX_Elem_Metal.wav", 0.32, _elem_metal, 1002),
        ("SFX_Elem_Wood.wav", 0.36, _elem_wood, 1003),
        ("SFX_Elem_Water.wav", 0.40, _elem_water, 1004),
        ("SFX_Elem_Fire.wav", 0.42, _elem_fire, 1005),
        ("SFX_Elem_Earth.wav", 0.44, _elem_earth, 1006),
    ]
    for fname, dur, fn, seed in specs:
        res.append(_write_wav(out_dir / fname, dur, fn, seed=seed))
    return res


if __name__ == "__main__":
    out = generate_phase10_audio_upgrade()
    print(json.dumps({"generated": len(out), "files": [Path(x["file"]).name for x in out]}, ensure_ascii=False))
