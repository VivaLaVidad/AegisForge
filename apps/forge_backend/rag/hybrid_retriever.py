"""Production Hybrid RAG Retriever with Pre-Filtering, Dense(BGE ONNX) + BM25 + RRF + Rerank."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Literal

import numpy as np

from apps.forge_backend.rag.bm25_sparse import BM25OkapiIndex
from apps.forge_backend.rag.chunker import GDDChunk
from apps.forge_backend.rag.onnx_embedder import BaseEmbedder, create_default_embedder
from apps.forge_backend.rag.reranker import ZeroVRAMHybridReranker

RetrievalMode = Literal["bm25", "dense", "hybrid_rerank"]


@dataclass(frozen=True)
class RetrievedHit:
    chunk: GDDChunk
    score: float
    rank: int


@dataclass(frozen=True)
class RetrievalResponse:
    query: str
    mode: RetrievalMode
    latency_ms: float
    embedder_provider: str
    vram_mib_footprint: int
    filtered_pool_size: int
    hits: list[RetrievedHit]

    def to_dict(self) -> dict[str, object]:
        return {
            "query": self.query,
            "mode": self.mode,
            "latency_ms": round(self.latency_ms, 2),
            "embedder_provider": self.embedder_provider,
            "vram_mib_footprint": self.vram_mib_footprint,
            "filtered_pool_size": self.filtered_pool_size,
            "hits": [
                {
                    "rank": h.rank,
                    "score": round(h.score, 5),
                    "chunk_id": h.chunk.chunk_id,
                    "doc_code": h.chunk.doc_code,
                    "doc_version": h.chunk.doc_version,
                    "status": h.chunk.status,
                    "module_scope": h.chunk.module_scope,
                    "heading_path": h.chunk.heading_path,
                    "text": h.chunk.text,
                }
                for h in self.hits
            ],
        }


class GDDHybridRetriever:
    """Pre-filtered Hybrid Retriever enforcing tenant_id & status='ACTIVE' before scoring."""

    def __init__(
        self,
        chunks: list[GDDChunk],
        *,
        embedder: BaseEmbedder | None = None,
        reranker: ZeroVRAMHybridReranker | None = None,
        rrf_k: int = 60,
    ) -> None:
        self._chunks = list(chunks)
        self._embedder = embedder or create_default_embedder()
        self._reranker = reranker or ZeroVRAMHybridReranker()
        self._rrf_k = rrf_k
        self._embeddings: np.ndarray = self._embedder.encode([c.text for c in self._chunks])

    @property
    def embedder(self) -> BaseEmbedder:
        return self._embedder

    def search(
        self,
        query: str,
        *,
        tenant_id: str = "copper_studio",
        only_active: bool = True,
        module_scope: str | None = None,
        mode: RetrievalMode = "hybrid_rerank",
        top_k: int = 5,
    ) -> RetrievalResponse:
        t0 = time.perf_counter()

        # STRICT PRE-FILTERING: DEPRECATED chunks never enter candidate scoring pool!
        candidate_indices = [
            idx
            for idx, chunk in enumerate(self._chunks)
            if chunk.tenant_id == tenant_id
            and (not only_active or chunk.status == "ACTIVE")
            and (module_scope is None or chunk.module_scope == module_scope.upper())
        ]
        if not candidate_indices:
            return RetrievalResponse(
                query=query,
                mode=mode,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                embedder_provider=self._embedder.provider_name,
                vram_mib_footprint=self._embedder.vram_mib_footprint,
                filtered_pool_size=0,
                hits=[],
            )

        pool_chunks = [self._chunks[i] for i in candidate_indices]
        pool_embs = self._embeddings[candidate_indices]

        # 1. Sparse BM25 scores on pre-filtered pool
        bm25_index = BM25OkapiIndex([c.text for c in pool_chunks])
        bm25_raw = bm25_index.score_all(query)
        max_bm25 = max(bm25_raw) if bm25_raw else 0.0
        bm25_norm = [(s / max_bm25) if max_bm25 > 1e-9 else 0.0 for s in bm25_raw]

        if mode == "bm25":
            order = sorted(range(len(pool_chunks)), key=lambda i: bm25_raw[i], reverse=True)[:top_k]
            hits = [
                RetrievedHit(chunk=pool_chunks[i], score=float(bm25_raw[i]), rank=rk + 1)
                for rk, i in enumerate(order)
            ]
            return RetrievalResponse(
                query=query,
                mode=mode,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                embedder_provider=self._embedder.provider_name,
                vram_mib_footprint=0,
                filtered_pool_size=len(pool_chunks),
                hits=hits,
            )

        # 2. Dense BGE cosine scores on pre-filtered pool
        q_vec = self._embedder.encode([query])[0]
        dense_scores = (pool_embs @ q_vec).tolist()

        if mode == "dense":
            order = sorted(
                range(len(pool_chunks)), key=lambda i: dense_scores[i], reverse=True
            )[:top_k]
            hits = [
                RetrievedHit(chunk=pool_chunks[i], score=float(dense_scores[i]), rank=rk + 1)
                for rk, i in enumerate(order)
            ]
            return RetrievalResponse(
                query=query,
                mode=mode,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                embedder_provider=self._embedder.provider_name,
                vram_mib_footprint=self._embedder.vram_mib_footprint,
                filtered_pool_size=len(pool_chunks),
                hits=hits,
            )

        # 3. Hybrid RRF (k=60) + Zero-VRAM Rerank
        dense_rank_order = sorted(
            range(len(pool_chunks)), key=lambda i: dense_scores[i], reverse=True
        )
        bm25_rank_order = sorted(range(len(pool_chunks)), key=lambda i: bm25_raw[i], reverse=True)
        dense_rank = {idx: r + 1 for r, idx in enumerate(dense_rank_order)}
        bm25_rank = {idx: r + 1 for r, idx in enumerate(bm25_rank_order)}

        rrf_candidates: list[tuple[GDDChunk, float, float, float]] = []
        for idx, chunk in enumerate(pool_chunks):
            rrf = 1.0 / (self._rrf_k + dense_rank[idx]) + 1.0 / (self._rrf_k + bm25_rank[idx])
            rrf_candidates.append((chunk, rrf, float(dense_scores[idx]), float(bm25_norm[idx])))

        rrf_candidates.sort(key=lambda item: item[1], reverse=True)
        top_20 = rrf_candidates[:20]
        reranked = self._reranker.rerank(query=query, candidates=top_20, top_k=top_k)
        hits = [
            RetrievedHit(chunk=chunk, score=score, rank=rk + 1)
            for rk, (chunk, score) in enumerate(reranked)
        ]
        return RetrievalResponse(
            query=query,
            mode=mode,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            embedder_provider=self._embedder.provider_name,
            vram_mib_footprint=self._embedder.vram_mib_footprint,
            filtered_pool_size=len(pool_chunks),
            hits=hits,
        )
