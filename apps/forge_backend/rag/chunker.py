"""Structure-preserving Markdown & table chunker for GDD knowledge base."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

DocStatus = Literal["ACTIVE", "DEPRECATED"]


@dataclass(frozen=True)
class GDDChunk:
    chunk_id: str
    tenant_id: str
    doc_code: str
    doc_version: str
    status: DocStatus
    module_scope: str
    heading_path: str
    text: str
    content_sha256: str


_META_DOC_RE = re.compile(r"文档编号[：:]\s*([A-Za-z0-9_\-]+)")
_META_MOD_RE = re.compile(r"模块域[：:]\s*([A-Za-z0-9_\-]+)")


def parse_gdd_markdown(
    *,
    path: Path,
    tenant_id: str = "copper_studio",
    doc_version: str = "v1.2",
    status: DocStatus = "ACTIVE",
    default_module_scope: str = "GENERAL",
) -> list[GDDChunk]:
    """Split a Markdown GDD document by H2/H3 sections while keeping tables intact."""
    raw_text = path.read_text(encoding="utf-8")
    doc_match = _META_DOC_RE.search(raw_text)
    mod_match = _META_MOD_RE.search(raw_text)

    doc_code = doc_match.group(1) if doc_match else path.stem.upper()
    module_scope = mod_match.group(1).upper() if mod_match else default_module_scope.upper()

    lines = raw_text.splitlines()
    doc_title = path.stem
    current_h2 = "概览"
    buffer: list[str] = []
    sections: list[tuple[str, str]] = []

    def flush() -> None:
        body = "\n".join(buffer).strip()
        if body and len(body) >= 16:
            heading = f"{doc_title} > {current_h2}"
            sections.append((heading, body))
        buffer.clear()

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("# ") and not stripped.startswith("## "):
            doc_title = stripped.lstrip("# ").strip()
            continue
        if stripped.startswith("## "):
            flush()
            current_h2 = stripped.lstrip("# ").strip()
            buffer.append(stripped)
            continue
        buffer.append(line)
    flush()

    chunks: list[GDDChunk] = []
    for idx, (heading, body) in enumerate(sections):
        full_text = f"[{doc_code} | {doc_version} | {status}] {heading}\n{body}"
        digest = hashlib.sha256(full_text.encode("utf-8")).hexdigest()
        chunks.append(
            GDDChunk(
                chunk_id=f"{doc_code}::{doc_version}::{idx}",
                tenant_id=tenant_id,
                doc_code=doc_code,
                doc_version=doc_version,
                status=status,
                module_scope=module_scope,
                heading_path=heading,
                text=full_text,
                content_sha256=digest,
            )
        )
    return chunks


def load_gdd_directory(
    docs_root: str | Path,
    *,
    tenant_id: str = "copper_studio",
) -> list[GDDChunk]:
    """Load both v1.0_deprecated and v1.2_active Markdown files with strict version metadata."""
    root = Path(docs_root)
    chunks: list[GDDChunk] = []

    dep_dir = root / "v1.0_deprecated"
    if dep_dir.exists():
        for md in sorted(dep_dir.glob("*.md")):
            chunks.extend(
                parse_gdd_markdown(
                    path=md,
                    tenant_id=tenant_id,
                    doc_version="v1.0",
                    status="DEPRECATED",
                    default_module_scope="RELICS",
                )
            )

    act_dir = root / "v1.2_active"
    if act_dir.exists():
        for md in sorted(act_dir.glob("*.md")):
            chunks.extend(
                parse_gdd_markdown(
                    path=md,
                    tenant_id=tenant_id,
                    doc_version="v1.2",
                    status="ACTIVE",
                    default_module_scope="GENERAL",
                )
            )
    return chunks
