"""Heuristic AI reply quality checks."""

from app.services.quality import evaluate_ai_reply


def test_quality_grounded_reply_ok():
    q = evaluate_ai_reply(
        reply="Our Hyaluronic Acid Serum is Rs. 3,250 — happy to help you choose.",
        classification="product_inquiry",
        confidence=0.9,
        knowledge_used=[{"title": "Serum", "content": "Price Rs 3250 hyaluronic"}],
        should_escalate=False,
    )
    assert q["ok"] is True
    assert q["score"] >= 0.55
    assert not q["flags"]


def test_quality_flags_price_without_knowledge():
    q = evaluate_ai_reply(
        reply="That product costs Rs 9999 today only!",
        classification="product_inquiry",
        confidence=0.9,
        knowledge_used=[{"title": "About", "content": "We sell skincare"}],
        should_escalate=False,
    )
    assert "price_without_knowledge" in q["flags"]
    assert q["ok"] is False


def test_quality_escalation_path_ok():
    q = evaluate_ai_reply(
        reply=None,
        classification="complaint",
        confidence=0.2,
        knowledge_used=[],
        should_escalate=True,
    )
    assert q["ok"] is True
    assert "intentional_escalate" in q["flags"]
