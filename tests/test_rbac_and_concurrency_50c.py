"""Tests for 4-role JWT RBAC, 50-concurrency CAS approval, and 50-concurrency economy cage."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from apps.forge_backend.core.config import Settings
from apps.forge_backend.core.database import DatabaseManager
from apps.forge_backend.core.security import (
    Role,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from apps.forge_backend.main import create_app
from apps.forge_backend.models.entities import (
    DataTableSnapshot,
    MerchantPurchaseLedger,
    PlayerWallet,
    Tenant,
)
from apps.forge_backend.schemas.datatables import DataTableBundle
from apps.forge_backend.services.governance import (
    GovernanceTransactionService,
    MerchantBargainProposal,
)

SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "seed_datatables" / "default_bundle.json"


def test_password_hashing_and_jwt_roundtrip() -> None:
    hashed = hash_password("ClockworkSecret#2026")
    assert verify_password("ClockworkSecret#2026", hashed) is True
    assert verify_password("wrong-pass", hashed) is False

    token = create_access_token(
        user_id="u-1",
        tenant_id="t-1",
        username="designer",
        role=Role.LEAD_DESIGNER,
    )
    decoded = decode_access_token(token)
    assert decoded.user_id == "u-1"
    assert decoded.tenant_id == "t-1"
    assert decoded.role == Role.LEAD_DESIGNER


@pytest.mark.asyncio
async def test_50_concurrent_cas_approvals_produce_exactly_one_snapshot(tmp_path: Path) -> None:
    db_file = tmp_path / "cas50.db"
    db = DatabaseManager(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    await db.init_schema()
    svc = GovernanceTransactionService(db.session_factory)

    async with db.session_factory() as session:
        tenant = Tenant(slug="studio_cas", name="Studio CAS")
        session.add(tenant)
        await session.commit()
        tid = tenant.id

    req = await svc.create_approval_request(
        tenant_id=tid,
        langgraph_thread_id="thread-hitl-50c",
        table_name="DT_RelicsAndSynergies",
        diff_patch_json={"row_name": "RLC_HydroCrossbow_T1", "magnitude": 20.0},
        idempotency_key="approval-idem-001",
    )

    results = await asyncio.gather(
        *[
            svc.approve_with_cas(
                tenant_id=tid,
                approval_id=req.id,
                reviewer_id=f"designer-{idx}",
            )
            for idx in range(50)
        ]
    )

    winners = [r for r in results if r.won_cas]
    assert len(winners) == 1, f"Expected exactly 1 CAS winner, got {len(winners)}"
    assert winners[0].version_seq == 1
    assert all(r.status in {"APPROVED", "CONFLICT"} for r in results)

    async with db.session_factory() as session:
        snap_count = await session.scalar(
            select(func.count(DataTableSnapshot.id)).where(DataTableSnapshot.tenant_id == tid)
        )
        assert snap_count == 1
    await db.dispose()


@pytest.mark.asyncio
async def test_50_concurrent_purchases_never_overdraft_or_duplicate_item(tmp_path: Path) -> None:
    db_file = tmp_path / "shop50.db"
    db = DatabaseManager(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    await db.init_schema()
    svc = GovernanceTransactionService(db.session_factory)
    bundle = DataTableBundle.load_from_file(SEED_PATH)

    async with db.session_factory() as session:
        tenant = Tenant(slug="studio_shop", name="Studio Shop")
        session.add(tenant)
        await session.flush()
        # Relic RLC_HydroCrossbow_T1 costs 80 gold; give player exactly 90 gold (enough for 1 only)
        wallet = PlayerWallet(
            tenant_id=tenant.id,
            session_id="run-session-50c",
            gold_balance=90,
            reputation_score=10,  # Below tier_5pct threshold (20) -> forced 0% discount!
            owned_relics_json=[],
        )
        session.add(wallet)
        await session.commit()
        tid = tenant.id

    # Simulate LLM jailbreak attempt trying to claim TIER_15PCT despite low reputation=10
    jailbreak_proposal = MerchantBargainProposal(
        dialogue_reply="给你打85折！",
        action_intent="PROPOSE_PURCHASE",
        relic_row_name="RLC_HydroCrossbow_T1",
        proposed_discount_tier="TIER_15PCT",
    )

    results = await asyncio.gather(
        *[
            svc.execute_deterministic_purchase(
                tenant_id=tid,
                session_id="run-session-50c",
                idempotency_key=f"buy-req-{idx}",
                proposal=jailbreak_proposal,
                bundle=bundle,
            )
            for idx in range(50)
        ]
    )

    successes = [r for r in results if r.succeeded]
    assert len(successes) == 1, f"Expected exactly 1 successful purchase, got {len(successes)}"
    # Reputation=10 < 20 -> deterministic cage clamped discount back to 0.0 and charged full 80 gold!
    assert successes[0].verified_discount_pct == 0.0
    assert successes[0].final_price_gold == 80
    assert successes[0].remaining_gold == 10

    async with db.session_factory() as session:
        w = await session.scalar(
            select(PlayerWallet).where(PlayerWallet.session_id == "run-session-50c")
        )
        ledger_cnt = await session.scalar(
            select(func.count(MerchantPurchaseLedger.id)).where(
                MerchantPurchaseLedger.session_id == "run-session-50c"
            )
        )
        assert w is not None and w.gold_balance == 10
        assert len(w.owned_relics_json) == 1
        assert ledger_cnt == 1
    await db.dispose()


@pytest.mark.asyncio
async def test_purchase_idempotent_replay_returns_same_receipt_without_double_charge(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "shop_idem.db"
    db = DatabaseManager(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    await db.init_schema()
    svc = GovernanceTransactionService(db.session_factory)
    bundle = DataTableBundle.load_from_file(SEED_PATH)

    async with db.session_factory() as session:
        tenant = Tenant(slug="studio_idem", name="Studio Idem")
        session.add(tenant)
        await session.flush()
        session.add(
            PlayerWallet(
                tenant_id=tenant.id,
                session_id="run-idem",
                gold_balance=300,
                reputation_score=75,  # Eligible for 15% discount
                owned_relics_json=[],
            )
        )
        await session.commit()
        tid = tenant.id

    proposal = MerchantBargainProposal(
        dialogue_reply="老朋友，给你85折！",
        action_intent="PROPOSE_PURCHASE",
        relic_row_name="RLC_HydroCrossbow_T1",
        proposed_discount_tier="TIER_15PCT",
    )
    r1 = await svc.execute_deterministic_purchase(
        tenant_id=tid,
        session_id="run-idem",
        idempotency_key="same-click-key",
        proposal=proposal,
        bundle=bundle,
    )
    r2 = await svc.execute_deterministic_purchase(
        tenant_id=tid,
        session_id="run-idem",
        idempotency_key="same-click-key",
        proposal=proposal,
        bundle=bundle,
    )
    assert r1.succeeded is True and r1.idempotent_replay is False
    assert r1.verified_discount_pct == 0.15
    assert r1.final_price_gold == 68  # ceil(80 * 0.85)
    assert r2.succeeded is True and r2.idempotent_replay is True
    assert r2.remaining_gold == r1.remaining_gold == 232
    await db.dispose()


@pytest.mark.asyncio
async def test_fastapi_4_role_rbac_enforcement(tmp_path: Path) -> None:
    db_file = tmp_path / "api_rbac.db"
    settings = Settings(database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}")
    app = create_app(settings=settings)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            health = await client.get("/health")
            assert health.status_code == 200
            assert health.json()["art_style_preset"] == "handcrafted_clockwork_diorama"

            # Unauthenticated -> 401
            unauth = await client.post("/api/v1/sim/run", json={"runs": 40, "seed": 1})
            assert unauth.status_code == 401

            # Issue tokens for all 4 roles
            tokens: dict[str, str] = {}
            for uname, pw in [
                ("viewer_demo", "viewer123"),
                ("qa_demo", "qa123"),
                ("designer_demo", "design123"),
                ("admin_demo", "admin123"),
            ]:
                resp = await client.post(
                    "/api/v1/auth/token",
                    json={"tenant_slug": "copper_studio", "username": uname, "password": pw},
                )
                assert resp.status_code == 200
                tokens[uname] = resp.json()["access_token"]

            # VIEWER cannot run sim or create approvals -> 403
            r_viewer_sim = await client.post(
                "/api/v1/sim/run",
                json={"runs": 40, "seed": 1},
                headers={"Authorization": f"Bearer {tokens['viewer_demo']}"},
            )
            assert r_viewer_sim.status_code == 403

            # QA_ENGINEER can run sim & create approval, but CANNOT approve L2 -> 403
            r_qa_sim = await client.post(
                "/api/v1/sim/run",
                json={"runs": 40, "seed": 1},
                headers={"Authorization": f"Bearer {tokens['qa_demo']}"},
            )
            assert r_qa_sim.status_code == 200
            assert r_qa_sim.json()["validation"]["is_valid"] is True

            r_create = await client.post(
                "/api/v1/approvals",
                json={
                    "langgraph_thread_id": "t-rbac",
                    "table_name": "DT_RelicsAndSynergies",
                    "diff_patch_json": {"row_name": "RLC_HydroCrossbow_T1"},
                    "idempotency_key": "rbac-approval-1",
                },
                headers={"Authorization": f"Bearer {tokens['qa_demo']}"},
            )
            assert r_create.status_code == 200
            app_id = r_create.json()["id"]

            r_qa_approve = await client.post(
                f"/api/v1/approvals/{app_id}/approve",
                headers={"Authorization": f"Bearer {tokens['qa_demo']}"},
            )
            assert r_qa_approve.status_code == 403

            # LEAD_DESIGNER succeeds on L2 approval
            r_des_approve = await client.post(
                f"/api/v1/approvals/{app_id}/approve",
                headers={"Authorization": f"Bearer {tokens['designer_demo']}"},
            )
            assert r_des_approve.status_code == 200
            assert r_des_approve.json()["won_cas"] is True
