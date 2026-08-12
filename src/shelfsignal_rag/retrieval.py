from __future__ import annotations

import json
import re
from dataclasses import dataclass

import faiss
import numpy as np
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer

from .config import RAGConfig
from .index import index_status


SYNONYMS = {
    "late warning": "actionable coverage lead-time actionability",
    "actionable coverage": "late warning lead-time actionability",
    "alert quality": "precision",
    "precision": "alert quality",
    "missed stockouts": "false negatives missed labels",
    "false negatives": "missed stockouts missed labels",
    "warning time": "lead-time actionability average warning days",
    "lead-time actionability": "warning time actionable coverage",
}


def tokenize(text: str) -> list[str]:
    stop = {"a", "an", "and", "are", "arrived", "as", "at", "be", "by", "did", "do", "does", "enough", "for", "from", "how", "in", "is", "it", "measured", "of", "on", "or", "that", "the", "this", "to", "tell", "us", "versus", "was", "were", "what", "when", "where", "which", "why", "with"}
    return [token for token in re.findall(r"[a-z0-9]+(?:[_-][a-z0-9]+)*", text.lower()) if token not in stop]


def expand_query(query: str) -> str:
    result = query
    lowered = query.lower()
    for phrase, expansion in SYNONYMS.items():
        if phrase in lowered:
            result += " " + expansion
    return result


@dataclass(frozen=True)
class Retrieval:
    chunk: dict
    score: float
    semantic_score: float
    bm25_score: float

    def to_dict(self) -> dict:
        return {**self.chunk, "score": self.score, "semantic_score": self.semantic_score, "bm25_score": self.bm25_score}


class HybridRetriever:
    def __init__(self, cfg: RAGConfig | None = None):
        self.cfg = cfg or RAGConfig()
        status = index_status(self.cfg)
        if not status["ready"]:
            raise RuntimeError("RAG index is missing. Run `python -m shelfsignal_rag.cli build`.")
        self.stale = status["stale"]
        self.manifest = status["manifest"]
        self.chunks = json.loads((self.cfg.resolved_index_dir / "chunks.json").read_text(encoding="utf-8"))
        self.index = faiss.read_index(str(self.cfg.resolved_index_dir / "index.faiss"))
        self.model = SentenceTransformer(self.manifest["embedding_model"], local_files_only=True)
        self.corpus_tokens = [tokenize(f"{c['heading']} {c['text']}") for c in self.chunks]
        self.bm25 = BM25Okapi(self.corpus_tokens)

    def retrieve(self, query: str, limit: int = 5, min_confidence: float = 0.24) -> list[Retrieval]:
        expanded = expand_query(query)
        qvec = np.asarray(self.model.encode([expanded], normalize_embeddings=True), dtype="float32")
        semantic = np.zeros(len(self.chunks), dtype=float)
        scores, indices = self.index.search(qvec, min(max(limit * 8, 40), len(self.chunks)))
        for score, idx in zip(scores[0], indices[0]):
            if idx >= 0:
                semantic[idx] = max(0.0, float(score))
        raw_bm25 = np.asarray(self.bm25.get_scores(tokenize(expanded)), dtype=float)
        bm25 = raw_bm25 / raw_bm25.max() if raw_bm25.size and raw_bm25.max() > 0 else raw_bm25
        candidates: list[Retrieval] = []
        for i, chunk in enumerate(self.chunks):
            authority_bonus = 0.06 * max(0, int(chunk.get("authority", 1)) - 1)
            metric_terms = {"pr-auc", "threshold", "confusion", "confusion-matrix", "warning", "warnings", "reorder", "coverage", "alerts", "precision", "recall", "rows", "events"}
            results_bonus = 0.18 if chunk["source"] == "reports/tables/production_eval_results.json" and set(tokenize(expanded)) & metric_terms else 0.0
            guide_bonus = 0.06 if chunk["source"] == "docs/rag_calculation_guide.md" else 0.0
            combined = 0.58 * semantic[i] + 0.36 * bm25[i] + authority_bonus + results_bonus + guide_bonus
            candidates.append(Retrieval(chunk, float(min(combined, 1.0)), float(semantic[i]), float(bm25[i])))
        candidates.sort(key=lambda item: item.score, reverse=True)
        query_tokens = set(tokenize(expanded))
        original_tokens = set(tokenize(query))
        corpus_vocabulary = set().union(*(set(tokens) for tokens in self.corpus_tokens))
        lexical_coverage = len(query_tokens & corpus_vocabulary) / max(1, len(query_tokens))
        out_of_vocabulary = original_tokens - corpus_vocabulary
        domain_terms = {"actionable", "alert", "coverage", "data", "days", "demand", "event", "false", "inventory", "loss", "model", "precision", "pr-auc", "recall", "revenue", "rule", "stores", "stockout", "stockouts", "test", "threshold", "warning"}
        out_of_domain = not (original_tokens & domain_terms) and len(out_of_vocabulary) >= 2
        safety_query = bool(original_tokens & {"causal", "guarantee", "guaranteed", "prevented", "saved", "savings"})
        if not candidates or candidates[0].score < min_confidence or (not safety_query and (lexical_coverage < 0.34 or out_of_domain)):
            return []
        selected: list[Retrieval] = []
        seen: list[set[str]] = []
        for item in candidates:
            words = set(tokenize(item.chunk["text"]))
            if words and any(len(words & prior) / max(1, len(words | prior)) > 0.88 for prior in seen):
                continue
            selected.append(item)
            seen.append(words)
            if len(selected) >= limit:
                break
        return selected
