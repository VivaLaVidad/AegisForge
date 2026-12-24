"""Generate transparent ink textures for the UE editor import step."""
from pathlib import Path
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "generated" / "phase_d2_ink"
SIZE = 512


def make_texture(kind: str) -> Image.Image:
    rng = np.random.default_rng(41)
    canvas = Image.new("L", (SIZE, SIZE))
    draw = ImageDraw.Draw(canvas)
    for i in range(110):
        pts = []
        jitter = rng.normal(0, 2, 80)
        for j in range(80):
            t = j / 79
            if kind in {"ripple", "halo", "bagua"}:
                a = t * math.tau
                r = 56 + (i % 12) * 12 + jitter[j]
                x, y = 256 + r * math.cos(a), 256 + r * math.sin(a)
            elif kind in {"wave", "crescent"}:
                a = -2.7 + t * 2.25
                r = 155 + i * .65 + jitter[j]
                x, y = 232 + r * math.cos(a), 340 + r * math.sin(a)
            else:
                x = 256 + (i-55) * (0.5 + t * 1.3) + 26 * math.sin(t*8+i*.13)
                y = 440 - t * 365 + jitter[j]
                if kind == "crack":
                    x += 45 * math.sin(t*20+i)
            pts.append((x, y))
        if kind == "crescent":
            pts = [(x + i*.12, y + i*.18) for x, y in pts]
        draw.line(pts, fill=int(rng.integers(80, 240)), width=int(rng.integers(1, 5)))
    if kind == "bagua":
        for k in range(8):
            a = k * math.tau / 8
            for off in (-.07, 0, .07):
                r = 205
                x, y = 256+r*math.cos(a+off), 256+r*math.sin(a+off)
                draw.ellipse((x-3,y-3,x+3,y+3), fill=220)
    alpha = np.asarray(canvas.filter(ImageFilter.GaussianBlur(.55))).astype(float)
    grain = rng.uniform(.42, 1.0, alpha.shape)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE]
    edge = np.clip(np.minimum.reduce([xx, yy, SIZE-1-xx, SIZE-1-yy])/28, 0, 1)
    alpha = np.clip(alpha * grain * edge, 0, 255).astype("uint8")
    rgba = np.full((SIZE, SIZE, 4), 255, dtype="uint8")
    rgba[:,:,3] = alpha
    return Image.fromarray(rgba, "RGBA")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name in ("brush", "wave", "crescent", "bagua", "flame", "crack", "halo", "ripple"):
        make_texture(name).save(OUT / f"T_Ink_{name}.png")
    print(OUT)
