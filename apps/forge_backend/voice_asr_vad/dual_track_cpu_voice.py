"""Windows 11 + AMD Ryzen 7 6800H Zero-VRAM Dual-Track CPU Voice Pipeline.

Architecture (verified from Report #4 for Zen 3+ AVX2 without VNNI, 0 MiB VRAM):
- Thread 0 (PortAudio WASAPI C Callback): exclusive=False, auto_convert=True, 256 samples (16ms @ 16kHz),
  pushes float32 mono frames to lock-free queue.SimpleQueue (<0.05ms, zero inference/blocking).
- Thread 1 (Fast-Track Dispatcher):
  - Continuous streaming KWS (sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20, chunk-8 INT8, num_threads=1,
    num_trailing_blanks=0, NO blocking VAD ahead of KWS).
  - Quiet-to-Shout RMS energy gate for monosyllable keywords ("停"/"闪"/"撤") to eliminate false triggers.
  - 0.35s preempt cooldown suppressing slow-track duplicate dispatch after fast-track trigger.
- Thread 2 (Slow-Track Tactical ASR Worker):
  - TEN VAD (16ms/256 samples) or Silero VAD (32ms/512 samples) + SenseVoice-Small INT8 (2024-07-17,
    language="zh", num_threads=2; total threads <= 4 to avoid thrashing 6800H 16MB L3 cache).
- Windows System32\\onnxruntime.dll hijack guard via os.add_dll_directory().
"""

from __future__ import annotations

import math
import os
import queue
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np

SAMPLE_RATE = 16000
CAPTURE_BLOCK_SAMPLES = 256  # 16ms @ 16kHz (1x TEN VAD window, 0.5x Silero VAD window)
MONOSYLLABLE_KEYWORDS = frozenset({"停", "闪", "撤"})
PREEMPT_SUPPRESS_SECONDS = 0.35


def apply_windows_onnxruntime_dll_guard() -> list[str]:
    """Prepend sherpa_onnx/lib DLL search path on Windows to prevent System32 onnxruntime.dll hijacking."""
    added: list[str] = []
    if sys.platform != "win32" or not hasattr(os, "add_dll_directory"):
        return added
    for site_root in sys.path:
        candidate = Path(site_root) / "sherpa_onnx" / "lib"
        if candidate.is_dir():
            os.add_dll_directory(str(candidate))
            added.append(str(candidate))
            break
    return added


@dataclass(frozen=True)
class DualTrackVoiceConfig:
    models_root: Path = Path("D:/DevCaches/ONNX_Models/sherpa_voice")
    vad_type: str = "ten"  # "ten" (16ms) or "silero" (32ms)
    # Hard Ryzen 7 6800H thread budget: 1 + 1 + 2 = 4 threads max (protects 16MB L3 & UE5 1% Low FPS)
    kws_threads: int = 1
    vad_threads: int = 1
    asr_threads: int = 2
    kws_trailing_blanks: int = 0
    vad_threshold: float = 0.55
    vad_min_silence_duration: float = 0.38
    vad_min_speech_duration: float = 0.20
    vad_max_speech_duration: float = 8.0
    quiet_rms_ceiling: float = 0.015
    shout_rms_floor: float = 0.035
    preempt_suppress_sec: float = PREEMPT_SUPPRESS_SECONDS
    vram_mib_footprint: int = 0

    @property
    def total_cpu_threads(self) -> int:
        return self.kws_threads + self.vad_threads + self.asr_threads


class QuietToShoutEnergyGate:
    """Filters monosyllable false triggers during normal speech by requiring a quiet->shout RMS jump."""

    def __init__(
        self,
        *,
        quiet_rms_ceiling: float = 0.015,
        shout_rms_floor: float = 0.035,
        history_frames: int = 16,
    ) -> None:
        self.quiet_rms_ceiling = quiet_rms_ceiling
        self.shout_rms_floor = shout_rms_floor
        self._history: deque[float] = deque(maxlen=history_frames)

    @staticmethod
    def compute_frame_rms(pcm: np.ndarray) -> float:
        if pcm.size == 0:
            return 0.0
        return float(math.sqrt(float(np.mean(pcm.astype(np.float32) ** 2)) + 1e-12))

    def observe(self, rms: float) -> None:
        self._history.append(rms)

    def allow_monosyllable(self, current_rms: float) -> bool:
        if len(self._history) < 8:
            return current_rms >= self.shout_rms_floor
        hist = list(self._history)
        prior_mean = sum(hist[:-4]) / max(len(hist[:-4]), 1)
        recent_peak = max(hist[-4:] + [current_rms])
        return prior_mean <= self.quiet_rms_ceiling and recent_peak >= self.shout_rms_floor


