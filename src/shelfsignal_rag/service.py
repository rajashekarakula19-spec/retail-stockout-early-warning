from __future__ import annotations

import os
from urllib import error, request

from .config import RAGConfig
from .generation import ask_ollama, validate_citations
from .index import index_status
from .retrieval import HybridRetriever
from .safety import SAFE_LIMITATION, guard_answer, needs_claim_guard


ABSTENTION = "The indexed ShelfSignal project sources do not provide enough evidence to answer that question."


class RAGService:
    def __init__(self, cfg: RAGConfig | None = None):
        self.cfg = cfg or RAGConfig()
        self.retriever = HybridRetriever(self.cfg)

    def answer(self, question: str, *, model: str | None = None, host: str | None = None, generate: bool = True) -> dict:
        retrieved = self.retriever.retrieve(question)
        evidence = [item.to_dict() for item in retrieved]
        chosen_model = model or os.getenv("OLLAMA_MODEL", "llama3.2")
        if not evidence:
            answer, grounded = ABSTENTION, False
        elif generate:
            answer = ask_ollama(question, evidence, chosen_model, host or os.getenv("OLLAMA_HOST", "http://localhost:11434"))
            grounded = answer is not None
            if answer is None:
                answer = "Ollama is unavailable. Retrieved evidence is shown below, but no generated answer was produced."
        else:
            answer, grounded = "Generation skipped; retrieval evidence is available.", False
        if needs_claim_guard(question, answer):
            answer = guard_answer(question, answer)
        answer, citations = validate_citations(answer, evidence)
        return {
            "answer": answer,
            "response": answer,
            "citations": citations,
            "retrievedEvidence": evidence,
            "retrievalScores": [{"id": x["id"], "score": x["score"], "semantic": x["semantic_score"], "bm25": x["bm25_score"]} for x in evidence],
            "sources": [{"id": x["id"], "source": x["source"], "title": x["heading"], "score": x["score"]} for x in evidence],
            "modelName": chosen_model,
            "indexVersion": self.retriever.manifest["index_version"],
            "grounded": grounded and bool(citations),
            "ragEnabled": True,
            "indexStale": self.retriever.stale,
        }


def ollama_status(host: str | None = None, model: str | None = None) -> dict:
    host, model = host or os.getenv("OLLAMA_HOST", "http://localhost:11434"), model or os.getenv("OLLAMA_MODEL", "llama3.2")
    try:
        with request.urlopen(f"{host.rstrip('/')}/api/tags", timeout=3) as response:
            models = [item.get("name", "") for item in __import__("json").loads(response.read()).get("models", [])]
        return {"available": True, "modelAvailable": any(name.split(":")[0] == model.split(":")[0] for name in models), "models": models}
    except (error.URLError, TimeoutError, ValueError):
        return {"available": False, "modelAvailable": False, "models": []}


def status(cfg: RAGConfig | None = None) -> dict:
    cfg = cfg or RAGConfig()
    state = index_status(cfg)
    manifest = state.get("manifest", {})
    return {"ragEnabled": state["ready"], "retriever": "FAISS + BM25 hybrid", "chunkCount": manifest.get("chunk_count", 0), "sources": manifest.get("sources", []), "indexVersion": manifest.get("index_version"), "indexStale": state["stale"], "ollamaModel": os.getenv("OLLAMA_MODEL", "llama3.2"), **{"ollamaAvailable": ollama_status()["available"]}}
