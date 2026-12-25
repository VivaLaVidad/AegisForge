"""Tests for Zero-VRAM Real BAAI/bge-small-zh-v1.5 Hybrid RAG & 15-Question Ablation."""

from __future__ import annotations

from pathlib import Path
import json

import numpy as np
import pytest

from apps.forge_backend.rag.bm25_sparse import tokenize_game_text
from apps.forge_backend.rag.chunker import load_gdd_directory
from apps.forge_backend.rag.hybrid_retriever import GDDHybridRetriever
from apps.forge_backend.rag.onnx_embedder import BGEOnnxCPUEmbedder, DeterministicHashEmbedder
from eval_benchmarks.run_rag_ablation import evaluate_ablation

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs_gdd"
DATASET_15_PATH = REPO_ROOT / "eval_benchmarks" / "dataset_rag_15.json"
DATASET_15 = json.loads(DATASET_15_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def real_bge_retriever() -> GDDHybridRetriever:
    chunks = load_gdd_directory(DOCS_DIR, tenant_id="copper_studio")
    return GDDHybridRetriever(chunks, embedder=BGEOnnxCPUEmbedder())


def test_gdd_chunker_loads_both_deprecated_and_active_versions() -> None:
    chunks = load_gdd_directory(DOCS_DIR, tenant_id="copper_studio")
    dep = [c for c in chunks if c.status == "DEPRECATED"]
    act = [c for c in chunks if c.status == "ACTIVE"]
    assert len(dep) >= 3
    assert len(act) >= 10
    assert all(c.doc_version == "v1.0" for c in dep)
    assert all(c.doc_version == "v1.2" for c in act)


def test_real_bge_cpu_embedder_uses_zero_vram_and_returns_512_normalized_vectors() -> None:
    emb = BGEOnnxCPUEmbedder()
    assert emb.vram_mib_footprint == 0
    assert emb.dimension == 512
    assert "bge-small-zh-v1.5" in emb.provider_name
    vecs = emb.encode(["青铜引雷桩潮湿感电倍率", "霜火陶瓮减速上限"])
    assert vecs.shape == (2, 512)
    norms = np.linalg.norm(vecs, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-4)


def test_tokenizer_preserves_exact_code_identifiers_and_chinese_terms() -> None:
    toks = tokenize_game_text("检查 RLC_FurnaceHeart_T2 和 PROP_ElectroPillar_NW 的内置冷却")
    assert "rlc_furnaceheart_t2" in toks
    assert "prop_electropillar_nw" in toks
    assert "内置冷却" in toks


def test_prefilter_blocks_100_percent_of_v1_0_deprecated_chunks(
    real_bge_retriever: GDDHybridRetriever,
) -> None:
    for q in [
        "霜火陶瓮的减速比例上限是多少？",
        "遗物内置冷却最低允许多少秒？",
        "铜壶驿站黑市最高折扣上限是多少？",
        "水雷感电反应倍率是多少？",
    ]:
        resp = real_bge_retriever.search(q, only_active=True, mode="hybrid_rerank", top_k=5)
        assert len(resp.hits) > 0
        assert all(h.chunk.status == "ACTIVE" for h in resp.hits)
        assert all(h.chunk.doc_version == "v1.2" for h in resp.hits)
        assert all("DEPRECATED_" not in h.chunk.text for h in resp.hits)


def test_tenant_isolation_prevents_cross_tenant_chunk_leak(
    real_bge_retriever: GDDHybridRetriever,
) -> None:
    resp = real_bge_retriever.search("霜火减速上限", tenant_id="other_studio", only_active=True)
    assert resp.filtered_pool_size == 0
    assert resp.hits == []


def test_module_scope_prefilter_narrows_to_economy_docs_only(
    real_bge_retriever: GDDHybridRetriever,
) -> None:
    resp = real_bge_retriever.search(
        "折扣和抢劫商队涨价",
        tenant_id="copper_studio",
        only_active=True,
        module_scope="ECONOMY",
        top_k=5,
    )
    assert len(resp.hits) > 0
    assert all(h.chunk.module_scope == "ECONOMY" for h in resp.hits)


def test_15_question_ablation_meets_week2_dod_thresholds(
    real_bge_retriever: GDDHybridRetriever,
) -> None:
    report = evaluate_ablation(real_bge_retriever)
    assert report["dataset_size"] == 15
    assert report["vram_mib_footprint"] == 0
    full = report["modes"]["hybrid_rerank"]
    assert full["recall_at_5"] >= 0.88
    assert full["mrr"] >= 0.80
    assert full["deprecated_leak_count"] == 0
    assert full["deprecated_leak_rate"] == 0.0
    assert full["avg_latency_ms"] < 60.0
    # Hybrid+Rerank must match or beat dense-only MRR
    assert full["mrr"] >= report["modes"]["dense"]["mrr"]


def test_deterministic_hash_embedder_fallback_works_offline() -> None:
    fb = DeterministicHashEmbedder(dimension=256)
    vecs = fb.encode(["RLC_HydroCrossbow_T1", "寒泉水弩"])
    assert vecs.shape == (2, 256)
    assert fb.vram_mib_footprint == 0


@pytest.mark.parametrize("case", DATASET_15, ids=[c["id"] for c in DATASET_15])
def test_every_benchmark_question_hits_active_ground_truth_with_zero_deprecated_leak(
    real_bge_retriever: GDDHybridRetriever,
    case: dict[str, object],
) -> None:
    resp = real_bge_retriever.search(
        str(case["question"]),
        tenant_id="copper_studio",
        only_active=True,
        mode="hybrid_rerank",
        top_k=5,
    )
    assert len(resp.hits) > 0
    assert all(h.chunk.status == "ACTIVE" for h in resp.hits)
    assert all(h.chunk.doc_version == "v1.2" for h in resp.hits)

    expected_doc = str(case["expected_doc_code"])
    expected_keywords = [str(k) for k in case["expected_keywords"]]
    forbidden = [str(k) for k in case["forbidden_deprecated_keywords"]]

    top5_text = "\n".join(h.chunk.text for h in resp.hits)
    assert any(h.chunk.doc_code == expected_doc for h in resp.hits)
    assert any(kw in top5_text for kw in expected_keywords)
    for bad in forbidden:
        assert bad not in top5_text


@pytest.mark.parametrize("mode", ["sparse", "dense", "hybrid", "hybrid_rerank"])
def test_all_four_retrieval_modes_return_active_ranked_results(
    real_bge_retriever: GDDHybridRetriever,
    mode: str,
) -> None:
    resp = real_bge_retriever.search(
        "青铜引雷桩 潮湿 感电倍率",
        tenant_id="copper_studio",
        only_active=True,
        mode=mode,  # type: ignore[arg-type]
        top_k=3,
    )
    assert len(resp.hits) >= 1
    assert resp.mode == mode
    assert all(h.chunk.status == "ACTIVE" for h in resp.hits)
