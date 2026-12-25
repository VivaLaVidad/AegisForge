"""M1 Regression Suite 3: Immutable Release Snapshots, Atomic Pointer Switching, Conflict Lock & Rollback."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from apps.forge_backend.game_data.loaders.canonical_loader import CanonicalGameDataLoader
from apps.forge_backend.game_data.release.manifest import (
    CorruptedReleaseError,
    ReleaseAlreadyExistsError,
    ReleaseConflictError,
    ReleaseNotFoundError,
    ReleaseStateError,
    ReleaseStatus,
)
from apps.forge_backend.game_data.release.release_manager import ContentReleaseManager

REPO_ROOT = Path(__file__).resolve().parents[1]


def _setup_isolated_env(tmp_path: Path) -> tuple[Path, ContentReleaseManager]:
    canon_dir = tmp_path / "data" / "canonical"
    rel_root = tmp_path / "data" / "releases"
    shutil.copytree(REPO_ROOT / "data" / "canonical", canon_dir)
    return canon_dir, ContentReleaseManager(rel_root)


def test_m1_release_state_machine_enforces_draft_validated_approved_published(tmp_path: Path) -> None:
    """Unvalidated or unapproved snapshots MUST NOT become Active Release; release_id is immutable."""
    canon_dir, mgr = _setup_isolated_env(tmp_path)

    m = mgr.create_draft_release(
        release_id="rel_state_test",
        content_version="1.0.0",
        source_dir=canon_dir,
        source_version="test",
        change_summary="Lifecycle guard verification",
    )
    assert m.release_status == ReleaseStatus.DRAFT

    # Duplicate release_id must be rejected (immutability)
    with pytest.raises(ReleaseAlreadyExistsError):
        mgr.create_draft_release(
            release_id="rel_state_test",
            content_version="1.0.1",
            source_dir=canon_dir,
            source_version="test",
            change_summary="Duplicate attempt",
        )

    # Cannot approve or publish from DRAFT
    with pytest.raises(ReleaseStateError):
        mgr.approve_release("rel_state_test", approved_by="qa", reason="skip")
    with pytest.raises(ReleaseStateError):
        mgr.publish_release("rel_state_test")

    # Validate -> cannot publish without approval
    m, rep = mgr.validate_release("rel_state_test", strict_copy_as_blocker=True)
    assert rep.passed is True
    assert m.release_status == ReleaseStatus.VALIDATED
    with pytest.raises(ReleaseStateError):
        mgr.publish_release("rel_state_test")

    # Approve -> Publish succeeds
    m = mgr.approve_release("rel_state_test", approved_by="qa", reason="verified")
    assert m.release_status == ReleaseStatus.APPROVED
    m, ptr = mgr.publish_release("rel_state_test", actor="op", reason="go live")
    assert m.release_status == ReleaseStatus.PUBLISHED
    assert ptr.active_release_id == "rel_state_test"
    assert ptr.switch_type == "PUBLISH"

    # Published snapshot cannot be rejected or re-published
    with pytest.raises(ReleaseStateError):
        mgr.reject_release("rel_state_test", actor="op", reason="too late")


def test_m1_failed_validation_blocks_approval_and_publish(tmp_path: Path) -> None:
    """A DRAFT failing strict validation stays FAILED and cannot advance to APPROVED."""
    canon_dir, mgr = _setup_isolated_env(tmp_path)

    # Inject a copy drift into tmp_path canonical data
    cards_path = canon_dir / "card_catalog.json"
    cards = json.loads(cards_path.read_text(encoding="utf-8"))
    cards[0]["tag_zh"] = "【火行】克金 · 木生火×2"
    cards_path.write_text(json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8")

    mgr.create_draft_release(
        release_id="rel_bad_copy",
        content_version="1.0.1-bad",
        source_dir=canon_dir,
        source_version="test",
        change_summary="Intentional copy drift",
    )
    m, rep = mgr.validate_release("rel_bad_copy", strict_copy_as_blocker=True)
    assert rep.passed is False
    assert m.validation_status == "FAILED"
    assert m.release_status == ReleaseStatus.DRAFT

    with pytest.raises(ReleaseStateError):
        mgr.approve_release("rel_bad_copy", approved_by="qa", reason="should fail")


def test_m1_mid_switch_failure_preserves_previous_active_pointer_and_reverts_manifest(tmp_path: Path) -> None:
    """Simulated crash before os.replace MUST preserve prior active_release.json and restore manifest to APPROVED."""
    canon_dir, mgr = _setup_isolated_env(tmp_path)

    mgr.create_draft_release(
        release_id="rel_v1",
        content_version="1.0.0",
        source_dir=canon_dir,
        source_version="s1",
        change_summary="v1",
    )
    mgr.validate_release("rel_v1", strict_copy_as_blocker=True)
    mgr.approve_release("rel_v1", approved_by="qa", reason="ok")
    _, ptr_v1 = mgr.publish_release("rel_v1")

    mgr.create_draft_release(
        release_id="rel_v2",
        content_version="1.1.0",
        source_dir=canon_dir,
        source_version="s2",
        parent_release_id="rel_v1",
        change_summary="v2",
    )
    mgr.validate_release("rel_v2", strict_copy_as_blocker=True)
    mgr.approve_release("rel_v2", approved_by="qa", reason="ok")

    def _boom(_tmp_file: Path) -> None:
        raise OSError("Simulated disk failure right before atomic os.replace")

    with pytest.raises(OSError, match="Simulated disk failure"):
        mgr.publish_release("rel_v2", pre_replace_hook=_boom)

    # Prior active pointer is 100% intact and no orphan temp file remains
    active_after = mgr.get_active_pointer()
    assert active_after is not None
    assert active_after.active_release_id == "rel_v1"
    assert active_after.manifest_sha256 == ptr_v1.manifest_sha256
    assert list(mgr.releases_root.glob(".active_release.json.tmp.*")) == []

    # rel_v2 manifest reverted cleanly to APPROVED so safe retry works!
    assert mgr.get_manifest("rel_v2").release_status == ReleaseStatus.APPROVED
    assert CanonicalGameDataLoader(repo_root=tmp_path).resolve_source_metadata()["source_tag"] == "release:rel_v1"

    # Retry succeeds cleanly
    m_v2, ptr_v2 = mgr.publish_release("rel_v2")
    assert m_v2.release_status == ReleaseStatus.PUBLISHED
    assert ptr_v2.active_release_id == "rel_v2"
    assert ptr_v2.previous_release_id == "rel_v1"


def test_m1_concurrent_publish_lock_conflict_and_non_destructive_rollback(tmp_path: Path) -> None:
    """Lockfile rejects concurrent switch with ReleaseConflictError; rollback preserves historical snapshot SHA-256."""
    canon_dir, mgr = _setup_isolated_env(tmp_path)

    # Publish rel_v1 and rel_v2
    for rid, cver, dmg in (("rel_v1", "1.0.0", 14), ("rel_v2", "1.1.0", 18)):
        cards_path = canon_dir / "card_catalog.json"
        cards = json.loads(cards_path.read_text(encoding="utf-8"))
        cards[0]["damage"] = dmg
        cards_path.write_text(json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8")

        mgr.create_draft_release(
            release_id=rid,
            content_version=cver,
            source_dir=canon_dir,
            source_version=rid,
            change_summary=f"release {rid}",
        )
        mgr.validate_release(rid, strict_copy_as_blocker=True)
        mgr.approve_release(rid, approved_by="qa", reason="ok")
        mgr.publish_release(rid)

    v1_card_file = mgr.snapshots_dir / "rel_v1" / "card_catalog.json"
    v2_card_file = mgr.snapshots_dir / "rel_v2" / "card_catalog.json"
    v1_sha_before = hashlib.sha256(v1_card_file.read_bytes()).hexdigest()
    v2_sha_before = hashlib.sha256(v2_card_file.read_bytes()).hexdigest()

    # Simulate held lockfile -> concurrent rollback MUST fail cleanly with ReleaseConflictError
    with mgr._exclusive_switch_lock(actor="other-worker", operation="publish:other"):
        with pytest.raises(ReleaseConflictError):
            mgr.rollback_to_release("rel_v1", actor="op", reason="blocked")

    # Reject rollback to nonexistent or DRAFT release
    with pytest.raises(ReleaseNotFoundError):
        mgr.rollback_to_release("rel_does_not_exist")

    mgr.create_draft_release(
        release_id="rel_draft_only",
        content_version="1.2.0",
        source_dir=canon_dir,
        source_version="draft",
        change_summary="unvalidated",
    )
    with pytest.raises(ReleaseStateError):
        mgr.rollback_to_release("rel_draft_only")

    # Rollback to rel_v1 succeeds without mutating any historical snapshot file
    ptr_rb = mgr.rollback_to_release("rel_v1", actor="op", reason="revert damage buff")
    assert ptr_rb.active_release_id == "rel_v1"
    assert ptr_rb.previous_release_id == "rel_v2"
    assert ptr_rb.switch_type == "ROLLBACK"

    assert hashlib.sha256(v1_card_file.read_bytes()).hexdigest() == v1_sha_before
    assert hashlib.sha256(v2_card_file.read_bytes()).hexdigest() == v2_sha_before

    loader = CanonicalGameDataLoader(repo_root=tmp_path)
    assert loader.resolve_source_metadata()["source_tag"] == "release:rel_v1"
    assert loader.load_card_dicts()[0]["damage"] == 14

    # Corrupt rel_v2 on disk -> rollback to rel_v2 MUST raise CorruptedReleaseError & keep rel_v1 active
    v2_card_file.write_text("[]", encoding="utf-8")
    with pytest.raises(CorruptedReleaseError):
        mgr.rollback_to_release("rel_v2", actor="op", reason="corrupt target")
    assert mgr.get_active_pointer().active_release_id == "rel_v1"
