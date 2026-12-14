"""Zero-VRAM CPU Bilingual Reranker blending BGE dense interaction + exact code-term coverage."""

from __future__ import annotations

import re

from apps.forge_backend.rag.bm25_sparse import tokenize_game_text
from apps.forge_backend.rag.chunker import GDDChunk

_EXACT_CODE_RE = re.compile(r"\b(?:RLC|PROP|AFX|EVT|TRAIT|ENM|CHM)_[A-Za-z0-9_]+\b")


class ZeroVRAMHybridReranker:
    """Fast (<5ms CPU, 0 MiB VRAM) precision reranker tailored for Chinese GDD + code IDs."""

    vram_mib_footprint: int = 0

    def rerank(
        self,
        *,
        query: str,
        candidates: list[tuple[GDDChunk, float, float, float]],
        top_k: int = 5,
    ) -> list[tuple[GDDChunk, float]]:
        """Input tuples: (chunk, rrf_score, dense_cosine, bm25_norm)."""
        q_tokens = set(tokenize_game_text(query))
        q_codes = {m.lower() for m in _EXACT_CODE_RE.findall(query)}
        rescored: list[tuple[GDDChunk, float]] = []

        for chunk, rrf_score, dense_cos, bm25_norm in candidates:
            chunk_low = chunk.text.lower()
            heading_low = chunk.heading_path.lower()
            c_tokens = set(tokenize_game_text(chunk.text))

            # 1. Token coverage overlap
            coverage = len(q_tokens & c_tokens) / max(len(q_tokens), 1)
            # 2. Heading boost
            h_tokens = set(tokenize_game_text(heading_low))
            heading_hit = len(q_tokens & h_tokens) / max(len(q_tokens), 1)
            # 3. Exact code identifier lock-on boost (critical for RLC_*, PROP_*, AFX_*, TRAIT_*)
            code_bonus = 0.0
            if q_codes:
                matched_codes = sum(1 for code in q_codes if code in chunk_low)
                code_bonus = 0.35 * (matched_codes / len(q_codes))

            final_score = (
                0.35 * dense_cos
                + 0.25 * bm25_norm
                + 0.20 * min(1.0, rrf_score * 30.0)
                + 0.12 * coverage
                + 0.08 * heading_hit
                + code_bonus
            )
            rescored.append((chunk, round(float(final_score), 6)))

        rescored.sort(key=lambda item: item[1], reverse=True)
        return rescored[:top_k]
