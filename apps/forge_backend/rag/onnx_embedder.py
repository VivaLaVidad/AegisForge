"""Zero-VRAM CPU ONNX Embedder for real BAAI/bge-small-zh-v1.5 (zero transformers/pandas dep)."""

from __future__ import annotations

import glob
import hashlib
import json
import math
from abc import ABC, abstractmethod
from pathlib import Path

import numpy as np

DEFAULT_BGE_CACHE_GLOB = str(
    Path.home() / ".cache" / "huggingface" / "hub" / "models--BAAI--bge-small-zh-v1.5" / "snapshots" / "*"
)
DEFAULT_ONNX_EXPORT_PATH = Path(r"D:\DevCaches\ONNX_Models\bge_small_zh_v15.onnx")


class BaseEmbedder(ABC):
    """Pluggable embedding contract."""

    dimension: int = 512
    vram_mib_footprint: int = 0
    provider_name: str = "CPU"

    @abstractmethod
    def encode(self, texts: list[str]) -> np.ndarray:
        """Return L2-normalized float32 embeddings of shape (len(texts), dimension)."""


class DeterministicHashEmbedder(BaseEmbedder):
    """Lightweight offline fallback embedder for environments without local BGE weights."""

    def __init__(self, dimension: int = 512) -> None:
        self.dimension = dimension
        self.vram_mib_footprint = 0
        self.provider_name = "DeterministicHashCPU"

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dimension), dtype=np.float32)
        for row_idx, text in enumerate(texts):
            cleaned = text.lower()
            # Character 2-grams + ASCII words capture both Chinese semantics & code IDs
            tokens: list[str] = []
            for i in range(len(cleaned) - 1):
                bg = cleaned[i : i + 2].strip()
                if len(bg) == 2:
                    tokens.append(bg)
            for tok in cleaned.split():
                if tok:
                    tokens.append(tok)
            if not tokens:
                tokens = [cleaned or "empty"]
            for tok in tokens:
                h = hashlib.md5(tok.encode("utf-8")).digest()
                idx = int.from_bytes(h[:4], "little") % self.dimension
                sign = 1.0 if (h[4] & 1) == 0 else -1.0
                out[row_idx, idx] += sign
            norm = float(np.linalg.norm(out[row_idx]))
            if norm > 1e-8:
                out[row_idx] /= norm
        return out


