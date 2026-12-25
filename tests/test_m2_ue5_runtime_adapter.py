"""M2 Layered Regression & Fault Tests for UE 5.9 Standalone Runtime Release Adapter.

Covers:
1. Pure-stdlib architectural isolation (zero apps.forge_backend / pydantic imports; zero hardcoded dev paths).
2. ReleaseLocator resolution priority (DI -> env -> DefaultGame.ini -> relative fallback).
3. Exact M1 Release contract verification against real `data/releases/` (`rel_m1_copy_aligned_v1`).
4. Lossless RuntimeCardEntity mapping (`CARD_EmberSlash` x1.65 copy, `self_cost_hp`, `break_power`, 17 enums, extensions).
5. All 10 fault injection scenarios + Last-Known-Good (LKG) preservation & fail-closed guarantees.
6. End-to-end gameplay rule consistency between M1 CanonicalGameDataLoader and UE5 RuntimeContentRegistry
   through shared `apps/liaozhai_combat_kernel/resolver.py`.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
UE_PROJECT_DIR = REPO_ROOT / "ue5_rift_echoes"
UE_PY_ROOT = UE_PROJECT_DIR / "Plugins" / "AegisForgeTools" / "Content" / "Python"
if str(UE_PY_ROOT) not in sys.path:
    sys.path.insert(0, str(UE_PY_ROOT))

from aegis_tools.runtime_release_adapter import (  # noqa: E402
    ReleaseErrorCode,
    ReleaseLocator,
    RuntimeContentRegistry,
    compute_canonical_bundle_sha256,
)
from apps.forge_backend.game_data.loaders.canonical_loader import CanonicalGameDataLoader  # noqa: E402
from apps.liaozhai_combat_kernel.resolver import resolve_card_on_target  # noqa: E402


def _copy_real_releases(tmp_path: Path) -> Path:
    dst = tmp_path / "releases"
    shutil.copytree(REPO_ROOT / "data" / "releases", dst)
    return dst


def _reseal_snapshot(releases_root: Path, release_id: str) -> None:
    """Helper for fault tests: reseal file/bundle/manifest hashes so entity-level validators are reached."""
    snap = releases_root / "snapshots" / release_id
    cards_path = snap / "card_catalog.json"
    bestiary_path = snap / "liaozhai_bestiary.json"
    events_path = snap / "liaozhai_events.json"
    manifest_path = snap / "manifest.json"
    ptr_path = releases_root / "active_release.json"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ptr = json.loads(ptr_path.read_text(encoding="utf-8"))

    for fname in ("card_catalog.json", "liaozhai_bestiary.json", "liaozhai_events.json"):
        manifest["file_sha256"][fname] = hashlib.sha256((snap / fname).read_bytes()).hexdigest()

    bundle_sha = compute_canonical_bundle_sha256(
        cards=json.loads(cards_path.read_text(encoding="utf-8")),
        bestiary=json.loads(bestiary_path.read_text(encoding="utf-8")),
        events=json.loads(events_path.read_text(encoding="utf-8")),
        schema_version=manifest["schema_version"],
    )
    manifest["bundle_sha256"] = bundle_sha
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)

    ptr["bundle_sha256"] = bundle_sha
    ptr["manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
    ptr["schema_version"] = manifest["schema_version"]
    ptr_path.write_text(json.dumps(ptr, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_m2_adapter_has_zero_backend_dependencies_and_zero_hardcoded_dev_paths() -> None:
    """UE5 Runtime Adapter MUST stay pure Python stdlib and never hardcode developer machine paths."""
    adapter_path = UE_PY_ROOT / "aegis_tools" / "runtime_release_adapter.py"
    game_path = UE_PY_ROOT / "aegis_tools" / "rift_table_game.py"
    adapter_src = adapter_path.read_text(encoding="utf-8")
    game_src = game_path.read_text(encoding="utf-8")

    assert "D:\\Workspace" not in adapter_src
    assert "D:/Workspace" not in adapter_src
    assert "D:\\Workspace" not in game_src
    assert "D:/Workspace" not in game_src

    tree = ast.parse(adapter_src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])

    forbidden_deps = {"apps", "pydantic", "fastapi", "sqlalchemy", "langgraph", "unreal"}
    assert imported.isdisjoint(forbidden_deps), f"Adapter imported forbidden deps: {imported & forbidden_deps}"


def test_m2_release_locator_priority_di_env_ini_and_relative(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify ReleaseLocator obeys strict priority: DI -> env -> DefaultGame.ini -> relative fallback."""
    monkeypatch.delenv("AEGISFORGE_RELEASES_ROOT", raising=False)

    # 1. DefaultGame.ini resolves ../data/releases cleanly
    loc_ini = ReleaseLocator(project_dir=UE_PROJECT_DIR).locate()
    assert loc_ini.source_kind == "ue_ini:DefaultGame.ini"
    assert loc_ini.releases_root == (REPO_ROOT / "data" / "releases").resolve()
    assert loc_ini.vertical_slice_card_id == "CARD_EmberSlash"

    # 2. Environment variable overrides DefaultGame.ini
    env_dir = tmp_path / "env_releases"
    monkeypatch.setenv("AEGISFORGE_RELEASES_ROOT", str(env_dir))
    loc_env = ReleaseLocator(project_dir=UE_PROJECT_DIR).locate()
    assert loc_env.source_kind == "env:AEGISFORGE_RELEASES_ROOT"
    assert loc_env.releases_root == env_dir.resolve()

    # 3. Explicit DI argument overrides environment variable
    di_dir = tmp_path / "di_releases"
    loc_di = ReleaseLocator(project_dir=UE_PROJECT_DIR).locate(releases_root=di_dir)
    assert loc_di.source_kind == "explicit_arg"
    assert loc_di.releases_root == di_dir.resolve()


