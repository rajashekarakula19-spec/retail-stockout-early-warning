from __future__ import annotations

import json
from datetime import datetime, timezone

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

from .config import RAGConfig
from .ingest import ingest_sources, source_hashes


def build_index(cfg: RAGConfig | None = None) -> dict:
    cfg = cfg or RAGConfig()
    chunks = ingest_sources(cfg)
    if not chunks:
        raise RuntimeError("No configured RAG sources were found.")
    try:
        model = SentenceTransformer(cfg.embedding_model, local_files_only=True)
    except OSError:
        # The explicit build command is the only path allowed to download a model.
        model = SentenceTransformer(cfg.embedding_model)
    texts = [f"{chunk.heading}\n{chunk.text}" for chunk in chunks]
    vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    vectors = np.asarray(vectors, dtype="float32")
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    target = cfg.resolved_index_dir
    target.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(target / "index.faiss"))
    (target / "chunks.json").write_text(json.dumps([c.to_dict() for c in chunks], indent=2), encoding="utf-8")
    manifest = {
        "index_version": cfg.index_version,
        "embedding_model": cfg.embedding_model,
        "sources": list(source_hashes(cfg)),
        "source_hashes": source_hashes(cfg),
        "chunk_settings": {"max_chars": cfg.chunk_chars, "overlap_chars": cfg.overlap_chars, "strategy": "heading-aware-overlap"},
        "chunk_count": len(chunks),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def index_status(cfg: RAGConfig | None = None) -> dict:
    cfg = cfg or RAGConfig()
    manifest_path = cfg.resolved_index_dir / "manifest.json"
    required = [manifest_path, cfg.resolved_index_dir / "chunks.json", cfg.resolved_index_dir / "index.faiss"]
    if not all(path.exists() for path in required):
        return {"ready": False, "stale": True, "reason": "index files are missing"}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    stale = manifest.get("source_hashes") != source_hashes(cfg) or manifest.get("index_version") != cfg.index_version
    return {"ready": True, "stale": stale, "reason": "source files changed" if stale else None, "manifest": manifest}