def _build_minimal_bge_torch_model(snapshot_dir: Path):
    """Load real BAAI/bge-small-zh-v1.5 safetensors on CPU with zero transformers/pandas dep."""
    import safetensors.torch as st
    import torch
    import torch.nn as nn

    cfg = json.loads((snapshot_dir / "config.json").read_text(encoding="utf-8"))
    hidden = int(cfg["hidden_size"])
    num_layers = int(cfg["num_hidden_layers"])
    num_heads = int(cfg["num_attention_heads"])
    inter = int(cfg["intermediate_size"])
    vocab = int(cfg["vocab_size"])
    max_pos = int(cfg.get("max_position_embeddings", 512))
    type_vocab = int(cfg.get("type_vocab_size", 2))
    eps = float(cfg.get("layer_norm_eps", 1e-12))

    class _MinimalBertSelfAttention(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.num_heads = num_heads
            self.head_dim = hidden // num_heads
            self.query = nn.Linear(hidden, hidden)
            self.key = nn.Linear(hidden, hidden)
            self.value = nn.Linear(hidden, hidden)

        def forward(self, x: torch.Tensor, attn_mask: torch.Tensor) -> torch.Tensor:
            bsz, seqlen, _ = x.shape
            q = self.query(x).view(bsz, seqlen, self.num_heads, self.head_dim).transpose(1, 2)
            k = self.key(x).view(bsz, seqlen, self.num_heads, self.head_dim).transpose(1, 2)
            v = self.value(x).view(bsz, seqlen, self.num_heads, self.head_dim).transpose(1, 2)
            scores = torch.matmul(q, k.transpose(-1, -2)) / math.sqrt(self.head_dim)
            scores = scores + attn_mask
            probs = torch.softmax(scores, dim=-1)
            ctx = torch.matmul(probs, v).transpose(1, 2).contiguous().view(bsz, seqlen, hidden)
            return ctx

    class _MinimalBertAttentionOutput(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.dense = nn.Linear(hidden, hidden)
            self.LayerNorm = nn.LayerNorm(hidden, eps=eps)

        def forward(self, hidden_states: torch.Tensor, residual: torch.Tensor) -> torch.Tensor:
            return self.LayerNorm(self.dense(hidden_states) + residual)

    class _MinimalBertAttention(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.self = _MinimalBertSelfAttention()
            self.output = _MinimalBertAttentionOutput()

        def forward(self, x: torch.Tensor, attn_mask: torch.Tensor) -> torch.Tensor:
            ctx = self.self(x, attn_mask)
            return self.output(ctx, x)

    class _MinimalBertIntermediate(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.dense = nn.Linear(hidden, inter)

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            return torch.nn.functional.gelu(self.dense(x))

    class _MinimalBertOutput(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.dense = nn.Linear(inter, hidden)
            self.LayerNorm = nn.LayerNorm(hidden, eps=eps)

        def forward(self, hidden_states: torch.Tensor, residual: torch.Tensor) -> torch.Tensor:
            return self.LayerNorm(self.dense(hidden_states) + residual)

    class _MinimalBertLayer(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.attention = _MinimalBertAttention()
            self.intermediate = _MinimalBertIntermediate()
            self.output = _MinimalBertOutput()

        def forward(self, x: torch.Tensor, attn_mask: torch.Tensor) -> torch.Tensor:
            attn_out = self.attention(x, attn_mask)
            inter_out = self.intermediate(attn_out)
            return self.output(inter_out, attn_out)

    class _MinimalBertEmbeddings(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.word_embeddings = nn.Embedding(vocab, hidden)
            self.position_embeddings = nn.Embedding(max_pos, hidden)
            self.token_type_embeddings = nn.Embedding(type_vocab, hidden)
            self.LayerNorm = nn.LayerNorm(hidden, eps=eps)

        def forward(self, input_ids: torch.Tensor, token_type_ids: torch.Tensor) -> torch.Tensor:
            seqlen = input_ids.shape[1]
            pos_ids = torch.arange(seqlen, dtype=torch.long, device=input_ids.device).unsqueeze(0)
            x = (
                self.word_embeddings(input_ids)
                + self.position_embeddings(pos_ids)
                + self.token_type_embeddings(token_type_ids)
            )
            return self.LayerNorm(x)

    class _MinimalBertEncoder(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.layer = nn.ModuleList([_MinimalBertLayer() for _ in range(num_layers)])

        def forward(self, x: torch.Tensor, attn_mask: torch.Tensor) -> torch.Tensor:
            for layer in self.layer:
                x = layer(x, attn_mask)
            return x

    class _MinimalBGEEncoder(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.embeddings = _MinimalBertEmbeddings()
            self.encoder = _MinimalBertEncoder()

        def forward(
            self,
            input_ids: torch.Tensor,
            attention_mask: torch.Tensor,
            token_type_ids: torch.Tensor,
        ) -> torch.Tensor:
            ext_mask = (1.0 - attention_mask.to(torch.float32)) * -10000.0
            ext_mask = ext_mask[:, None, None, :]
            x = self.embeddings(input_ids, token_type_ids)
            x = self.encoder(x, ext_mask)
            cls_emb = x[:, 0, :]
            return torch.nn.functional.normalize(cls_emb, p=2, dim=1)

    model = _MinimalBGEEncoder().to("cpu").eval()
    weights = st.load_file(str(snapshot_dir / "model.safetensors"))
    filtered = {
        k: v
        for k, v in weights.items()
        if not k.startswith("pooler.") and k != "embeddings.position_ids"
    }
    missing, unexpected = model.load_state_dict(filtered, strict=True)
    if missing or unexpected:
        raise RuntimeError(f"Weight mismatch loading BGE: missing={missing}, unexpected={unexpected}")
    return model


class BGEOnnxCPUEmbedder(BaseEmbedder):
    """Real BAAI/bge-small-zh-v1.5 512-dim CPU embedder (ONNXRuntime if exported, else PureTorch CPU; 0 VRAM)."""

    def __init__(
        self,
        *,
        snapshot_dir: Path | None = None,
        onnx_path: Path = DEFAULT_ONNX_EXPORT_PATH,
        max_length: int = 256,
    ) -> None:
        from tokenizers import Tokenizer

        if snapshot_dir is None:
            matches = sorted(glob.glob(DEFAULT_BGE_CACHE_GLOB))
            if not matches:
                raise FileNotFoundError("Local BAAI/bge-small-zh-v1.5 snapshot not found in cache.")
            snapshot_dir = Path(matches[0])

        self.snapshot_dir = snapshot_dir
        self.onnx_path = onnx_path
        self.dimension = 512
        self.vram_mib_footprint = 0
        self._tokenizer = Tokenizer.from_file(str(self.snapshot_dir / "tokenizer.json"))
        self._tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        self._tokenizer.enable_truncation(max_length=max_length)
        self._ort_session = None
        self._torch_model = None

        if self.onnx_path.exists():
            import onnxruntime as ort

            sess_opts = ort.SessionOptions()
            sess_opts.intra_op_num_threads = 4
            sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            self._ort_session = ort.InferenceSession(
                str(self.onnx_path),
                sess_options=sess_opts,
                providers=["CPUExecutionProvider"],
            )
            self.provider_name = "ONNXRuntime-CPU (BAAI/bge-small-zh-v1.5)"
        else:
            import torch

            torch.set_num_threads(4)
            self._torch_model = _build_minimal_bge_torch_model(self.snapshot_dir)
            self.provider_name = "PureTorch-CPU-ZeroVRAM (BAAI/bge-small-zh-v1.5)"

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        encs = self._tokenizer.encode_batch(texts)
        input_ids = np.array([e.ids for e in encs], dtype=np.int64)
        attention_mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
        token_type_ids = np.array([e.type_ids for e in encs], dtype=np.int64)
        if self._ort_session is not None:
            outputs = self._ort_session.run(
                ["cls_embedding"],
                {
                    "input_ids": input_ids,
                    "attention_mask": attention_mask,
                    "token_type_ids": token_type_ids,
                },
            )
            return np.asarray(outputs[0], dtype=np.float32)

        import torch

        with torch.inference_mode():
            out = self._torch_model(
                torch.from_numpy(input_ids),
                torch.from_numpy(attention_mask),
                torch.from_numpy(token_type_ids),
            )
            return out.cpu().numpy().astype(np.float32)


def create_default_embedder() -> BaseEmbedder:
    """Prefer real BAAI/bge-small-zh-v1.5 CPU ONNX; gracefully fall back if weights absent."""
    try:
        return BGEOnnxCPUEmbedder()
    except Exception:
        return DeterministicHashEmbedder()
