"""Improvement assistant: section splitting, grounding checks, keyword verification,
and the self-correction loop (with the LLM mocked out, so no Ollama needed)."""
import json
from pathlib import Path

import pytest

from backend import improve, llm

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
JD = (SAMPLES / "job.txt").read_text()
STRONG = (SAMPLES / "resume_strong.txt").read_text()


# --- split_sections -----------------------------------------------------------

def test_split_sections_with_inline_and_block_headings():
    sections = improve.split_sections(STRONG)
    assert list(sections) == ["Top of resume", "Skills", "Projects", "Experience"]
    assert sections["Skills"].startswith("Python, SQL")
    assert "Campus Events API" in sections["Projects"]
    assert "Jane Doe" in sections["Top of resume"]


def test_split_sections_uppercase_and_markdown_headings():
    text = "PROFESSIONAL SUMMARY\nBackend dev\n## Work Experience\n- Did things"
    assert improve.split_sections(text) == {"Summary": "Backend dev", "Experience": "- Did things"}


def test_split_sections_no_headings_returns_whole_resume():
    text = "alex\npython, java\nmade a website"
    assert improve.split_sections(text) == {improve.WHOLE_RESUME: text}


def test_sentence_starting_with_heading_word_is_not_a_heading():
    sections = improve.split_sections("Skills: Python\nExperience with Flask is a plus")
    assert list(sections) == ["Skills"]


def test_repeated_heading_gets_suffix():
    sections = improve.split_sections("Projects:\n- A\nSkills: Python\nProjects:\n- B")
    assert sections["Projects"] == "- A" and sections["Projects (2)"] == "- B"


# --- check_grounding ----------------------------------------------------------

def test_grounded_rewrite_has_no_issues():
    text = "- Built a Flask REST API backed by PostgreSQL and containerized it with Docker"
    assert improve.check_grounding(text, STRONG, JD) == []


def test_skill_from_job_description_is_flagged():
    issues = improve.check_grounding("- Deployed the API to AWS", STRONG, JD)
    assert [(i["type"], i["item"]) for i in issues] == [("skill", "AWS")]
    assert "job description" in issues[0]["detail"]


def test_invented_number_is_flagged_but_placeholder_is_not():
    issues = improve.check_grounding("- Cut latency by 40% for [X] users", STRONG, JD)
    assert [(i["type"], i["item"]) for i in issues] == [("number", "40")]


def test_number_written_as_word_in_resume_counts():
    # resume says "a team of 5"; "5" in the rewrite is fine, and so is a spelled-out source
    assert improve.check_grounding("- Worked with 5 engineers", STRONG, JD) == []
    assert improve.check_grounding("- Led 6 people", "Led a team of six", JD) == []


def test_hedged_skill_is_flagged_with_its_own_type():
    resume = "Skills: Python\nPlanning to learn Docker."
    issues = improve.check_grounding("- Python and Docker developer", resume, JD)
    assert [(i["type"], i["item"]) for i in issues] == [("hedged_skill", "Docker")]


# --- quote_in_text / verify_keywords -----------------------------------------

def test_quote_matching_tolerates_case_and_punctuation():
    assert improve.quote_in_text("built a rest api in flask", STRONG)
    assert not improve.quote_in_text("deployed microservices on kubernetes", STRONG)


def test_verify_keywords():
    suggestions = [
        {"keyword": "Git", "evidence": "using Git pull requests"},
        {"keyword": "AWS", "evidence": "containerized with Docker"},          # unsupported skill
        {"keyword": "collaboration", "evidence": "collaborating with a team"},  # non-skill, quote ok
        {"keyword": "leadership", "evidence": "led the engineering org"},      # quote not in resume
        {"keyword": "git", "evidence": "Git"},                                 # duplicate
        {"keyword": "SQL", "evidence": ""},                                     # known skill, supported
    ]
    accepted, rejected = improve.verify_keywords(suggestions, STRONG)
    assert [k["keyword"] for k in accepted] == ["Git", "collaboration", "SQL"]
    assert {k["keyword"]: k["reason"] for k in rejected} == {
        "AWS": "The resume shows no evidence of AWS.",
        "leadership": "The quoted evidence could not be found in the resume.",
    }


