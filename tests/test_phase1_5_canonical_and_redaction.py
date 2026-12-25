"""Phase 1.5 Unit Regression Suite:
- P1-2: Unified Payload Canonicalization (fixed SHA-256 vectors, Unicode NFC, Decimal, datetime, NaN/Inf)
- P1-3: X-Request-ID validation & sanitization (ADV-11)
- P1-4 (Audit P1-5): Recursive secret redaction without false positives (ADV-11)
- P2-3: Windows backslash / UNC / null-byte path traversal guard
"""

from __future__ import annotations

import asyncio
import unicodedata
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from apps.forge_backend.copilot.approvals import CopilotApprovalService
from apps.forge_backend.copilot.canonical import (
    canonical_json,
    canonical_payload_hash,
    compute_canonical_hash,
)
from apps.forge_backend.copilot.policy import PolicyEngine
from apps.forge_backend.copilot.tools import CopilotToolRegistry
from apps.forge_backend.copilot.trace import (
    is_sensitive_key,
    redact_sensitive,
    redact_string,
    validate_or_generate_request_id,
)
from apps.forge_backend.core.database import DatabaseManager
from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.models.entities import CopilotTaskRun


def test_p1_2_canonical_hash_fixed_vectors_and_semantic_invariants() -> None:
    # 1. Fixed golden vector: key ordering must not change JSON or SHA-256
    p_a = {"b": 2, "a": 1, "nested": {"z": True, "y": "hello"}}
    p_b = {"nested": {"y": "hello", "z": True}, "a": 1, "b": 2}
    assert canonical_json(p_a) == '{"a":1,"b":2,"nested":{"y":"hello","z":true}}'
    assert canonical_payload_hash(p_a) == canonical_payload_hash(p_b)
    h1 = compute_canonical_hash(scope="tool", name="mock.apply_governed_change", payload=p_a, schema_version="v1")
    h2 = compute_canonical_hash(scope="tool", name="mock.apply_governed_change", payload=p_b, schema_version="v1")
    assert h1 == h2 and len(h1) == 64

    # 2. Domain separation: tool name & schema_version alter digest
    h_other_tool = compute_canonical_hash(scope="tool", name="other.tool", payload=p_a, schema_version="v1")
    h_other_ver = compute_canonical_hash(scope="tool", name="mock.apply_governed_change", payload=p_a, schema_version="v2")
    assert h1 != h_other_tool
    assert h1 != h_other_ver

    # 3. Unicode NFC vs NFD equivalence
    nfd = unicodedata.normalize("NFD", "café")
    nfc = unicodedata.normalize("NFC", "café")
    assert nfd != nfc
    assert canonical_payload_hash({"name": nfd}) == canonical_payload_hash({"name": nfc})

    # 4. Decimal, integral float, negative zero, and cross-timezone datetime equivalence
    utc_dt = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
    cst_dt = utc_dt.astimezone(timezone(timedelta(hours=8)))
    assert canonical_payload_hash(
        {"amount": Decimal("1.50"), "count": Decimal("2.00"), "zero": -0.0, "at": utc_dt}
    ) == canonical_payload_hash(
        {"amount": Decimal("1.5"), "count": 2.0, "zero": 0, "at": cst_dt}
    )

    # 5. List order sensitivity & NaN/Infinity rejection
    assert canonical_payload_hash({"items": [1, 2]}) != canonical_payload_hash({"items": [2, 1]})
    with pytest.raises(ValueError, match="Non-finite"):
        canonical_payload_hash({"bad": float("nan")})
    with pytest.raises(ValueError, match="Non-finite"):
        canonical_payload_hash({"bad": float("inf")})
    with pytest.raises(ValueError, match="Non-finite"):
        canonical_payload_hash({"bad": Decimal("NaN")})


def test_p1_2_tool_argument_normalization_matches_approval_hash(tmp_path: Path) -> None:
    db = DatabaseManager(f"sqlite+aiosqlite:///{(tmp_path / 'norm.db').as_posix()}")
    approvals = CopilotApprovalService(db.session_factory)
    policy = PolicyEngine(approval_service=approvals, repo_root=tmp_path)
    tools = CopilotToolRegistry(session_factory=db.session_factory, policy_engine=policy, repo_root=tmp_path)

    # Omitted default dry_run_only=True vs explicit dry_run_only=True must hash identically
    clean_omitted, ver1 = tools.normalize_arguments(
        "mock.apply_governed_change",
        {"target_card_id": "CARD_EmberSlash", "change_summary": "adjust damage"},
    )
    clean_explicit, ver2 = tools.normalize_arguments(
        "mock.apply_governed_change",
        {"target_card_id": "CARD_EmberSlash", "change_summary": "adjust damage", "dry_run_only": True},
    )
    assert ver1 == ver2 == "v1"
    assert compute_canonical_hash(scope="tool", name="mock.apply_governed_change", payload=clean_omitted, schema_version=ver1) == (
        compute_canonical_hash(scope="tool", name="mock.apply_governed_change", payload=clean_explicit, schema_version=ver2)
    )


