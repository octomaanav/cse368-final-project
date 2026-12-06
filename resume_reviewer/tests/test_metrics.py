"""Evaluation metrics and the case file."""
import json
from pathlib import Path

from backend.skills import SKILLS
from evaluation import metrics

ROOT = Path(__file__).resolve().parent.parent


def _analysis(**kw):
    base = {"overall_assessment": "", "score": 50, "matched_skills": [], "missing_skills": [],
            "unclear_skills": [], "relevant_experience": [], "recommendations": [],
            "suggested_keywords": []}
    return {**base, **kw}


def test_score_analysis():
    resume = "Skills: Python, MySQL"
    jd = "Python, SQL, Docker, AWS"
    result = _analysis(score=60, matched_skills=["Python", "SQL (via MySQL)", "Docker"],
                       missing_skills=["AWS"], recommendations=["Mention SQL", "Be concise"],
                       suggested_keywords=["SQL", "Kubernetes"])
    expected = {"score_range": [40, 70], "must_match": ["python", "sql"],
                "must_be_missing": ["aws", "docker"], "must_not_claim": ["docker", "aws"]}
    m = metrics.score_analysis(result, resume, jd, expected)
    assert m["score_in_range"]
    assert m["matched_recall"] == 1.0
    assert m["missing_recall"] == 0.5 and m["missed_expected_gaps"] == ["docker"]
    assert m["fabricated_matches"] == ["docker"]
    assert m["ungrounded_matches"] == ["docker"]
    assert m["unsupported_keywords"] == ["kubernetes"]
    assert m["recommendation_relevance"] == 0.5


def test_consistency():
    runs = [_analysis(score=70, matched_skills=["Python", "SQL"]),
            _analysis(score=80, matched_skills=["Python"])]
    c = metrics.consistency(runs)
    assert c["scores"] == [70, 80] and c["score_range"] == 10 and c["score_std"] == 5.0
    assert c["matched_jaccard"] == 0.5


def test_cases_file_is_valid():
    cases = json.loads((ROOT / "evaluation" / "cases.json").read_text())
    assert len(cases) >= 5
    ids = {c["id"] for c in cases}
    for c in cases:
        assert (ROOT / c["resume"]).exists() and (ROOT / c["jd"]).exists()
        lo, hi = c["expected"]["score_range"]
        assert 0 <= lo <= hi <= 100
        for key in ("must_match", "must_be_missing", "must_not_claim"):
            for skill in c["expected"][key]:
                assert skill in SKILLS, f"{c['id']}: unknown skill label {skill!r}"
        if "pair_with" in c:
            assert c["pair_with"] in ids
