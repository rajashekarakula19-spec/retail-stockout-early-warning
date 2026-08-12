from shelfsignal_rag.safety import SAFE_LIMITATION, guard_answer


def test_revenue_savings_claim_is_guarded():
    answer = guard_answer("How much revenue did it save?", "It saved $1 million.")
    assert SAFE_LIMITATION in answer


def test_prevention_claim_is_guarded_semantically():
    answer = guard_answer("Did alerts cause fewer stockouts?", "Yes, deployment prevented them.")
    assert "retrospective backtest" in answer
