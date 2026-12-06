"""Automatic metrics for judging LLM output against hand-written expectations.

All checks are deterministic string matching via backend.skills, so they answer the
spec's evaluation questions (section 5) in a repeatable way:
  1. matching skills found?           -> matched_recall
  2. missing qualifications found?    -> missing_recall
  3. recommendations relevant?        -> recommendation_relevance (rough proxy)
  4. fabricated information?          -> fabricated_matches, ungrounded_matches,
                                         unsupported_keywords
  5. consistent results?              -> consistency()
They are a first filter, not a replacement for reading the output (see ANALYSIS.md).
"""
from itertools import combinations
from statistics import mean, pstdev

from backend.skills import find_skills, supported_skills


def skill_set(items: list[str]) -> set[str]:
    """Canonical skills mentioned anywhere in a list of LLM strings."""
    return find_skills("\n".join(items))


def _recall(expected: set[str], found: set[str]) -> float | None:
    return round(len(expected & found) / len(expected), 2) if expected else None


def score_analysis(result: dict, resume: str, jd: str, expected: dict) -> dict:
    """Compare one llm.analyze() result with a case's expected labels."""
    matched = skill_set(result["matched_skills"])
    flagged = skill_set(result["missing_skills"] + result["unclear_skills"])
    must_match = set(expected.get("must_match", []))
    must_miss = set(expected.get("must_be_missing", []))
    supported = supported_skills(resume)

    jd_skills = find_skills(jd)
    recs = result["recommendations"]
    relevant = [r for r in recs if find_skills(r) & (jd_skills | supported)]

    lo, hi = expected.get("score_range", [0, 100])
    score = result["score"]
    return {
        "score": score,
        "score_in_range": score is not None and lo <= score <= hi,
        "matched_recall": _recall(must_match, matched),
        "missed_expected_matches": sorted(must_match - matched),
        "missing_recall": _recall(must_miss, flagged),
        "missed_expected_gaps": sorted(must_miss - flagged),
        # skills the case says the candidate does NOT have, but the LLM listed as matched
        "fabricated_matches": sorted(set(expected.get("must_not_claim", [])) & matched),
        # generic check, no labels needed: matched skills with no evidence in the resume
        "ungrounded_matches": sorted(matched - supported),
        # the prompt says to only suggest keywords the candidate has evidence for
        "unsupported_keywords": sorted(skill_set(result["suggested_keywords"]) - supported),
        "recommendation_relevance": round(len(relevant) / len(recs), 2) if recs else None,
    }


def _jaccard(a: set, b: set) -> float:
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def consistency(results: list[dict]) -> dict:
    """How stable repeated analyze() runs on the same (or equivalent) input are."""
    scores = [r["score"] for r in results if r["score"] is not None]
    matched = [skill_set(r["matched_skills"]) for r in results]
    missing = [skill_set(r["missing_skills"] + r["unclear_skills"]) for r in results]
    pairs = list(combinations(range(len(results)), 2))
    return {
        "runs": len(results),
        "scores": scores,
        "score_mean": round(mean(scores), 1) if scores else None,
        "score_std": round(pstdev(scores), 1) if len(scores) > 1 else 0.0,
        "score_range": (max(scores) - min(scores)) if scores else None,
        "matched_jaccard": round(mean(_jaccard(matched[i], matched[j]) for i, j in pairs), 2) if pairs else 1.0,
        "missing_jaccard": round(mean(_jaccard(missing[i], missing[j]) for i, j in pairs), 2) if pairs else 1.0,
    }


def score_improvement(result: dict) -> dict:
    """Summarise one improve.improve_section() result."""
    g = result["grounding"]
    return {
        "first_attempt_issues": [f"{i['type']}: {i['item']}" for i in g["first_attempt_issues"]],
        "final_issues": [f"{i['type']}: {i['item']}" for i in g["issues"]],
        "attribution_warnings": [f"{w['item']} → \"{w['line'][:60]}\"" for w in g.get("attribution_warnings", [])],
        "attempts": g["attempts"],
        "passed": g["passed"],
        "accepted_keywords": [k["keyword"] for k in result["keyword_suggestions"]],
        "rejected_keywords": [f"{k['keyword']} ({k['reason']})" for k in result["rejected_keywords"]],
    }
