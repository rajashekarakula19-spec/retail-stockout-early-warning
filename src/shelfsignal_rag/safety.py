from __future__ import annotations

import re


SAFE_LIMITATION = (
    "ShelfSignal is a retrospective backtest. Dollar values are historical estimated loss associated with alerts; "
    "no intervention study measured realized savings. Actionable coverage does not prove inventory was available "
    "or that an intervention would succeed."
)

IMPACT_SUBJECTS = re.compile(r"\b(save|saved|saving|protect(?:ed)?|prevent(?:ed)?|avoid(?:ed)?|impact|caus(?:e|al)|guarantee(?:d)?|production)\b", re.I)
ASSERTIVE_IMPACT = re.compile(r"\b(did|has|will|would|proved?|demonstrat(?:e|ed)|guarantee(?:d)?|resulted in|led to)\b", re.I)


def needs_claim_guard(question: str, answer: str = "") -> bool:
    text = f"{question} {answer}"
    return bool(IMPACT_SUBJECTS.search(text) and (ASSERTIVE_IMPACT.search(text) or re.search(r"\b(revenue|stockouts?|business impact|deployment)\b", text, re.I)))


def guard_answer(question: str, answer: str) -> str:
    if needs_claim_guard(question, answer) and "no intervention study measured realized savings" not in answer.lower():
        return f"{answer.rstrip()}\n\n{SAFE_LIMITATION}"
    return answer.strip()
