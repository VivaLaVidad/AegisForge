"""Single source of truth for deterministic payload canonicalization and SHA-256 hashing.

Shared across CopilotApprovalService, CopilotToolRegistry, and CopilotOrchestrator so that
approval creation, approval verification, tool idempotency, and task idempotency never diverge.
"""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from apps.forge_backend.copilot.state_machine import as_utc


def canonicalize_value(value: Any) -> Any:
    """Recursively normalize Python/JSON values into a stable canonical structure."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValueError("Non-finite float (NaN/Infinity) is forbidden in canonical payloads.")
        if value == 0.0:
            return 0
        if value.is_integer():
            return int(value)
        return value
    if isinstance(value, Decimal):
        if value.is_nan() or value.is_infinite():
            raise ValueError("Non-finite Decimal (NaN/Infinity) is forbidden in canonical payloads.")
        if value == 0:
            return 0
        norm = value.normalize()
        if norm == norm.to_integral_value():
            return int(norm)
        return format(norm, "f")
    if isinstance(value, datetime):
        utc_dt = as_utc(value)
        assert utc_dt is not None
        return utc_dt.isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, dict):
        items = sorted(
            ((unicodedata.normalize("NFC", str(k)), canonicalize_value(v)) for k, v in value.items()),
            key=lambda kv: kv[0],
        )
        return {k: v for k, v in items}
    if isinstance(value, (list, tuple)):
        return [canonicalize_value(item) for item in value]
    raise TypeError(f"Unsupported type '{type(value).__name__}' in canonical payload.")


def canonical_json(obj: Any) -> str:
    """Serialize any supported object into compact, sorted, NFC-normalized canonical JSON."""
    normalized = canonicalize_value(obj)
    return json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def canonical_payload_hash(payload: dict[str, Any]) -> str:
    """Compute SHA-256 hex digest over canonical JSON representation of a dict payload."""
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def compute_canonical_hash(
    *,
    scope: str,
    name: str,
    payload: dict[str, Any],
    schema_version: str = "v1",
) -> str:
    """Compute domain-separated SHA-256 over (scope, name, schema_version, canonical_payload)."""
    envelope = {
        "schema_version": schema_version,
        "scope": scope,
        "name": name,
        "payload": payload,
    }
    return hashlib.sha256(canonical_json(envelope).encode("utf-8")).hexdigest()
