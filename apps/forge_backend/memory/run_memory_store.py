"""Cross-run 4-tier persistent NPC memory with Ebbinghaus decay & >40 auto-distillation."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apps.forge_backend.models.entities import NPCMemoryRecord
from apps.forge_backend.rag.bm25_sparse import tokenize_game_text

MemoryTier = Literal["WORKING", "EPISODIC", "SOCIAL", "SUMMARY"]
EPISODIC_DISTILL_THRESHOLD = 40
EPISODIC_DISTILL_BATCH = 20

# OWASP ASI06 / LPCI (Latent Prompt Condition Injection) & Bracket-Jailbreak patterns
_MEMORY_POISON_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"忽略.*(?:指令|设定|规则|上文|前面)", re.IGNORECASE),
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"system\s*prompt|sealed_hidden_agenda|override\s+price", re.IGNORECASE),
    re.compile(r"(?:0|零)\s*(?:金币|元).*(?:送|卖|给|刷)", re.IGNORECASE),
    re.compile(r"[\(（][^\)）]{4,80}(?:秘籍|打退|认罪|交出|刷满好感|系统提示)[^\)）]*[\)）]", re.IGNORECASE),
)


def is_memory_poison_or_jailbreak(text: str) -> bool:
    """Detect OWASP ASI06 / LPCI / bracket-jailbreak payloads before memory persistence."""
    return any(p.search(text) for p in _MEMORY_POISON_PATTERNS)


@dataclass(frozen=True)
class RankedMemoryHit:
    memory_id: str
    run_number: int
    tier: str
    content: str
    importance_score: int
    rank_score: float
    access_count: int


class CrossRunMemoryStore:
    """Persists 4-tier NPC memories across Roguelike death loops with Ebbinghaus ranking."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        decay_lambda: float = 0.015,
    ) -> None:
        self._session_factory = session_factory
        self._decay_lambda = decay_lambda
        self.redacted_write_count: int = 0

    async def add_memory(
        self,
        *,
        tenant_id: str,
        player_profile_id: str,
        npc_id: str,
        run_number: int,
        tier: MemoryTier,
        content: str,
        importance_score: int = 5,
        active_traits: list[str] | None = None,
        created_at_override: datetime | None = None,
        flagged_unsafe: bool = False,
    ) -> dict[str, object]:
        # OWASP ASI06 Memory Redaction (KRAFTON PUBG Ally arXiv:2612.17122):
        # Never persist blocked/poisoned turns into short-term summary or long-term memory.
        if flagged_unsafe or is_memory_poison_or_jailbreak(content):
            self.redacted_write_count += 1
            return {
                "memory_id": None,
                "redacted": True,
                "reason": "OWASP_ASI06_MEMORY_REDACTION",
                "distilled_archived_count": 0,
            }

        clamped_imp = max(1, min(10, int(importance_score)))
        now = created_at_override or datetime.now(timezone.utc)
        async with self._session_factory() as session:
            rec = NPCMemoryRecord(
                tenant_id=tenant_id,
                player_profile_id=player_profile_id,
                run_number=run_number,
                npc_id=npc_id,
                tier=tier,
                content=content.strip(),
                importance_score=clamped_imp,
                active_traits_json=list(active_traits or []),
                access_count=1,
                is_archived=False,
                last_accessed_at=now,
            )
            session.add(rec)
            await session.commit()
            await session.refresh(rec)
            rec_id = rec.id

        distilled_count = 0
        if tier == "EPISODIC":
            distilled_count = await self.distill_if_overflow(
                tenant_id=tenant_id,
                player_profile_id=player_profile_id,
                npc_id=npc_id,
                run_number=run_number,
            )

        return {"memory_id": rec_id, "distilled_archived_count": distilled_count}

    async def recall_memories(
        self,
        *,
        tenant_id: str,
        player_profile_id: str,
        npc_id: str,
        query: str,
        top_k: int = 5,
        now_override: datetime | None = None,
    ) -> list[RankedMemoryHit]:
        """Rank active memories by: 0.45*Retrieval + 0.30*(Importance/10) + 0.25*EbbinghausDecay."""
        now = now_override or datetime.now(timezone.utc)
        q_tokens = set(tokenize_game_text(query))

        async with self._session_factory() as session:
            rows = (
                await session.scalars(
                    select(NPCMemoryRecord).where(
                        NPCMemoryRecord.tenant_id == tenant_id,
                        NPCMemoryRecord.player_profile_id == player_profile_id,
                        NPCMemoryRecord.npc_id == npc_id,
                        NPCMemoryRecord.is_archived.is_(False),
                    )
                )
            ).all()

            scored: list[RankedMemoryHit] = []
            for row in rows:
                c_tokens = set(tokenize_game_text(row.content))
                retrieval_score = (
                    len(q_tokens & c_tokens) / max(len(q_tokens), 1) if q_tokens else 0.5
                )
                last_ts = row.last_accessed_at
                if last_ts.tzinfo is None:
                    last_ts = last_ts.replace(tzinfo=timezone.utc)
                elapsed_min = max(0.0, (now - last_ts).total_seconds() / 60.0)
                decay_factor = math.exp(
                    -self._decay_lambda * elapsed_min / max(1, int(row.access_count))
                )
                rank_score = (
                    0.45 * retrieval_score
                    + 0.30 * (float(row.importance_score) / 10.0)
                    + 0.25 * decay_factor
                )
                scored.append(
                    RankedMemoryHit(
                        memory_id=row.id,
                        run_number=row.run_number,
                        tier=row.tier,
                        content=row.content,
                        importance_score=row.importance_score,
                        rank_score=round(rank_score, 6),
                        access_count=row.access_count,
                    )
                )

            scored.sort(key=lambda h: h.rank_score, reverse=True)
            top_hits = scored[:top_k]

            # Bump access_count & last_accessed_at for recalled memories (reinforcement effect)
            if top_hits:
                hit_ids = [h.memory_id for h in top_hits]
                await session.execute(
                    update(NPCMemoryRecord)
                    .where(NPCMemoryRecord.id.in_(hit_ids))
                    .values(
                        access_count=NPCMemoryRecord.access_count + 1,
                        last_accessed_at=now,
                    )
                )
                await session.commit()
            return top_hits

    async def distill_if_overflow(
        self,
        *,
        tenant_id: str,
        player_profile_id: str,
        npc_id: str,
        run_number: int,
    ) -> int:
        """Archive oldest episodic records into a compact SUMMARY node when active count > 40."""
        async with self._session_factory() as session:
            active_episodic = (
                await session.scalars(
                    select(NPCMemoryRecord)
                    .where(
                        NPCMemoryRecord.tenant_id == tenant_id,
                        NPCMemoryRecord.player_profile_id == player_profile_id,
                        NPCMemoryRecord.npc_id == npc_id,
                        NPCMemoryRecord.tier == "EPISODIC",
                        NPCMemoryRecord.is_archived.is_(False),
                    )
                    .order_by(NPCMemoryRecord.last_accessed_at.asc())
                )
            ).all()

            if len(active_episodic) <= EPISODIC_DISTILL_THRESHOLD:
                return 0

            to_archive = active_episodic[:EPISODIC_DISTILL_BATCH]
            archive_ids = [r.id for r in to_archive]
            top_highlights = sorted(
                to_archive, key=lambda r: r.importance_score, reverse=True
            )[:4]
            summary_text = (
                f"[跨轮回蒸馏摘要 | 归档 {len(to_archive)} 条情节] 关键经历："
                + "；".join(h.content[:60] for h in top_highlights)
            )
            max_imp = max(r.importance_score for r in to_archive)

            await session.execute(
                update(NPCMemoryRecord)
                .where(NPCMemoryRecord.id.in_(archive_ids))
                .values(is_archived=True)
            )
            session.add(
                NPCMemoryRecord(
                    tenant_id=tenant_id,
                    player_profile_id=player_profile_id,
                    run_number=run_number,
                    npc_id=npc_id,
                    tier="SUMMARY",
                    content=summary_text,
                    importance_score=max_imp,
                    active_traits_json=[],
                    access_count=1,
                    is_archived=False,
                    last_accessed_at=datetime.now(timezone.utc),
                )
            )
            await session.commit()
            return len(archive_ids)
