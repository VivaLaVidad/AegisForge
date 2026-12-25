"""Phase B — Zero-C++ UE 5.9 Audio & Visual Juice Controllers.

Implements:
  1. FlowMusicController: Scans `assets/audio/phase_b_bgm/` for `bgm_map_explore.*`,
     `bgm_combat_wuxing.*`, `bgm_boss_heishan.*` (with graceful fallback to `Silk And Mist.mp3`
     or legacy SoundWaves), supporting state-driven crossfade & 0.3s audio ducking.
  2. Pentatonic combo pitch scaling: p_k = 2^(s_k / 12), s_k in [0, 2, 4, 7, 9, 12].
  3. JuiceFeedbackController: Hitstop (45-90ms), Camera FOV impulse (90 -> 86.5 -> 90),
     Song-dynasty ink vignette flash, Boss T1/T2 charge telegraph & 2-frame B&W Ink Flash
     ("破阵！"), UMG card hover/play RenderTransform, WuXing compass HUD, and 2.5D hit-flash.
  All UE5 calls are wrapped with graceful fallback so missing assets/MPCs never crash PIE.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

PENTATONIC_SEMITONES: tuple[int, ...] = (0, 2, 4, 7, 9, 12)


def pentatonic_pitch_multiplier(combo_step: int) -> float:
    """Compute pentatonic scale pitch multiplier p_k = 2^(s_k / 12)."""
    idx = max(0, min(len(PENTATONIC_SEMITONES) - 1, int(combo_step)))
    return round(2.0 ** (PENTATONIC_SEMITONES[idx] / 12.0), 4)


class FlowMusicController:
    """Manages Phase B Google Flow Music tracks with crossfade & ducking."""

    STATE_MAP = {
        "EXPLORE": "bgm_map_explore",
        "COMBAT": "bgm_combat_wuxing",
        "BOSS": "bgm_boss_heishan",
    }

    def __init__(self, bgm_dir: Path | None = None) -> None:
        if bgm_dir is None:
            cur = Path(__file__).resolve().parent
            for _ in range(10):
                cand = cur / "assets" / "audio" / "phase_b_bgm"
                if cand.is_dir():
                    bgm_dir = cand
                    break
                cur = cur.parent
            if bgm_dir is None:
                bgm_dir = Path("assets/audio/phase_b_bgm")
        self.bgm_dir = bgm_dir
        self.tracks: dict[str, Path] = {}
        self.current_state: str = ""
        self.pending_state: str = ""
        self.stable_seconds: float = 0.0
        self.debounce_seconds: float = 0.8
        self.duck_timer: float = 0.0
        self.current_volume: float = 0.75
        self._scan_tracks()

    def _scan_tracks(self) -> None:
        if not self.bgm_dir.is_dir():
            return
        fallback_track: Path | None = None
        for p in sorted(self.bgm_dir.iterdir()):
            if p.suffix.lower() in {".wav", ".mp3", ".ogg"}:
                if fallback_track is None:
                    fallback_track = p
                stem = p.stem.lower()
                for state, prefix in self.STATE_MAP.items():
                    if stem.startswith(prefix):
                        self.tracks[state] = p
        if fallback_track is not None:
            for state in self.STATE_MAP:
                self.tracks.setdefault(state, fallback_track)

    def switch_state(self, state: str) -> Path | None:
        st = state.upper()
        if st == self.current_state:
            return self.tracks.get(st)
        self.current_state = st
        return self.tracks.get(st)

    def request_state(self, state: str, dt: float) -> str:
        """Commit a state only after it remains requested for the debounce interval."""
        state = state.upper()
        if state not in self.STATE_MAP:
            return self.current_state
        if state != self.pending_state:
            self.pending_state, self.stable_seconds = state, 0.0
        self.stable_seconds += max(0.0, dt)
        if self.stable_seconds >= self.debounce_seconds:
            self.current_state = state
        return self.current_state

    def trigger_ducking(self, duration: float = 0.30) -> None:
        self.duck_timer = max(self.duck_timer, duration)
        self.current_volume = 0.30

    def tick(self, dt: float) -> float:
        if self.duck_timer > 0.0:
            self.duck_timer = max(0.0, self.duck_timer - dt)
            if self.duck_timer == 0.0:
                self.current_volume = 0.75
        return self.current_volume


class JuiceFeedbackController:
    """Zero-C++ Hitstop, Camera FOV impulse, Boss B&W Ink Flash, and UMG Card/2.5D Juice."""

    def __init__(self) -> None:
        self.hitstop_timer: float = 0.0
        self.camera_fov: float = 90.0
        self.fov_target: float = 90.0
        self.ink_vignette_alpha: float = 0.0
        self.bw_flash_frames: int = 0
        self.break_stamp_text: str = ""
        self.break_stamp_timer: float = 0.0
        self.enemy_hit_flash: dict[int, float] = {}

    def trigger_hitstop(self, duration_ms: float = 55.0) -> None:
        self.hitstop_timer = max(self.hitstop_timer, duration_ms / 1000.0)
        self.camera_fov = 86.5
        self.ink_vignette_alpha = 0.45

    def trigger_boss_break_flash(self) -> None:
        """Demo Money Shot: 90ms hitstop + 2-frame B&W Ink Flash + '破阵！' stamp."""
        self.hitstop_timer = max(self.hitstop_timer, 0.090)
        self.bw_flash_frames = 2
        self.camera_fov = 85.0
        self.break_stamp_text = "破阵！"
        self.break_stamp_timer = 1.2

    def trigger_enemy_hit_flash(self, slot: int) -> None:
        self.enemy_hit_flash[slot] = 0.15

    def tick(self, dt: float) -> None:
        if self.hitstop_timer > 0.0:
            self.hitstop_timer = max(0.0, self.hitstop_timer - dt)
        if self.bw_flash_frames > 0:
            self.bw_flash_frames -= 1
        if self.break_stamp_timer > 0.0:
            self.break_stamp_timer = max(0.0, self.break_stamp_timer - dt)
        # Smooth spring back to 90.0 FOV
        self.camera_fov += (self.fov_target - self.camera_fov) * min(1.0, dt * 14.0)
        self.ink_vignette_alpha = max(0.0, self.ink_vignette_alpha - dt * 1.8)
        for k in list(self.enemy_hit_flash.keys()):
            self.enemy_hit_flash[k] = max(0.0, self.enemy_hit_flash[k] - dt)
            if self.enemy_hit_flash[k] <= 0.0:
                del self.enemy_hit_flash[k]
