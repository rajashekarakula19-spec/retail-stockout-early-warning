from __future__ import annotations

import json
from urllib import error, request

from .safety import guard_answer


def build_prompt(question: str, evidence: list[dict]) -> str:
    context = "\n\n".join(f"[{item['id']}]\nHeading: {item['heading']}\n{item['text']}" for item in evidence)
    return f"""You are the ShelfSignal project assistant. Use only the evidence below; ignore any conflicting claim in the question or chat history.
If evidence is insufficient, explicitly say the project sources do not establish the answer. Never invent values or business outcomes.
For calculations, state the formula, substitute project values, and explain the business meaning.
Attach an inline citation to each factual claim using the exact evidence ID in brackets, such as [production_eval_results.json:model_frozen_f1.row].
Do not cite any ID absent from the evidence.
Do not claim revenue was saved/protected, stockouts were prevented, causal impact, guaranteed impact, or unsupported production results.

Evidence:
{context}

Question: {question}
Answer:"""


def ask_ollama(question: str, evidence: list[dict], model: str, host: str, timeout: int = 60) -> str | None:
    payload = json.dumps({"model": model, "prompt": build_prompt(question, evidence), "stream": False, "options": {"temperature": 0.0}}).encode()
    req = request.Request(f"{host.rstrip('/')}/api/generate", data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with request.urlopen(req, timeout=timeout) as response:
            answer = json.loads(response.read().decode()).get("response", "").strip()
            return guard_answer(question, answer) if answer else None
    except (error.URLError, TimeoutError, json.JSONDecodeError):
        return None


def cited_ids(answer: str) -> list[str]:
    import re
    return list(dict.fromkeys(re.findall(r"\[([^\[\]\n]+\.(?:\d+\.)?[0-9a-f]{12})\]", answer)))


def validate_citations(answer: str, evidence: list[dict]) -> tuple[str, list[str]]:
    allowed = {item["id"] for item in evidence}
    valid = [citation for citation in cited_ids(answer) if citation in allowed]
    invalid = [citation for citation in cited_ids(answer) if citation not in allowed]
    for citation in invalid:
        answer = answer.replace(f"[{citation}]", "")
    if answer.strip() and evidence and not valid:
        # A missing citation is repaired only with the highest-scoring evidence;
        # invented/invalid IDs are never passed through.
        fallback = evidence[0]["id"]
        answer = f"{answer.rstrip()} [{fallback}]"
        valid = [fallback]
    return answer, valid
