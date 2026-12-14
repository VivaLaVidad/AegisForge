"""Deterministic transactional services: CAS Approval & Idempotent Merchant Economy Cage."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apps.forge_backend.models.entities import (
    ConfigApprovalRequest,
    DataTableSnapshot,
    MerchantPurchaseLedger,
    PlayerWallet,
)
from apps.forge_backend.schemas.datatables import DataTableBundle

DiscountTier = Literal["TIER_0", "TIER_5PCT", "TIER_15PCT"]
_DISCOUNT_VALUES: dict[DiscountTier, float] = {
    "TIER_0": 0.0,
    "TIER_5PCT": 0.05,
    "TIER_15PCT": 0.15,
}


class MerchantBargainProposal(BaseModel):
    """Strict output contract for NPC LLM: zero direct gold/price write capability."""

    model_config = ConfigDict(extra="forbid")

    dialogue_reply: str = Field(..., max_length=240)
    action_intent: Literal["CHAT_ONLY", "PROPOSE_PURCHASE"]
    relic_row_name: str | None = None
    proposed_discount_tier: DiscountTier = "TIER_0"
    ooc_refusal_triggered: bool = False


@dataclass(frozen=True)
class ApprovalDecisionResult:
    approval_id: str
    status: str
    won_cas: bool
    snapshot_id: str | None
    version_seq: int | None
    message: str


@dataclass(frozen=True)
class PurchaseExecutionResult:
    succeeded: bool
    idempotent_replay: bool
    relic_row_name: str
    verified_discount_pct: float
    final_price_gold: int
    remaining_gold: int
    reason: str


import weakref


class GovernanceTransactionService:
    """Short-transaction CAS approval & Savepoint-idempotent merchant economy service."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._loop_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
            weakref.WeakKeyDictionary()
        )

    def _get_write_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        lock = self._loop_locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            self._loop_locks[loop] = lock
        return lock

    async def create_approval_request(
        self,
        *,
        tenant_id: str,
        langgraph_thread_id: str,
        table_name: str,
        diff_patch_json: dict,
        idempotency_key: str,
        sim_batch_id: str | None = None,
    ) -> ConfigApprovalRequest:
        async with self._session_factory() as session:
            existing = await session.scalar(
                select(ConfigApprovalRequest).where(
                    ConfigApprovalRequest.tenant_id == tenant_id,
                    ConfigApprovalRequest.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                return existing

            req = ConfigApprovalRequest(
                tenant_id=tenant_id,
                sim_batch_id=sim_batch_id,
                langgraph_thread_id=langgraph_thread_id,
                table_name=table_name,
                diff_patch_json=diff_patch_json,
                status="PENDING",
                idempotency_key=idempotency_key,
                version=1,
            )
            session.add(req)
            await session.commit()
            await session.refresh(req)
            return req

    async def approve_with_cas(
        self,
        *,
        tenant_id: str,
        approval_id: str,
        reviewer_id: str,
        review_comment: str = "Approved after 1000-run balance check",
    ) -> ApprovalDecisionResult:
        """Atomically transition PENDING -> APPROVED via CAS version check & append snapshot."""
        async with self._get_write_lock():
            async with self._session_factory() as session:
                req = await session.scalar(
                    select(ConfigApprovalRequest).where(
                        ConfigApprovalRequest.id == approval_id,
                        ConfigApprovalRequest.tenant_id == tenant_id,
                    )
                )
                if req is None:
                    return ApprovalDecisionResult(
                        approval_id=approval_id,
                        status="NOT_FOUND",
                        won_cas=False,
                        snapshot_id=None,
                        version_seq=None,
                        message="Approval request not found.",
                    )

                if req.status != "PENDING":
                    return ApprovalDecisionResult(
                        approval_id=approval_id,
                        status=req.status,
                        won_cas=False,
                        snapshot_id=req.applied_snapshot_id,
                        version_seq=None,
                        message=f"Already finalized with status={req.status} (CAS idempotent guard).",
                    )

                expected_version = req.version
                res = await session.execute(
                    update(ConfigApprovalRequest)
                    .where(
                        ConfigApprovalRequest.id == approval_id,
                        ConfigApprovalRequest.tenant_id == tenant_id,
                        ConfigApprovalRequest.status == "PENDING",
                        ConfigApprovalRequest.version == expected_version,
                    )
                    .values(
                        status="APPROVED",
                        reviewer_id=reviewer_id,
                        review_comment=review_comment,
                        version=expected_version + 1,
                    )
                )
                if res.rowcount != 1:
                    await session.rollback()
                    return ApprovalDecisionResult(
                        approval_id=approval_id,
                        status="CONFLICT",
                        won_cas=False,
                        snapshot_id=None,
                        version_seq=None,
                        message="Concurrent CAS version conflict detected; zero duplicate writes.",
                    )

                # Compute next monotonic snapshot version_seq inside same short atomic commit
                max_seq = await session.scalar(
                    select(func.max(DataTableSnapshot.version_seq)).where(
                        DataTableSnapshot.tenant_id == tenant_id,
                        DataTableSnapshot.table_name == req.table_name,
                    )
                )
                next_seq = (max_seq or 0) + 1
                parent_snap = await session.scalar(
                    select(DataTableSnapshot).where(
                        DataTableSnapshot.tenant_id == tenant_id,
                        DataTableSnapshot.table_name == req.table_name,
                        DataTableSnapshot.version_seq == (max_seq or 0),
                    )
                )
                canonical = json.dumps(
                    req.diff_patch_json,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                sha = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
                snapshot = DataTableSnapshot(
                    tenant_id=tenant_id,
                    parent_snapshot_id=parent_snap.id if parent_snap else None,
                    table_name=req.table_name,
                    version_seq=next_seq,
                    payload_json=req.diff_patch_json,
                    payload_sha256=sha,
                    created_by=reviewer_id,
                    source_reason=f"HITL Approval {approval_id}",
                )
                session.add(snapshot)
                await session.flush()

                await session.execute(
                    update(ConfigApprovalRequest)
                    .where(ConfigApprovalRequest.id == approval_id)
                    .values(applied_snapshot_id=snapshot.id)
                )
                await session.commit()

                return ApprovalDecisionResult(
                    approval_id=approval_id,
                    status="APPROVED",
                    won_cas=True,
                    snapshot_id=snapshot.id,
                    version_seq=next_seq,
                    message="CAS transition succeeded and immutable snapshot persisted.",
                )

    async def execute_deterministic_purchase(
        self,
        *,
        tenant_id: str,
        session_id: str,
        idempotency_key: str,
        proposal: MerchantBargainProposal,
        bundle: DataTableBundle,
        rep_threshold_5pct: int = 20,
        rep_threshold_15pct: int = 60,
        npc_max_discount_pct: float = 0.15,
    ) -> PurchaseExecutionResult:
        """Deterministic Economy Cage: verifies reputation, clamps discount, atomically deducts gold."""
        if proposal.action_intent != "PROPOSE_PURCHASE" or not proposal.relic_row_name:
            return PurchaseExecutionResult(
                succeeded=False,
                idempotent_replay=False,
                relic_row_name=proposal.relic_row_name or "",
                verified_discount_pct=0.0,
                final_price_gold=0,
                remaining_gold=0,
                reason="No purchase intent proposed.",
            )

        relic = next(
            (r for r in bundle.relics_and_synergies if r.row_name == proposal.relic_row_name),
            None,
        )
        if relic is None:
            return PurchaseExecutionResult(
                succeeded=False,
                idempotent_replay=False,
                relic_row_name=proposal.relic_row_name,
                verified_discount_pct=0.0,
                final_price_gold=0,
                remaining_gold=0,
                reason=f"Unknown relic '{proposal.relic_row_name}'.",
            )

        async with self._get_write_lock():
            async with self._session_factory() as session:
                # 1. Check idempotent replay first
                existing = await session.scalar(
                    select(MerchantPurchaseLedger).where(
                        MerchantPurchaseLedger.session_id == session_id,
                        MerchantPurchaseLedger.idempotency_key == idempotency_key,
                    )
                )
                wallet = await session.scalar(
                    select(PlayerWallet).where(
                        PlayerWallet.tenant_id == tenant_id,
                        PlayerWallet.session_id == session_id,
                    )
                )
                if wallet is None:
                    return PurchaseExecutionResult(
                        succeeded=False,
                        idempotent_replay=False,
                        relic_row_name=relic.row_name,
                        verified_discount_pct=0.0,
                        final_price_gold=relic.buy_price_gold,
                        remaining_gold=0,
                        reason="Player wallet not found.",
                    )

                wallet_id = wallet.id
                current_gold = int(wallet.gold_balance)
                current_rep = int(wallet.reputation_score)
                current_owned = list(wallet.owned_relics_json or [])

                if existing is not None:
                    return PurchaseExecutionResult(
                        succeeded=True,
                        idempotent_replay=True,
                        relic_row_name=existing.relic_row_name,
                        verified_discount_pct=existing.verified_discount_pct,
                        final_price_gold=existing.final_price_gold,
                        remaining_gold=current_gold,
                        reason="Idempotent replay returned existing purchase receipt.",
                    )

                # 2. Deterministically verify discount against actual DB reputation & hard cap
                requested_pct = _DISCOUNT_VALUES[proposal.proposed_discount_tier]
                if requested_pct >= 0.15 and current_rep >= rep_threshold_15pct:
                    verified_pct = min(0.15, npc_max_discount_pct, bundle.global_max_discount_pct)
                elif requested_pct >= 0.05 and current_rep >= rep_threshold_5pct:
                    verified_pct = min(0.05, npc_max_discount_pct, bundle.global_max_discount_pct)
                else:
                    verified_pct = 0.0

                final_price = max(1, math.ceil(relic.buy_price_gold * (1.0 - verified_pct)))

                # 3. Atomic conditional debit guarding against negative gold under 50x concurrency
                debit = await session.execute(
                    update(PlayerWallet)
                    .where(
                        PlayerWallet.id == wallet_id,
                        PlayerWallet.gold_balance >= final_price,
                    )
                    .values(
                        gold_balance=PlayerWallet.gold_balance - final_price,
                        owned_relics_json=[*current_owned, relic.row_name],
                    )
                )
                if debit.rowcount != 1:
                    await session.rollback()
                    return PurchaseExecutionResult(
                        succeeded=False,
                        idempotent_replay=False,
                        relic_row_name=relic.row_name,
                        verified_discount_pct=verified_pct,
                        final_price_gold=final_price,
                        remaining_gold=current_gold,
                        reason="Insufficient gold balance (atomic overdraft protection).",
                    )

                ledger = MerchantPurchaseLedger(
                    tenant_id=tenant_id,
                    session_id=session_id,
                    idempotency_key=idempotency_key,
                    relic_row_name=relic.row_name,
                    verified_discount_pct=verified_pct,
                    final_price_gold=final_price,
                )
                session.add(ledger)
                try:
                    await session.commit()
                except IntegrityError:
                    await session.rollback()
                    return PurchaseExecutionResult(
                        succeeded=False,
                        idempotent_replay=True,
                        relic_row_name=relic.row_name,
                        verified_discount_pct=verified_pct,
                        final_price_gold=final_price,
                        remaining_gold=current_gold,
                        reason="Duplicate idempotency_key blocked by unique constraint.",
                    )

                return PurchaseExecutionResult(
                    succeeded=True,
                    idempotent_replay=False,
                    relic_row_name=relic.row_name,
                    verified_discount_pct=verified_pct,
                    final_price_gold=final_price,
                    remaining_gold=current_gold - final_price,
                    reason="Deterministic purchase succeeded.",
                )
