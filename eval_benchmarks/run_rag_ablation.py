"""15-Question GDD Hybrid RAG Ablation Benchmark (BM25 vs Dense BGE ONNX vs Hybrid+Rerank)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from apps.forge_backend.rag.chunker import load_gdd_directory
from apps.forge_backend.rag.hybrid_retriever import GDDHybridRetriever, RetrievalMode

ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = ROOT / "docs_gdd"
DATASET_PATH = ROOT / "eval_benchmarks" / "dataset_rag_15.json"
REPORT_PATH = ROOT / "eval_benchmarks" / "reports" / "rag_ablation_report.json"


def evaluate_ablation(
    retriever: GDDHybridRetriever | None = None,
) -> dict[str, Any]:
    if retriever is None:
        chunks = load_gdd_directory(DOCS_DIR)
        retriever = GDDHybridRetriever(chunks)

    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    modes: tuple[RetrievalMode, ...] = ("bm25", "dense", "hybrid_rerank")
    summary: dict[str, Any] = {
        "dataset_size": len(dataset),
        "embedder_provider": retriever.embedder.provider_name,
        "vram_mib_footprint": retriever.embedder.vram_mib_footprint,
        "modes": {},
    }

    for mode in modes:
        recall_hits = 0
        mrr_sum = 0.0
        deprecated_leaks = 0
        latencies: list[float] = []

        for item in dataset:
            resp = retriever.search(
                item["question"],
                tenant_id="copper_studio",
                only_active=True,
                module_scope=item.get("module_scope"),
                mode=mode,
                top_k=5,
            )
            latencies.append(resp.latency_ms)

            # Check zero deprecated leakage across all Top-5 hits
            for h in resp.hits:
                if h.chunk.status == "DEPRECATED":
                    deprecated_leaks += 1
                for bad_kw in item.get("forbidden_deprecated_keywords", []):
                    if bad_kw in h.chunk.text:
                        deprecated_leaks += 1

            # A hit is relevant if doc_code matches AND at least one expected keyword appears
            first_rel_rank: int | None = None
            for h in resp.hits:
                if h.chunk.doc_code == item["expected_doc_code"] and all(
                    kw.lower() in h.chunk.text.lower() for kw in item["expected_keywords"]
                ):
                    first_rel_rank = h.rank
                    break
            if first_rel_rank is not None:
                recall_hits += 1
                mrr_sum += 1.0 / first_rel_rank

        n = len(dataset)
        summary["modes"][mode] = {
            "recall_at_5": round(recall_hits / n, 4),
            "mrr": round(mrr_sum / n, 4),
            "deprecated_leak_count": deprecated_leaks,
            "deprecated_leak_rate": round(deprecated_leaks / max(n * 5, 1), 4),
            "avg_latency_ms": round(sum(latencies) / n, 2),
        }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    result = evaluate_ablation()
    print(json.dumps(result, ensure_ascii=False, indent=2))
