from __future__ import annotations

from functools import lru_cache

from shelfsignal_rag.service import RAGService


@lru_cache(maxsize=1)
def get_service() -> RAGService:
    return RAGService()


def retrieve(question: str) -> list[dict]:
    return [item.to_dict() for item in get_service().retriever.retrieve(question)]


def build_context(question: str) -> str:
    return "\n\n".join(f"[{item['id']}] {item['heading']}\n{item['text']}" for item in retrieve(question))


def ask_ollama(question: str, model: str = "llama3.2", host: str = "http://localhost:11434") -> dict:
    return get_service().answer(question, model=model, host=host)
