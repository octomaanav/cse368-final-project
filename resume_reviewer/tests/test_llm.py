"""Existing backend/llm.py logic that can be tested without Ollama."""
import json

import pytest

from backend import llm


def test_clean_fills_missing_keys_and_clamps_score():
    out = llm._clean({"score": "150", "matched_skills": "Python"})
    assert out["score"] == 100
    assert out["matched_skills"] == ["Python"]
    assert out["missing_skills"] == [] and out["overall_assessment"] == ""


def test_clean_bad_score_becomes_none():
    assert llm._clean({"score": "high"})["score"] is None


def test_strip_thinking():
    assert llm._strip_thinking("<think>hmm</think> {}") == "{}"


def test_analyze_retries_invalid_json(monkeypatch):
    replies = iter(["oops", json.dumps({"score": 42})])
    monkeypatch.setattr(llm, "chat", lambda *a, **k: next(replies))
    assert llm.analyze("resume", "jd")["score"] == 42


def test_analyze_requires_both_inputs():
    with pytest.raises(llm.LLMError):
        llm.analyze("", "jd")
