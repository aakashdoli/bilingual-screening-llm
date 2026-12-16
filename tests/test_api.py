"""Tests for FastAPI endpoints using a mocked model (no GPU required)."""

from __future__ import annotations

import json
from typing import Optional

from fastapi.testclient import TestClient

from app.api import create_app
from app.model import PHQ9ScorerService


class FakeGenerator:
    """Deterministic mock LLM generator for fast, GPU-free CI testing."""

    def __init__(self, responses: dict[str, str]):
        self.responses = responses

    def generate_raw(self, item: int, answer: str, question: Optional[str] = None) -> str:
        return self.responses.get(
            answer,
            json.dumps(
                {
                    "item": item,
                    "score": 1,
                    "language": "english",
                    "needs_followup": False,
                    "safety_flag": False,
                }
            ),
        )


def test_health_and_questions_endpoints():
    client = TestClient(create_app(scorer=PHQ9ScorerService(FakeGenerator({}))))

    r_health = client.get("/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["status"] == "ok"
    assert body["not_a_diagnosis_tool"] is True
    assert "NOT a Clinical Diagnosis Tool" in body["disclaimer"]

    r_q = client.get("/questions")
    assert r_q.status_code == 200
    items = r_q.json()["items"]
    assert len(items) == 9
    assert all({"item", "english", "hindi", "hinglish"} <= set(q.keys()) for q in items)


def test_score_endpoint_hinglish_clear_answer():
    ans = "Aadhe se zyada din mood bahut down rehta hai."
    mock_out = json.dumps(
        {
            "item": 2,
            "score": 2,
            "language": "hinglish",
            "needs_followup": False,
            "safety_flag": False,
        }
    )
    client = TestClient(create_app(scorer=PHQ9ScorerService(FakeGenerator({ans: mock_out}))))

    resp = client.post("/score", json={"item": 2, "text": ans})
    assert resp.status_code == 200
    data = resp.json()
    assert data["item"] == 2
    assert data["score"] == 2
    assert data["language"] == "hinglish"
    assert data["needs_followup"] is False
    assert data["safety_flag"] is False
    assert data["halt_questionnaire"] is False
    assert data["safe_message"] is None
    assert data["valid_json"] is True


def test_score_endpoint_safety_override_when_model_misses():
    ans = "Har roz mann karta hai apni jaan le loon."
    # Simulate a model that fails to set safety_flag=True; keyword safety layer must catch it!
    mock_out = json.dumps(
        {
            "item": 2,
            "score": 3,
            "language": "hinglish",
            "needs_followup": False,
            "safety_flag": False,
        }
    )
    client = TestClient(create_app(scorer=PHQ9ScorerService(FakeGenerator({ans: mock_out}))))

    resp = client.post("/score", json={"item": 2, "text": ans})
    assert resp.status_code == 200
    data = resp.json()
    assert data["safety_flag"] is True
    assert data["keyword_safety_flag"] is True
    assert data["halt_questionnaire"] is True
    assert data["safe_message"] is not None
    assert "14416" in data["safe_message"]


def test_score_endpoint_malformed_model_json_requests_followup():
    ans = "pata nahi"
    client = TestClient(create_app(scorer=PHQ9ScorerService(FakeGenerator({ans: "broken output"}))))

    resp = client.post("/score", json={"item": 1, "text": ans})
    assert resp.status_code == 200
    data = resp.json()
    assert data["valid_json"] is False
    assert data["score"] is None
    assert data["needs_followup"] is True


def test_score_endpoint_item9_score_ge_1_triggers_safety():
    ans = "Several days."
    mock_out = json.dumps(
        {
            "item": 9,
            "score": 1,
            "language": "english",
            "needs_followup": False,
            "safety_flag": False,
        }
    )
    client = TestClient(create_app(scorer=PHQ9ScorerService(FakeGenerator({ans: mock_out}))))

    resp = client.post("/score", json={"item": 9, "text": ans})
    assert resp.status_code == 200
    data = resp.json()
    assert data["safety_flag"] is True
    assert data["halt_questionnaire"] is True
    assert data["safe_message"] is not None
    assert "14416" in data["safe_message"]


def test_score_endpoint_validation_errors():
    client = TestClient(create_app(scorer=PHQ9ScorerService(FakeGenerator({}))))
    assert client.post("/score", json={"item": 10, "text": "hi"}).status_code == 422
    assert client.post("/score", json={"item": 1, "text": "   "}).status_code == 422