def test_p1_3_request_id_validation_adv11() -> None:
    # Valid 1..64 safe ASCII IDs are preserved verbatim
    assert validate_or_generate_request_id("req-phase1.5_OK-001") == "req-phase1.5_OK-001"
    assert validate_or_generate_request_id("a" * 64) == "a" * 64

    # ADV-11: overlong (65 / 161 chars), CR/LF injection, spaces, unicode, empty -> safe server ID
    for bad in ("", None, "a" * 65, "x" * 161, "req-1\r\nX-Injected: evil", "req with space", "中文id"):
        safe = validate_or_generate_request_id(bad)
        assert safe.startswith("req_") and len(safe) == 20
        assert "\r" not in safe and "\n" not in safe


def test_p1_4_hardened_recursive_redaction_adv11_and_no_false_positives() -> None:
    payload = {
        "headers": {
            "X-API-KEY": "secret-hyphen-val",
            "JWT": "raw-jwt-alias-val",
            "auth": "raw-auth-alias-val",
            "pwd": "raw-pwd-alias-val",
            "Cookie": "sid=topsecretcookie",
            "Set-Cookie": "sid=anothersecret",
            "session_id": "sess_99999",
            "clientSecret": "camel-case-secret",
        },
        "nested_list": [
            {
                "note": "Authorization Bearer tok_secret_123 and Basic dXNlcjpwYXNz",
                "db_url": "postgresql://admin:Sup3rPass@db.internal:5432/aegis",
                "webhook": "https://example.com/hook?api_key=leak_me_1&token=leak_me_2&keep=ok",
                "pem": "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA\n-----END RSA PRIVATE KEY-----",
            }
        ],
        # Ordinary business fields that MUST NOT be falsely redacted
        "author": "pu_songling",
        "authority_level": "designer",
        "card_name": "太白破军剑",
        "proposed_note": "adjust fire combo multiplier",
        "token_usage": {"prompt_tokens": 100, "completion_tokens": 50},
    }
    cleaned = redact_sensitive(payload)

    for k in ("X-API-KEY", "JWT", "auth", "pwd", "Cookie", "Set-Cookie", "session_id", "clientSecret"):
        assert cleaned["headers"][k] == "[REDACTED]", f"Key {k} leaked!"

    entry = cleaned["nested_list"][0]
    for leaked in (
        "secret-hyphen-val",
        "raw-jwt-alias-val",
        "raw-auth-alias-val",
        "raw-pwd-alias-val",
        "topsecretcookie",
        "sess_99999",
        "camel-case-secret",
        "tok_secret_123",
        "dXNlcjpwYXNz",
        "Sup3rPass",
        "leak_me_1",
        "leak_me_2",
        "MIIEowIBAAKCAQEA",
    ):
        assert leaked not in str(cleaned), f"Sensitive value leaked: {leaked}"

    assert "keep=ok" in entry["webhook"]
    assert cleaned["author"] == "pu_songling"
    assert cleaned["authority_level"] == "designer"
    assert cleaned["card_name"] == "太白破军剑"
    assert cleaned["proposed_note"] == "adjust fire combo multiplier"
    assert cleaned["token_usage"] == {"prompt_tokens": 100, "completion_tokens": 50}
    assert not is_sensitive_key("author")
    assert not is_sensitive_key("token_usage")
    assert "[REDACTED_SECRET]" in redact_string("Error calling https://api.test/?pwd=secret123")


def test_p2_3_windows_backslash_and_unc_path_traversal_rejected(tmp_path: Path) -> None:
    db = DatabaseManager(f"sqlite+aiosqlite:///{(tmp_path / 'path.db').as_posix()}")

    async def _run() -> None:
        await db.init_schema()
        approvals = CopilotApprovalService(db.session_factory)
        policy = PolicyEngine(
            approval_service=approvals,
            repo_root=tmp_path,
            git_branch_provider=lambda _p: "feat/phase1.5-hardening",
        )
        tools = CopilotToolRegistry(session_factory=db.session_factory, policy_engine=policy, repo_root=tmp_path)

        async with db.session_factory() as session:
            session.add(
                CopilotTaskRun(
                    id="tsk_path_1",
                    tenant_id="t_path",
                    task_type="l3_isolated_patch_demo",
                    execution_mode="mock",
                    status="RUNNING",
                    idempotency_key="idem_path",
                    request_id="req_path",
                    created_by="designer_demo",
                    input_summary_json={},
                    status_history_json=[],
                    checkpoint_reference="copilot-tsk_path_1",
                )
            )
            await session.commit()

        designer = AuthenticatedUser(
            user_id="u_d", tenant_id="t_path", username="designer_demo", role=Role.LEAD_DESIGNER
        )
        for idx, bad_target in enumerate(
            (
                r"..\outside.txt",
                r"docs\subdir\file.md",
                r"\\server\share\evil.txt",
                "C:\\Windows\\win.ini",
                "/etc/passwd",
                "docs/../secret.env",
                "docs/bad\x00name.md",
            )
        ):
            with pytest.raises(ValueError, match="Path traversal|sandbox"):
                await tools.invoke(
                    user=designer,
                    task_id="tsk_path_1",
                    step_id=None,
                    tool_name="git.apply_isolated_mock_patch",
                    arguments={"target_file": bad_target, "patch_note": "valid-note"},
                    idempotency_key=f"bad-path-{idx}",
                )

        ok = await tools.invoke(
            user=designer,
            task_id="tsk_path_1",
            step_id=None,
            tool_name="git.apply_isolated_mock_patch",
            arguments={"target_file": "docs/safe_note.md", "patch_note": "valid-note"},
            idempotency_key="good-path",
        )
        assert ok["result"]["sandbox_only"] is True
        await db.dispose()

    asyncio.run(_run())
