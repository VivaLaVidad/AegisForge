"""Convert the supplied music to UE compatible PCM WAV files."""
from pathlib import Path
import subprocess
import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
out = ROOT / "assets/generated/phase_d2_audio"
out.mkdir(parents=True, exist_ok=True)
for src in sorted((ROOT / "assets/audio/phase_b_bgm").glob("*.mp3")):
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
                    "-i", str(src), "-ar", "44100", "-ac", "2", "-c:a",
                    "pcm_s16le", str(out / (src.stem + ".wav"))], check=True)
print(out)
