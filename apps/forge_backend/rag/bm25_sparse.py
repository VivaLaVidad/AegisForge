"""Chinese jieba + ASCII code-identifier preserving BM25Okapi sparse retriever."""

from __future__ import annotations

import math
import re
from collections import Counter

import jieba

_CODE_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.\-]{1,}|[0-9]+(?:\.[0-9]+)?%?")
_CN_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")

# Pre-register domain game terms into jieba so Chinese technical phrases split cleanly
for _term in (
    "内置冷却",
    "永动机",
    "乘区",
    "独立乘法",
    "霜火陶瓮",
    "青铜引雷桩",
    "淬火铁砧台",
    "地刺翻板",
    "铜壶驿站",
    "血祭应激",
    "生死相托",
    "绝境替死",
    "防倒卖",
    "净水井",
    "草药占卜师",
    "发条废铁",
):
    jieba.add_word(_term)


def tokenize_game_text(text: str) -> list[str]:
    """Tokenize mixed Chinese GDD prose + exact ASCII code identifiers (RLC_*, PROP_*, v1.2)."""
    tokens: list[str] = []
    # 1. Exact ASCII identifiers & numeric percentages (lowercased)
    for m in _CODE_TOKEN_RE.findall(text):
        low = m.lower()
        tokens.append(low)
        if "_" in low:
            for part in low.split("_"):
                if len(part) >= 2:
                    tokens.append(part)
    # 2. Chinese words via jieba
    for cn_run in _CN_RUN_RE.findall(text):
        for w in jieba.cut(cn_run):
            w = w.strip()
            if len(w) >= 1:
                tokens.append(w)
    return tokens


class BM25OkapiIndex:
    """Zero-dependency BM25Okapi sparse retrieval index over pre-filtered chunks."""

    def __init__(self, documents: list[str], *, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._doc_tokens = [tokenize_game_text(doc) for doc in documents]
        self._doc_freqs: list[Counter[str]] = [Counter(toks) for toks in self._doc_tokens]
        self._doc_lens = [len(toks) for toks in self._doc_tokens]
        self._avgdl = sum(self._doc_lens) / max(len(self._doc_lens), 1)
        self._n_docs = len(documents)

        df: Counter[str] = Counter()
        for freq_map in self._doc_freqs:
            for term in freq_map:
                df[term] += 1
        self._idf: dict[str, float] = {
            term: math.log(1.0 + (self._n_docs - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def score_all(self, query: str) -> list[float]:
        q_tokens = tokenize_game_text(query)
        scores = [0.0] * self._n_docs
        if not q_tokens or self._n_docs == 0:
            return scores
        for i, freq_map in enumerate(self._doc_freqs):
            dl = self._doc_lens[i]
            if dl == 0:
                continue
            denom_norm = self.k1 * (1.0 - self.b + self.b * (dl / max(self._avgdl, 1e-6)))
            s = 0.0
            for qt in q_tokens:
                tf = freq_map.get(qt, 0)
                if tf > 0:
                    idf = self._idf.get(qt, 0.0)
                    s += idf * (tf * (self.k1 + 1.0)) / (tf + denom_norm)
            scores[i] = s
        return scores
