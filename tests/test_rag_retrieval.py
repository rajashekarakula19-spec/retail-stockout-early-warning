import pytest

from shelfsignal_rag.service import RAGService


@pytest.fixture(scope="module")
def service():
    return RAGService()


@pytest.mark.parametrize("question,source", [
    ("How is alert quality calculated?", "docs/rag_calculation_guide.md"),
    ("What threshold was frozen before the 2025 test?", "reports/tables/production_eval_results.json"),
    ("How many warnings arrived early enough to reorder?", "reports/tables/production_eval_results.json"),
])
def test_authoritative_source_retrieved(service, question, source):
    assert source in [item.chunk["source"] for item in service.retriever.retrieve(question)]


def test_unknown_question_abstains(service):
    result = service.answer("What is the measured customer loyalty uplift in Belgium?", generate=False)
    assert not result["retrievedEvidence"] or "Generation skipped" in result["answer"]