def test_m2_real_active_release_loads_losslessly_and_maps_vertical_slice_card() -> None:
    """Load real M1 rel_m1_copy_aligned_v1 via UE5 Adapter and verify exact parity with backend M1 loader."""
    registry = RuntimeContentRegistry(project_dir=UE_PROJECT_DIR)
    res = registry.load_active_release()

    assert res.ok is True, res.to_log_dict()
    assert res.error_code == ReleaseErrorCode.OK
    assert res.active_release_id == "rel_m1_copy_aligned_v1"
    assert res.card_count == 24
    assert res.wave_count == 5
    assert res.event_count == 4
    assert res.used_last_known_good is False
    assert res.timing.total_ms >= 0.0

    ember = registry.get_vertical_slice_card()
    assert ember is not None
    assert ember.card_id == "CARD_EmberSlash"
    assert ember.name_zh == "离火焚天斩"
    assert ember.cost == 1
    assert ember.damage == 14
    assert ember.element == "FIRE"
    assert ember.apply_status == "MARK_FIRE"
    assert "×1.65" in ember.tag_zh
    assert "×1.65" in ember.desc_zh
    assert "×2" not in ember.desc_zh
    assert ember.release_id == "rel_m1_copy_aligned_v1"
    assert ember.manifest_sha256 == res.manifest_sha256

    # Real field preservation across full catalog
    earthquake = registry.get_card("CARD_EarthQuake")
    blood = registry.get_card("CARD_BloodPactSlash")
    mirror = registry.get_card("CARD_BaguaMirror")
    assert earthquake is not None and earthquake.break_power == 2 and earthquake.retain is True
    assert blood is not None and blood.self_cost_hp == 6
    assert mirror is not None and mirror.apply_status == "THORNS_12"

    # Exact parity with backend M1 CanonicalGameDataLoader
    backend_cards = {c["card_id"]: c for c in CanonicalGameDataLoader(repo_root=REPO_ROOT).load_card_dicts()}
    ue_cards = registry.export_runtime_catalog_dicts()
    assert ue_cards == backend_cards