class DualTrackVoiceController:
    """Testable zero-VRAM dual-track coordinator decoupling KWS fast-path & VAD+ASR slow-path."""

    def __init__(
        self,
        config: DualTrackVoiceConfig | None = None,
        *,
        on_emergency: Callable[[str, float], None] | None = None,
        on_tactical: Callable[[str, float], None] | None = None,
    ) -> None:
        self.cfg = config or DualTrackVoiceConfig()
        if self.cfg.total_cpu_threads > 4:
            raise ValueError(
                f"Ryzen 7 6800H L3 cache guard violated: total threads={self.cfg.total_cpu_threads} > 4"
            )
        self.on_emergency = on_emergency or (lambda _kw, _ms: None)
        self.on_tactical = on_tactical or (lambda _txt, _ms: None)
        self.gate = QuietToShoutEnergyGate(
            quiet_rms_ceiling=self.cfg.quiet_rms_ceiling,
            shout_rms_floor=self.cfg.shout_rms_floor,
        )
        self.audio_queue: queue.SimpleQueue[tuple[float, np.ndarray]] = queue.SimpleQueue()
        self.asr_queue: queue.Queue[tuple[float, np.ndarray]] = queue.Queue(maxsize=4)
        self._suppress_tactical_until: float = 0.0
        self.emergency_events: list[str] = []
        self.tactical_events: list[str] = []
        self.suppressed_duplicates: int = 0

    def process_kws_detection(self, keyword: str, frame_rms: float, now_ts: float | None = None) -> bool:
        """Apply monosyllable Quiet-to-Shout gate and arm slow-track duplicate suppression cooldown."""
        now = time.perf_counter() if now_ts is None else now_ts
        kw = keyword.strip()
        if not kw:
            return False
        if kw in MONOSYLLABLE_KEYWORDS and not self.gate.allow_monosyllable(frame_rms):
            self.gate.observe(frame_rms)
            return False
        self.emergency_events.append(kw)
        self._suppress_tactical_until = now + self.cfg.preempt_suppress_sec
        self.on_emergency(kw, 0.0)
        self.gate.observe(frame_rms)
        return True

    def process_tactical_transcript(self, transcript: str, now_ts: float | None = None) -> bool:
        """Emit slow-track tactical transcript unless suppressed by a recent fast-track preemption."""
        now = time.perf_counter() if now_ts is None else now_ts
        if now < self._suppress_tactical_until:
            self.suppressed_duplicates += 1
            return False
        txt = transcript.strip()
        if not txt:
            return False
        self.tactical_events.append(txt)
        self.on_tactical(txt, 0.0)
        return True

    def check_runtime_readiness(self) -> dict[str, Any]:
        """Inspect optional sherpa_onnx/sounddevice packages and downloaded ONNX models on D: drive."""
        has_sherpa = False
        has_sounddevice = False
        try:
            import sherpa_onnx  # noqa: F401
            has_sherpa = True
        except ImportError:
            pass
        try:
            import sounddevice  # noqa: F401
            has_sounddevice = True
        except ImportError:
            pass
        models_dir = self.cfg.models_root
        return {
            "vram_mib_footprint": self.cfg.vram_mib_footprint,
            "total_cpu_threads": self.cfg.total_cpu_threads,
            "vad_type": self.cfg.vad_type,
            "has_sherpa_onnx": has_sherpa,
            "has_sounddevice": has_sounddevice,
            "models_dir": str(models_dir),
            "models_dir_exists": models_dir.is_dir(),
        }
