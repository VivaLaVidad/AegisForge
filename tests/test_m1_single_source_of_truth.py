"""M1 Regression Suite 2: Single Source of Truth Enforcement & Corrupted Release Fail-Closed."""

from __future__ import annotations

import inspect
import json
import shutil
from pathlib import Path

import pytest

from apps.forge_backend.game_data.loaders.canonical_loader import (
    CanonicalDataSourceError,
    CanonicalGameDataLoader,
)
from apps.forge_backend.game_data.release.release_manager import ContentReleaseManager
from apps.forge_backend.services import balance_auditor, card_art_renderer

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_m1_backend_consumers_share_single_canonical_source_with_no_hardcoded_catalog() -> None:
    """Verify card_art_renderer and balance_auditor read from CanonicalGameDataLoader, not hardcoded literals."""
    renderer_src = inspect.getsource(card_art_renderer)
    auditor_src = inspect.getsource(balance_auditor)

    assert "load_canonical_card_dicts" in renderer_src
    assert '"CARD_EmberSlash"' not in renderer_src
    assert "load_canonical_card_dicts" in auditor_src
    assert "load_canonical_bestiary_waves" in auditor_src
    assert "from apps.forge_backend.services.card_art_renderer import CARD_CATALOG" not in auditor_src

    loader = CanonicalGameDataLoader(repo_root=REPO_ROOT)
    canonical_cards = loader.load_card_dicts()
    assert card_art_renderer.CARD_CATALOG == canonical_cards
    assert balance_auditor._load_bestiary_waves() == loader.load_bestiary_waves()


def test_m1_active_release_change_propagates_to_loader_without_code_edits(tmp_path: Path) -> None:
    """Publishing a new release in an isolated tmp_path immediately changes CanonicalGameDataLoader output."""
    canon_dir = tmp_path / "data" / "canonical"
    rel_root = tmp_path / "data" / "releases"
    shutil.copytree(REPO_ROOT / "data" / "canonical", canon_dir)

    mgr = ContentReleaseManager(rel_root)
    mgr.create_draft_release(
        release_id="rel_v1",
        content_version="1.0.0",
        source_dir=canon_dir,
        source_version="test-v1",
        change_summary="Initial isolated snapshot",
    )
    mgr.validate_release("rel_v1", strict_copy_as_blocker=True)
    mgr.approve_release("rel_v1", approved_by="qa", reason="approved")
    mgr.publish_release("rel_v1")

    loader = CanonicalGameDataLoader(repo_root=tmp_path)
    assert loader.resolve_source_metadata()["source_tag"] == "release:rel_v1"
    v1_cards = {c["card_id"]: c for c in loader.load_card_dicts()}
    assert v1_cards["CARD_EmberSlash"]["damage"] == 14

    # Modify canonical source in tmp_path and publish rel_v2
    cards_path = canon_dir / "card_catalog.json"
    edited = json.loads(cards_path.read_text(encoding="utf-8"))
    for c in edited:
        if c["card_id"] == "CARD_EmberSlash":
            c["damage"] = 17
    cards_path.write_text(json.dumps(edited, ensure_ascii=False, indent=2), encoding="utf-8")

    mgr.create_draft_release(
        release_id="rel_v2",
        content_version="1.1.0",
        source_dir=canon_dir,
        source_version="test-v2",
        parent_release_id="rel_v1",
        change_summary="Buff CARD_EmberSlash damage 14 -> 17 in isolated test",
    )
    mgr.validate_release("rel_v2", strict_copy_as_blocker=True)
    mgr.approve_release("rel_v2", approved_by="qa", reason="approved")
    mgr.publish_release("rel_v2")

    assert loader.resolve_source_metadata()["source_tag"] == "release:rel_v2"
    v2_cards = {c["card_id"]: c for c in loader.load_card_dicts()}
    assert v2_cards["CARD_EmberSlash"]["damage"] == 17


def test_m1_loader_fails_closed_on_corrupted_active_release_instead_of_silent_fallback(tmp_path: Path) -> None:
    """If an active release entity file or manifest is tampered with, loader MUST raise CanonicalDataSourceError."""
    canon_dir = tmp_path / "data" / "canonical"
    rel_root = tmp_path / "data" / "releases"
    shutil.copytree(REPO_ROOT / "data" / "canonical", canon_dir)

    mgr = ContentReleaseManager(rel_root)
    mgr.create_draft_release(
        release_id="rel_tamper",
        content_version="1.0.0",
        source_dir=canon_dir,
        source_version="test",
        change_summary="Snapshot for tamper test",
    )
    mgr.validate_release("rel_tamper", strict_copy_as_blocker=True)
    mgr.approve_release("rel_tamper", approved_by="qa", reason="ok")
    mgr.publish_release("rel_tamper")

    # Tamper with card_catalog.json inside the published snapshot
    snap_cards = rel_root / "snapshots" / "rel_tamper" / "card_catalog.json"
    snap_cards.write_text(snap_cards.read_text(encoding="utf-8") + "\n", encoding="utf-8")

    loader = CanonicalGameDataLoader(repo_root=tmp_path)
    with pytest.raises(CanonicalDataSourceError, match="SHA-256 mismatch"):
        loader.load_bundle()