def test_m2_fault_1_to_6_pointer_manifest_file_hash_missing_and_schema(tmp_path: Path) -> None:
    """Fault scenarios 1..6: missing pointer, tampered manifest, tampered card JSON, missing file/dir, bad schema."""
    # Fault 1: Missing active_release.json
    empty_root = tmp_path / "empty_releases"
    empty_root.mkdir()
    reg = RuntimeContentRegistry(project_dir=UE_PROJECT_DIR)
    r1 = reg.load_active_release(releases_root=empty_root)
    assert r1.ok is False and r1.error_code == ReleaseErrorCode.RELEASE_NOT_FOUND
    assert reg.active_snapshot is None

    # Fault 2: Tampered manifest.json -> MANIFEST_HASH_MISMATCH
    rel2 = _copy_real_releases(tmp_path / "f2")
    mpath = rel2 / "snapshots" / "rel_m1_copy_aligned_v1" / "manifest.json"
    mpath.write_text(mpath.read_text(encoding="utf-8") + " ", encoding="utf-8")
    r2 = reg.load_active_release(releases_root=rel2)
    assert r2.ok is False and r2.error_code == ReleaseErrorCode.MANIFEST_HASH_MISMATCH
    assert r2.failed_file == "manifest.json"

    # Fault 3: Tampered card_catalog.json -> FILE_HASH_MISMATCH
    rel3 = _copy_real_releases(tmp_path / "f3")
    cpath = rel3 / "snapshots" / "rel_m1_copy_aligned_v1" / "card_catalog.json"
    cards = json.loads(cpath.read_text(encoding="utf-8"))
    cards[0]["damage"] = 99
    cpath.write_text(json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8")
    r3 = reg.load_active_release(releases_root=rel3)
    assert r3.ok is False and r3.error_code == ReleaseErrorCode.FILE_HASH_MISMATCH
    assert r3.failed_file == "card_catalog.json"

    # Fault 4: Missing entity file -> RELEASE_NOT_FOUND
    rel4 = _copy_real_releases(tmp_path / "f4")
    (rel4 / "snapshots" / "rel_m1_copy_aligned_v1" / "liaozhai_events.json").unlink()
    r4 = reg.load_active_release(releases_root=rel4)
    assert r4.ok is False and r4.error_code == ReleaseErrorCode.RELEASE_NOT_FOUND
    assert r4.failed_file == "liaozhai_events.json"

    # Fault 5: Missing release directory -> RELEASE_NOT_FOUND
    rel5 = _copy_real_releases(tmp_path / "f5")
    shutil.rmtree(rel5 / "snapshots" / "rel_m1_copy_aligned_v1")
    r5 = reg.load_active_release(releases_root=rel5)
    assert r5.ok is False and r5.error_code == ReleaseErrorCode.RELEASE_NOT_FOUND

    # Fault 6: Unsupported schema version -> UNSUPPORTED_SCHEMA_VERSION
    rel6 = _copy_real_releases(tmp_path / "f6")
    mp6 = rel6 / "snapshots" / "rel_m1_copy_aligned_v1" / "manifest.json"
    m6 = json.loads(mp6.read_text(encoding="utf-8"))
    m6["schema_version"] = "liaozhai-game-data-v999"
    mp6.write_text(json.dumps(m6, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _reseal_snapshot(rel6, "rel_m1_copy_aligned_v1")
    r6 = reg.load_active_release(releases_root=rel6)
    assert r6.ok is False and r6.error_code == ReleaseErrorCode.UNSUPPORTED_SCHEMA_VERSION


def test_m2_fault_7_to_10_duplicate_unknown_effect_corrupt_json_and_lkg_preservation(tmp_path: Path) -> None:
    """Fault scenarios 7..10: duplicate card_id, unknown effect/hp_cost, corrupt JSON, and LKG preservation."""
    reg = RuntimeContentRegistry(project_dir=UE_PROJECT_DIR)

    # First load valid release so Last-Known-Good is established!
    valid_root = _copy_real_releases(tmp_path / "good")
    ok_res = reg.load_active_release(releases_root=valid_root)
    assert ok_res.ok is True
    lkg_id = ok_res.active_release_id
    lkg_manifest = ok_res.manifest_sha256
    lkg_ember_before = reg.get_vertical_slice_card()
    assert lkg_ember_before is not None

    # Fault 7: Duplicate card_id -> DUPLICATE_ENTITY_ID & LKG intact!
    rel7 = _copy_real_releases(tmp_path / "f7")
    cp7 = rel7 / "snapshots" / "rel_m1_copy_aligned_v1" / "card_catalog.json"
    cards7 = json.loads(cp7.read_text(encoding="utf-8"))
    cards7.append(copy.deepcopy(cards7[0]))
    cp7.write_text(json.dumps(cards7, ensure_ascii=False, indent=2), encoding="utf-8")
    _reseal_snapshot(rel7, "rel_m1_copy_aligned_v1")
    r7 = reg.load_active_release(releases_root=rel7)
    assert r7.ok is False and r7.error_code == ReleaseErrorCode.DUPLICATE_ENTITY_ID
    assert r7.failed_entity_id == "CARD_EmberSlash"
    assert r7.used_last_known_good is True
    assert r7.active_release_id == lkg_id

    # Fault 8a: Unknown gameplay effect enum -> INVALID_ENTITY_DATA (never silently ignored!)
    rel8 = _copy_real_releases(tmp_path / "f8")
    cp8 = rel8 / "snapshots" / "rel_m1_copy_aligned_v1" / "card_catalog.json"
    cards8 = json.loads(cp8.read_text(encoding="utf-8"))
    cards8[0]["apply_status"] = "THORNS_6"
    cp8.write_text(json.dumps(cards8, ensure_ascii=False, indent=2), encoding="utf-8")
    _reseal_snapshot(rel8, "rel_m1_copy_aligned_v1")
    r8 = reg.load_active_release(releases_root=rel8)
    assert r8.ok is False and r8.error_code == ReleaseErrorCode.INVALID_ENTITY_DATA
    assert r8.failed_entity_id == "CARD_EmberSlash"

    # Fault 8b: Mistaken hp_cost field instead of self_cost_hp -> INVALID_ENTITY_DATA
    rel8b = _copy_real_releases(tmp_path / "f8b")
    cp8b = rel8b / "snapshots" / "rel_m1_copy_aligned_v1" / "card_catalog.json"
    cards8b = json.loads(cp8b.read_text(encoding="utf-8"))
    cards8b[0]["hp_cost"] = 3
    cp8b.write_text(json.dumps(cards8b, ensure_ascii=False, indent=2), encoding="utf-8")
    _reseal_snapshot(rel8b, "rel_m1_copy_aligned_v1")
    r8b = reg.load_active_release(releases_root=rel8b)
    assert r8b.ok is False and r8b.error_code == ReleaseErrorCode.INVALID_ENTITY_DATA

    # Fault 9: Corrupted/truncated active_release.json -> INVALID_POINTER
    rel9 = _copy_real_releases(tmp_path / "f9")
    (rel9 / "active_release.json").write_text("{truncated json", encoding="utf-8")
    r9 = reg.load_active_release(releases_root=rel9)
    assert r9.ok is False and r9.error_code == ReleaseErrorCode.INVALID_POINTER

    # Fault 10: Empty card list -> EMPTY_RELEASE
    rel10 = _copy_real_releases(tmp_path / "f10")
    cp10 = rel10 / "snapshots" / "rel_m1_copy_aligned_v1" / "card_catalog.json"
    cp10.write_text("[]", encoding="utf-8")
    _reseal_snapshot(rel10, "rel_m1_copy_aligned_v1")
    r10 = reg.load_active_release(releases_root=rel10)
    assert r10.ok is False and r10.error_code == ReleaseErrorCode.EMPTY_RELEASE

    # Verify Last-Known-Good runtime snapshot is 100% preserved across ALL failures!
    assert reg.active_snapshot is not None
    assert reg.active_snapshot.release_id == lkg_id
    assert reg.active_snapshot.manifest_sha256 == lkg_manifest
    assert len(reg.active_snapshot.cards) == 24
    assert reg.get_vertical_slice_card() == lkg_ember_before


def test_m2_vertical_slice_card_gameplay_execution_matches_backend_kernel_100_percent() -> None:
    """Execute CARD_EmberSlash loaded via UE5 Adapter through shared combat kernel and verify exact parity."""
    ue_reg = RuntimeContentRegistry(project_dir=UE_PROJECT_DIR)
    res = ue_reg.load_active_release()
    assert res.ok is True

    ue_card = ue_reg.get_vertical_slice_card()
    assert ue_card is not None
    ue_card_dict = ue_card.to_runtime_dict()
    ue_waves = ue_reg.export_runtime_waves()

    backend_loader = CanonicalGameDataLoader(repo_root=REPO_ROOT)
    be_card_dict = next(c for c in backend_loader.load_card_dicts() if c["card_id"] == "CARD_EmberSlash")
    be_waves = backend_loader.load_bestiary_waves()

    # Target 1: Wave 1 Slot 1 阴司纸人卒 (METAL, weakness=FIRE, hp=36, shield=6, stagger=2)
    enm_ue = dict(ue_waves[0]["enemies"][1])
    enm_ue.update({"max_hp": enm_ue["hp"], "max_stagger": enm_ue["stagger"], "broken": False, "statuses": list(enm_ue.get("initial_statuses", [])), "burn_stacks": 0})
    enm_be = dict(be_waves[0]["enemies"][1])
    enm_be.update({"max_hp": enm_be["hp"], "max_stagger": enm_be["stagger"], "broken": False, "statuses": list(enm_be.get("initial_statuses", [])), "burn_stacks": 0})

    kres_ue = resolve_card_on_target(
        ue_card_dict,
        enm_ue,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=ue_card_dict["damage"],
        weapon_level=0,
        is_first_strike=False,
        shift_weak_next=False,
    )
    kres_be = resolve_card_on_target(
        be_card_dict,
        enm_be,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=be_card_dict["damage"],
        weapon_level=0,
        is_first_strike=False,
        shift_weak_next=False,
    )

    assert kres_ue == kres_be
    assert enm_ue["hp"] == enm_be["hp"] < 36  # Weakness x1.25 -> 18 dmg -> 6 shield absorbed, 12 HP dmg -> 24 HP!
    assert enm_ue["shield"] == 0
    assert "FIRE" in enm_ue["statuses"]

    # Target 2: Enemy with WOOD mark & stagger=5 (no break) -> pure Wu Xing Sheng x1.65 + 5 burn!
    enm_wood_ue = {"hp": 60, "max_hp": 60, "shield": 0, "atk": 10, "weakness": "METAL", "stagger": 5, "max_stagger": 5, "broken": False, "statuses": ["WOOD"], "burn_stacks": 0}
    enm_wood_be = copy.deepcopy(enm_wood_ue)
    kres_sheng_ue = resolve_card_on_target(
        ue_card_dict,
        enm_wood_ue,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=ue_card_dict["damage"],
        weapon_level=0,
        is_first_strike=False,
        shift_weak_next=False,
    )
    kres_sheng_be = resolve_card_on_target(
        be_card_dict,
        enm_wood_be,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=be_card_dict["damage"],
        weapon_level=0,
        is_first_strike=False,
        shift_weak_next=False,
    )
    assert kres_sheng_ue == kres_sheng_be
    assert kres_sheng_ue["reaction_kind"] == "SHENG"
    assert enm_wood_ue["burn_stacks"] == enm_wood_be["burn_stacks"] == 5
    assert enm_wood_ue["hp"] == enm_wood_be["hp"] == 60 - int(round(14 * 1.65))  # 14 * 1.65 = 23 -> 37 HP!
