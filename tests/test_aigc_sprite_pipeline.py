from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from apps.forge_backend.services.aigc_sprite_pipeline import (
    process_aigc_vfx_additive_texture,
    run_batch_sprite_pipeline,
)


def test_aigc_sprite_pipeline_preserves_interior_white_and_passes_qa(tmp_path: Path) -> None:
    """Verify border-seeded flood-fill matting strips exterior white while preserving interior white silk."""
    src = tmp_path / "mock_hero.png"
    img = Image.new("RGB", (512, 512), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    # Dark Gongbi ink outline enclosing a moon-white Hanfu robe core!
    draw.rectangle([160, 80, 352, 440], fill=(248, 248, 246), outline=(22, 18, 16), width=12)
    draw.ellipse([210, 140, 302, 232], fill=(210, 168, 72), outline=(22, 18, 16), width=6)
    img.save(src, "PNG")

    out_dir = tmp_path / "out"
    manifest_path = tmp_path / "manifest.json"
    manifest = run_batch_sprite_pipeline({"CHAR_TestHero": src}, out_dir, manifest_path)

    assert manifest["all_qa_passed"] is True
    assert manifest["total_sprites"] == 1
    rep = manifest["sprites"][0]
    assert rep["width"] == 1024 and rep["height"] == 1024
    assert rep["is_power_of_two"] is True
    assert rep["border_leak_ratio"] == 0.0
    assert len(rep["sha256"]) == 64

    # Verify exterior corner is transparent AND interior moon-white robe center is 100% opaque!
    out_rgba = np.array(Image.open(out_dir / "T_CHAR_TestHero.png"))
    assert int(out_rgba[4, 4, 3]) == 0
    assert int(out_rgba[600, 512, 3]) == 255


def test_aigc_vfx_additive_texture_strips_black_floor_and_feathers_edges(tmp_path: Path) -> None:
    """Verify black-background AIGC VFX art becomes 1024x1024 POT RGBA with zero border leak."""
    src = tmp_path / "mock_vfx.jpg"
    img = Image.new("RGB", (512, 512), (8, 9, 10))  # Slight dark-gray compression noise floor
    draw = ImageDraw.Draw(img)
    draw.ellipse([110, 110, 402, 402], outline=(255, 220, 80), width=24)
    img.save(src, "JPEG")

    dst = tmp_path / "T_VFX_Test.png"
    rep = process_aigc_vfx_additive_texture("VFX_Test", src, dst)
    assert rep.passed is True
    assert rep.width == 1024 and rep.height == 1024
    assert rep.is_power_of_two is True
    assert rep.border_leak_ratio == 0.0
    out_rgba = np.array(Image.open(dst))
    assert int(out_rgba[0, 0, 3]) == 0
    assert int(out_rgba[512, 230, 3]) > 150
