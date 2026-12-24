"""Phase D5 C.4 — Deterministic ComfyUI API Workflow Normalizer (Zero-Diff Git Hygiene).

Normalizes `pipelines/comfy_workflows/*.api.json`:
  - Sorts node IDs deterministically (numeric ascending first, then lexicographical)
  - Sorts all nested dictionary keys alphabetically
  - Enforces required semantic_version, fixed integer seed, and checkpoint_sha256 binding
  - Verifies byte-level idempotency (`normalize(normalize(x)) == normalize(x)`).
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_DIR = REPO_ROOT / "pipelines" / "comfy_workflows"


def _sort_recursive(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _sort_recursive(obj[k]) for k in sorted(obj.keys())}
    if isinstance(obj, list):
        return [_sort_recursive(x) for x in obj]
    return obj


def _node_sort_key(node_id: str) -> tuple[int, int | str]:
    return (0, int(node_id)) if node_id.isdigit() else (1, node_id)


def normalize_workflow_dict(data: dict[str, Any]) -> dict[str, Any]:
    meta = _sort_recursive(data.get("metadata") or {})
    raw_nodes = data.get("nodes") or {}
    sorted_nodes: dict[str, Any] = {}
    for nid in sorted(raw_nodes.keys(), key=_node_sort_key):
        sorted_nodes[str(nid)] = _sort_recursive(raw_nodes[nid])
    out: dict[str, Any] = {}
    for k in sorted(data.keys()):
        if k == "metadata":
            out["metadata"] = meta
        elif k == "nodes":
            out["nodes"] = sorted_nodes
        else:
            out[k] = _sort_recursive(data[k])
    return out


def validate_workflow_governance(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    meta = data.get("metadata") or {}
    if not str(meta.get("semantic_version", "")).strip():
        errors.append("MISSING_SEMANTIC_VERSION")
    sha = str(meta.get("checkpoint_sha256", "")).strip()
    if len(sha) != 64:
        errors.append("INVALID_CHECKPOINT_SHA256")
    nodes = data.get("nodes") or {}
    if not nodes:
        errors.append("EMPTY_NODES")
    has_fixed_seed = False
    for nd in nodes.values():
        inp = nd.get("inputs") or {}
        if "seed" in inp and isinstance(inp["seed"], int) and inp["seed"] > 0:
            has_fixed_seed = True
    if not has_fixed_seed:
        errors.append("MISSING_FIXED_SEED")
    return errors


def normalize_file(path: Path, *, write: bool = True) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    norm1 = normalize_workflow_dict(raw)
    txt1 = json.dumps(norm1, ensure_ascii=False, indent=2) + "\n"
    norm2 = normalize_workflow_dict(json.loads(txt1))
    txt2 = json.dumps(norm2, ensure_ascii=False, indent=2) + "\n"
    h1 = hashlib.sha256(txt1.encode("utf-8")).hexdigest()
    h2 = hashlib.sha256(txt2.encode("utf-8")).hexdigest()
    errors = validate_workflow_governance(norm1)
    if write and not errors:
        path.write_text(txt1, encoding="utf-8")
    return {
        "file": str(path.relative_to(REPO_ROOT)).replace("\\", "/") if path.is_relative_to(REPO_ROOT) else str(path),
        "idempotent": (h1 == h2),
        "sha256": h1,
        "node_count": len(norm1.get("nodes") or {}),
        "errors": errors,
        "ok": (h1 == h2 and not errors),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="Check only without rewriting files")
    args = ap.parse_args()
    files = sorted(WORKFLOW_DIR.glob("*.api.json"))
    results = [normalize_file(f, write=(not args.check)) for f in files]
    print(json.dumps({"count": len(results), "all_ok": all(r["ok"] for r in results), "results": results}, ensure_ascii=False, indent=2))
    if not all(r["ok"] for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
