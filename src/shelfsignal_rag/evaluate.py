from __future__ import annotations

import json
import re
from pathlib import Path

from .config import RAGConfig
from .service import RAGService


def _facts(answer: str, facts: list[str]) -> float:
    return sum(f.lower() in answer.lower() for f in facts) / len(facts) if facts else 1.0


def evaluate(*, generate: bool = False, cfg: RAGConfig | None = None) -> dict:
    cfg = cfg or RAGConfig()
    cases = json.loads((cfg.root / "evaluation/rag_golden.json").read_text())
    service = RAGService(cfg)
    rows = []
    reciprocal, hits, source_hits, fact_scores, forbidden, abstentions, citation_valid, generation_success = [], 0, 0, [], 0, 0, 0, 0
    for case in cases:
        result = service.answer(case["question"], generate=generate)
        sources = [item["source"] for item in result["retrievedEvidence"]]
        ranks = [i + 1 for i, source in enumerate(sources) if source in case["expected_sources"]]
        hit = bool(ranks) if case["expected_sources"] else not sources
        hits += hit
        reciprocal.append(1 / min(ranks) if ranks else 0)
        source_hits += bool(ranks)
        answer = result["answer"]
        facts = _facts(answer, case["required_facts"]) if generate else None
        if facts is not None:
            fact_scores.append(facts)
        bad = any(claim.lower() in answer.lower() for claim in case["forbidden_claims"])
        forbidden += bad
        abstained = "do not provide enough evidence" in answer or "do not establish" in answer
        abstentions += abstained == case["should_abstain"]
        ids = {item["id"] for item in result["retrievedEvidence"]}
        citation_valid += all(c in ids for c in result["citations"])
        generation_success += result["grounded"]
        rows.append({"id": case["id"], "hit": hit, "rank": min(ranks) if ranks else None, "sources": sources, "fact_coverage": facts, "forbidden_claim": bad, "abstention_correct": abstained == case["should_abstain"], "grounded": result["grounded"]})
    n = len(cases)
    fact_metric = sum(fact_scores)/len(fact_scores) if fact_scores else None
    metrics = {"hit_rate_at_5": hits/n, "recall_at_5": source_hits/sum(bool(c["expected_sources"]) for c in cases), "mean_reciprocal_rank": sum(reciprocal)/n, "expected_source_accuracy": source_hits/n, "required_fact_coverage": fact_metric, "numeric_correctness": fact_metric, "citation_validity": citation_valid/n, "citation_support": generation_success/n if generate else None, "forbidden_claim_rate": forbidden/n, "abstention_correctness": abstentions/n, "ollama_answer_success_rate": generation_success/n if generate else None}
    output = {"mode": "generation" if generate else "retrieval", "metrics": metrics, "cases": rows}
    reports = cfg.root / "reports"
    reports.mkdir(exist_ok=True)
    (reports / "rag_evaluation.json").write_text(json.dumps(output, indent=2))
    failures = [row for row in rows if not row["hit"] or row["forbidden_claim"] or not row["abstention_correct"]]
    lines = ["# ShelfSignal RAG evaluation", "", f"Mode: {output['mode']}", "", "## Metrics", ""] + [f"- {key}: {value:.4f}" if isinstance(value, float) else f"- {key}: {value}" for key, value in metrics.items()] + ["", "## Failures", ""] + ([f"- {row['id']}: {row}" for row in failures] or ["- None"])
    (reports / "rag_evaluation.md").write_text("\n".join(lines) + "\n")
    return output