def test_keyword_report():
    resume = "Skills: Python, MySQL\nPlanning to learn Docker"
    report = improve.keyword_report(resume, JD)
    assert "Python" in report["present"]
    assert {"keyword": "SQL", "because": "MySQL"} in report["add_explicitly"]
    assert report["hedged"] == ["Docker"]
    assert "AWS" in report["missing"] and "Docker" not in report["missing"]


# --- improve_section with a fake LLM -----------------------------------------

def _reply(text, keywords=()):
    return json.dumps({
        "improved_text": text,
        "changes": ["Started with an action verb"],
        "keyword_suggestions": [{"keyword": k, "evidence": e} for k, e in keywords],
        "gaps_not_added": ["AWS"],
        "questions_for_candidate": ["How many users?"],
    })


@pytest.fixture
def fake_llm(monkeypatch):
    """Replace llm.chat with a queue of canned replies; records the prompts sent."""
    calls = []

    def install(*replies):
        queue = list(replies)

        def chat(prompt, system=None, options=None, json_mode=False, schema=None):
            calls.append(prompt)
            return queue.pop(0)
        monkeypatch.setattr(llm, "chat", chat)
        return calls
    return install


def test_clean_rewrite_needs_one_call(fake_llm):
    calls = fake_llm(_reply("- Built a Flask REST API", [("Flask", "REST API in Flask")]))
    out = improve.improve_section(STRONG, JD, "- Built a REST API in Flask", "Projects")
    assert len(calls) == 1
    assert out["grounding"] == {"passed": True, "issues": [], "first_attempt_issues": [],
                                "attempts": 1, "attribution_warnings": []}
    assert out["keyword_suggestions"][0]["keyword"] == "Flask"
    assert out["section"] == "Projects" and out["original_text"] == "- Built a REST API in Flask"


def test_self_correction_fixes_fabrication(fake_llm):
    calls = fake_llm(_reply("- Deployed a Flask API on AWS serving 10000 users"),
                     _reply("- Built a Flask API serving [number of] users"))
    out = improve.improve_section(STRONG, JD)
    assert len(calls) == 2
    # the retry prompt tells the model exactly what was wrong
    assert "AWS comes from the job description" in calls[1]
    assert 'The number "10000"' in calls[1]
    g = out["grounding"]
    assert g["passed"] and g["attempts"] == 2
    assert {i["item"] for i in g["first_attempt_issues"]} == {"AWS", "10000"}


def test_unfixed_fabrication_is_reported(fake_llm):
    fake_llm(_reply("- Kubernetes expert"), _reply("- Kubernetes expert"))
    out = improve.improve_section(STRONG, JD)
    assert not out["grounding"]["passed"]
    assert out["grounding"]["issues"][0]["item"] == "Kubernetes"


def test_invalid_json_is_retried(fake_llm):
    calls = fake_llm("not json", _reply("- Built a Flask API"))
    out = improve.improve_section(STRONG, JD)
    assert len(calls) == 2 and out["grounding"]["passed"]


def test_gives_up_after_repeated_bad_output(fake_llm):
    fake_llm("nope", "{}", json.dumps({"improved_text": ""}))
    with pytest.raises(llm.LLMError):
        improve.improve_section(STRONG, JD)


def test_sloppy_json_types_are_normalised(fake_llm):
    fake_llm(json.dumps({"improved_text": ["- A", "- B"], "changes": "reworded",
                         "keyword_suggestions": ["Python"], "gaps_not_added": "AWS"}))
    out = improve.improve_section(STRONG, JD)
    assert out["improved_text"] == "- A\n- B"
    assert out["changes"] == [{"original": "", "improved": "", "reason": "reworded"}]
    assert out["gaps_not_added"] == ["AWS"]
    assert out["questions_for_candidate"] == []
    assert out["keyword_suggestions"][0]["keyword"] == "Python"


def test_empty_inputs_rejected():
    with pytest.raises(llm.LLMError):
        improve.improve_section("  ", JD)


def test_structured_output_schema_is_sent(monkeypatch):
    seen = {}

    def chat(prompt, system=None, options=None, json_mode=False, schema=None):
        seen["schema"] = schema
        return _reply("- Built a Flask API")
    monkeypatch.setattr(llm, "chat", chat)
    improve.improve_section(STRONG, JD)
    assert seen["schema"] is improve.IMPROVE_SCHEMA
    assert "improved_text" in seen["schema"]["required"]


def test_retry_asks_only_for_the_fixed_text(monkeypatch):
    schemas = []
    replies = [_reply("- Deployed a Flask API on AWS", [("Flask", "REST API in Flask")]),
               json.dumps({"improved_text": "- Built a Flask API"})]

    def chat(prompt, system=None, options=None, json_mode=False, schema=None):
        schemas.append(schema)
        return replies.pop(0)
    monkeypatch.setattr(llm, "chat", chat)
    out = improve.improve_section(STRONG, JD)
    assert schemas == [improve.IMPROVE_SCHEMA, improve.FIX_SCHEMA]
    assert out["improved_text"] == "- Built a Flask API" and out["grounding"]["passed"]
    # fields the retry did not regenerate are kept from the first answer
    assert out["keyword_suggestions"][0]["keyword"] == "Flask"
    assert out["gaps_not_added"] == ["AWS"]


# --- check_attribution ---------------------------------------------------------

def test_attribution_flags_skill_moved_onto_a_bullet():
    section = "- hackathon 2024 - made a website\n- knows some ML"
    warnings = improve.check_attribution("- Built a website for Hackathon 2024 using Python", section)
    assert [(w["type"], w["item"]) for w in warnings] == [("moved_skill", "Python")]


def test_attribution_allows_rephrasing_and_aliases():
    section = "- Trained a scikit-learn model on movie reviews\n- knows some ML"
    improved = ("- Trained a scikit-learn machine learning model on movie reviews\n"
                "- Has knowledge of machine learning concepts")
    assert improve.check_attribution(improved, section) == []


def test_attribution_allows_merged_bullets():
    section = "- Built a REST API in Flask\n- Containerized the REST API in Flask with Docker"
    improved = "- Built a REST API in Flask and containerized it with Docker"
    assert improve.check_attribution(improved, section) == []


def test_attribution_ignores_placeholders():
    assert improve.check_attribution("- Made a website [using Python?]", "- made a website") == []


def test_improve_section_reports_attribution_but_still_passes(fake_llm):
    fake_llm(_reply("- Trained a scikit-learn model, using data structures"))
    section = "- Sentiment classifier: Trained a scikit-learn model on movie reviews in Python."
    out = improve.improve_section(STRONG, JD, section, "Projects")
    assert out["grounding"]["passed"]          # Data structures IS in the resume...
    assert [w["item"] for w in out["grounding"]["attribution_warnings"]] == ["Data Structures"]


def test_attribution_skipped_for_skills_section(fake_llm):
    fake_llm(_reply("Languages: Python, SQL\nTools: Git, Docker"))
    out = improve.improve_section(STRONG, JD, "Python, SQL, Git, Docker", "Skills")
    assert out["grounding"]["attribution_warnings"] == []


def test_keyword_report_explains_chained_implications():
    report = improve.keyword_report("Developed firmware for an ESP32 sensor", "Experience with hardware")
    assert report["add_explicitly"] == [{"keyword": "Hardware",
                                         "because": "Embedded Systems, Firmware"}]
