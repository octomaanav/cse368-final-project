import json
import re
from difflib import SequenceMatcher

from . import llm
from .skills import (canonicalize, display, find_skills, hedged_skills, supported_skills,
                     with_implications)

# ---------------------------------------------------------------------------
# Section splitting
# ---------------------------------------------------------------------------

SECTION_ALIASES = {
    "Summary": ["summary", "professional summary", "objective", "profile", "about me", "about"],
    "Skills": ["skills", "technical skills", "core skills", "skills & tools", "skills and tools"],
    "Experience": ["experience", "work experience", "professional experience", "employment",
                   "work history"],
    "Projects": ["projects", "personal projects", "academic projects", "selected projects"],
    "Education": ["education"],
    "Certifications": ["certifications", "certificates", "licenses"],
    "Activities": ["interests", "activities", "leadership", "awards", "volunteering",
                   "volunteer experience"],
}
_ALIAS_TO_SECTION = {a: name for name, aliases in SECTION_ALIASES.items() for a in aliases}
_HEADING = re.compile(r"^\s*#*\s*([A-Za-z][A-Za-z &/]{1,40}?)\s*(?::(.*)|$)")

WHOLE_RESUME = "Entire resume"
TOP_OF_RESUME = "Top of resume"


def split_sections(resume: str) -> dict[str, str]:

    sections: dict[str, list[str]] = {}
    current = TOP_OF_RESUME
    found_heading = False
    for line in resume.splitlines():
        m = _HEADING.match(line)
        name = _ALIAS_TO_SECTION.get(m.group(1).strip().lower()) if m else None
        if name:
            found_heading = True
            current, n = name, 2
            while current in sections:            # repeated heading -> "Projects (2)"
                current, n = f"{name} ({n})", n + 1
            sections[current] = []
            inline = (m.group(2) or "").strip()
            if inline:
                sections[current].append(inline)
        else:
            sections.setdefault(current, []).append(line)

    if not found_heading:
        return {WHOLE_RESUME: resume.strip()}
    result = {k: "\n".join(v).strip() for k, v in sections.items()}
    return {k: v for k, v in result.items() if v}


# ---------------------------------------------------------------------------
# Deterministic checks (no LLM involved)
# ---------------------------------------------------------------------------

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_NUMBER_WORDS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
_PLACEHOLDER = re.compile(r"\[[^\]]*\]")


def find_numbers(text: str, include_words: bool = False) -> set[str]:
    """Numbers in text ("1,200" -> "1200"). include_words also maps "five" -> "5"."""
    nums = {n.replace(",", "") for n in _NUMBER.findall(text)}
    if include_words:
        for word, digit in _NUMBER_WORDS.items():
            if re.search(rf"\b{word}\b", text, re.IGNORECASE):
                nums.add(digit)
    return nums


def check_grounding(improved_text: str, resume: str, jd: str) -> list[dict]:
    """Return a list of claims in improved_text that the resume does not support.

    Each issue is {"type", "item", "detail"}. Text inside [square brackets] is a
    placeholder for the candidate to fill in, so it is ignored.
    """
    text = _PLACEHOLDER.sub(" ", improved_text)
    issues = []

    for num in sorted(find_numbers(text) - find_numbers(resume, include_words=True)):
        issues.append({"type": "number", "item": num,
                       "detail": f'The number "{num}" does not appear in the resume.'})

    supported = supported_skills(resume)
    hedged = hedged_skills(resume)
    jd_skills = find_skills(jd)
    for skill in sorted(find_skills(text) - supported):
        name = display(skill)
        if skill in hedged:
            detail = (f"The resume only mentions {name} as something the candidate is "
                      "learning, planning to learn, or unsure about.")
            kind = "hedged_skill"
        elif skill in jd_skills:
            detail = f"{name} comes from the job description; the resume shows no evidence of it."
            kind = "skill"
        else:
            detail = f"{name} does not appear in the resume."
            kind = "skill"
        issues.append({"type": kind, "item": name, "detail": detail})
    return issues


def _normalize(s: str) -> str:
    s = re.sub(r"[^\w%+#./ ]", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def quote_in_text(quote: str, text: str, threshold: float = 0.85) -> bool:
    """True if quote appears in text, ignoring case/punctuation and allowing small
    differences (the longest exact overlap must cover `threshold` of the quote)."""
    q, t = _normalize(quote), _normalize(text)
    if not q:
        return False
    if q in t:
        return True
    m = SequenceMatcher(None, t, q, autojunk=False).find_longest_match(0, len(t), 0, len(q))
    return m.size / len(q) >= threshold


def verify_keywords(suggestions: list[dict], resume: str) -> tuple[list[dict], list[dict]]:
    """Split LLM keyword suggestions into (accepted, rejected).

    A keyword is rejected if it names a skill the resume has no evidence for, or if it
    names no known skill and its evidence quote cannot be found in the resume.
    """
    supported = supported_skills(resume)
    accepted, rejected, seen = [], [], set()
    for s in suggestions:
        kw, evidence = s["keyword"], s["evidence"]
        if not kw or kw.lower() in seen:
            continue
        seen.add(kw.lower())
        kw_skills = find_skills(kw)
        unsupported = kw_skills - supported
        evidence_ok = bool(evidence) and quote_in_text(evidence, resume)

        if unsupported:
            reason = "The resume shows no evidence of " + ", ".join(display(x) for x in sorted(unsupported)) + "."
        elif evidence_ok or kw_skills:
            accepted.append({"keyword": kw, "evidence": evidence, "evidence_found": evidence_ok})
            continue
        elif evidence:
            reason = "The quoted evidence could not be found in the resume."
        else:
            reason = "No evidence from the resume was given."
        rejected.append({"keyword": kw, "evidence": evidence, "reason": reason})
    return accepted, rejected


def _similarity(a: str, b: str) -> float:
    a, b = _normalize(canonicalize(a)), _normalize(canonicalize(b))
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def check_attribution(improved_text: str, section_text: str, merge_threshold: float = 0.5) -> list[dict]:
    """Find skills the rewrite attaches to a line that did not mention them before.

    check_grounding() compares against the WHOLE resume, so it misses a common failure:
    the model moves a skill from the Skills section into a project bullet that never
    used it ("made a website" -> "built a website using Python"). Here each rewritten
    line is matched to the most similar original line(s) and compared with only those.
    Original lines at least `merge_threshold` similar also count, since the model may
    merge two bullets. Returns warnings ({"type", "item", "line", "detail"}).
    """
    originals = [ln for ln in section_text.splitlines() if ln.strip()]
    warnings = []
    for line in improved_text.splitlines():
        line = _PLACEHOLDER.sub(" ", line).strip()
        if not line or not originals:
            continue
        scored = sorted(((_similarity(line, o), o) for o in originals), reverse=True)
        best = scored[0][1]
        sources = [best] + [o for r, o in scored[1:] if r >= merge_threshold]
        allowed = with_implications(find_skills("\n".join(sources)))
        for skill in sorted(find_skills(line) - allowed):
            warnings.append({
                "type": "moved_skill", "item": display(skill), "line": line,
                "detail": (f'"{line}" now mentions {display(skill)}, but the original line '
                           f'("{best.strip()}") did not. {display(skill)} appears elsewhere in '
                           f"the resume; make sure it was really used here."),
            })
    return warnings


def keyword_report(resume: str, jd: str) -> dict:
    """Compare known skills in the job description with the resume (no LLM).

    Returns lists of display names:
      present          - the resume already uses the job's term
      add_explicitly   - [{"keyword", "because"}]: resume shows evidence but not the exact
                         term (e.g. MySQL -> SQL), so adding the term is truthful
      hedged           - resume only says the candidate is learning / unsure
      missing          - no evidence; do NOT add these to the resume
    """
    jd_skills = find_skills(jd)
    hedged = hedged_skills(resume)
    direct = find_skills(resume) - hedged
    supported = supported_skills(resume)

    add_explicitly = []
    for skill in sorted((jd_skills & supported) - direct):
        sources = sorted(s for s in direct if skill in with_implications({s}))
        add_explicitly.append({"keyword": display(skill),
                               "because": ", ".join(display(s) for s in sources)})
    return {
        "present": [display(s) for s in sorted(jd_skills & direct)],
        "add_explicitly": add_explicitly,
        "hedged": [display(s) for s in sorted((jd_skills & hedged) - supported)],
        "missing": [display(s) for s in sorted(jd_skills - supported - hedged)],
    }


# ---------------------------------------------------------------------------
# LLM rewrite
# ---------------------------------------------------------------------------

IMPROVE_SYSTEM_PROMPT = """You are a careful resume editor. You help a candidate rewrite ONE section of their resume so it better targets a job description, WITHOUT inventing anything.

The user message contains the full resume inside <resume> tags (for context), the section to improve inside <section> tags, the job description inside <job_description> tags, and the candidate's request inside <request> tags.

Truthfulness rules (most important):
1. Every fact in your rewrite must come from the resume. You may rephrase, reorder, merge, split, tighten, and use stronger action verbs.
2. Never add a skill, tool, programming language, framework, employer, job title, degree, certification, date, team size, or number that is not in the resume.
3. You may use the job description's wording for a skill ONLY when the resume already shows that same skill (for example, the resume says "GitHub" and the job says "Git").
4. If a number or metric would make a bullet stronger but the resume does not give one, write a placeholder in square brackets such as "[X%]" or "[number of users]" and ask the candidate about it in "questions_for_candidate".
5. If the resume says the candidate is only planning to learn something, or is unsure about it, do not present it as a skill they have.
6. If the job asks for something the resume shows no evidence of, do not add it. List it in "gaps_not_added" instead.

Style rules:
- Rewrite only the section given; keep its type (a Skills section stays a skills list).
- Prefer concise bullet points that start with an action verb and say what was built, with what, and why it mattered.
- Follow the candidate's request when it does not conflict with the truthfulness rules.

Respond ONLY with JSON containing these keys:
- "improved_text": the rewritten section as plain text. Use one line per bullet, starting with "- ".
- "changes": list of strings, one short sentence per meaningful edit saying what changed and why. Do not repeat the bullet text.
- "keyword_suggestions": list of objects with keys "keyword" (a term from the job description) and "evidence" (an exact short quote from the resume that proves the candidate has it). Only include keywords you can quote evidence for.
- "gaps_not_added": list of strings. Job requirements with no evidence in the resume.
- "questions_for_candidate": list of strings. Information the candidate could add to make this section stronger truthfully."""

IMPROVE_USER_TEMPLATE = """<resume>
{resume}
</resume>

<section name="{section_name}">
{section}
</section>

<job_description>
{jd}
</job_description>

<request>
{request}
</request>"""

DEFAULT_REQUEST = "Improve this section so it better targets the job description."

FIX_TEMPLATE = """

Your previous rewrite of this section was:
<previous_attempt>
{previous}
</previous_attempt>

An automatic check against the resume found claims that the resume does not support:
{problems}

Rewrite the section again. Remove each unsupported claim, or replace an unsupported number with a placeholder in square brackets. Keep everything that was supported.
Respond ONLY with JSON containing the key "improved_text"."""


# Passed to Ollama as a structured-output schema. Without it qwen3:4b sometimes
# returns a single {"original", "improved", "reason"} object instead of the full reply.
IMPROVE_SCHEMA = {
    "type": "object",
    "properties": {
        "improved_text": {"type": "string"},
        # short reasons only: repeating each bullet here roughly doubled the output (and the wait)
        "changes": {"type": "array", "items": {"type": "string"}},
        "keyword_suggestions": {"type": "array", "items": {
            "type": "object",
            "properties": {"keyword": {"type": "string"}, "evidence": {"type": "string"}},
            "required": ["keyword", "evidence"]}},
        "gaps_not_added": {"type": "array", "items": {"type": "string"}},
        "questions_for_candidate": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["improved_text", "changes", "keyword_suggestions", "gaps_not_added",
                 "questions_for_candidate"],
}


# The self-correction retry only needs the fixed text; the other fields are kept from the
# first answer, so the retry generates far fewer tokens.
FIX_SCHEMA = {
    "type": "object",
    "properties": {"improved_text": {"type": "string"}},
    "required": ["improved_text"],
}


def build_improve_prompt(resume: str, jd: str, section_name: str, section_text: str,
                         request: str = "") -> str:
    return IMPROVE_USER_TEMPLATE.format(
        resume=resume.strip(), jd=jd.strip(), section_name=section_name,
        section=section_text.strip(), request=(request or DEFAULT_REQUEST).strip(),
    )


def _as_list(value) -> list:
    if isinstance(value, list):
        return value
    return [value] if value else []


def _str_list(value) -> list[str]:
    return [str(v).strip() for v in _as_list(value) if str(v).strip()]


def _clean_improvement(data: dict) -> dict:
    """Normalise the LLM's JSON (small models skip keys or use the wrong types)."""
    text = data.get("improved_text", "")
    if isinstance(text, list):
        text = "\n".join(str(t) for t in text)

    changes = []
    for c in _as_list(data.get("changes")):
        if isinstance(c, dict):
            changes.append({k: str(c.get(k, "")).strip() for k in ("original", "improved", "reason")})
        elif str(c).strip():
            changes.append({"original": "", "improved": "", "reason": str(c).strip()})

    keywords = []
    for k in _as_list(data.get("keyword_suggestions")):
        if isinstance(k, dict):
            keywords.append({"keyword": str(k.get("keyword", "")).strip(),
                             "evidence": str(k.get("evidence", "")).strip()})
        elif str(k).strip():
            keywords.append({"keyword": str(k).strip(), "evidence": ""})

    return {
        "improved_text": str(text).strip(),
        "changes": changes,
        "keyword_suggestions": keywords,
        "gaps_not_added": _str_list(data.get("gaps_not_added")),
        "questions_for_candidate": _str_list(data.get("questions_for_candidate")),
    }


def _ask(prompt: str, schema: dict = IMPROVE_SCHEMA) -> dict:
    for _ in range(llm.MAX_RETRIES + 1):
        raw = llm.chat(prompt, system=IMPROVE_SYSTEM_PROMPT, schema=schema)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue   # malformed output, try again
        if isinstance(data, dict):
            cleaned = _clean_improvement(data)
            if cleaned["improved_text"]:
                return cleaned
    raise llm.LLMError("The model did not return a usable rewrite. Please try again.")


def improve_section(resume: str, jd: str, section_text: str | None = None,
                    section_name: str = WHOLE_RESUME, request: str = "",
                    max_fix_attempts: int = 1) -> dict:
    """Rewrite one resume section for the job description without inventing facts.

    Returns the cleaned LLM output plus:
      section, original_text
      keyword_suggestions  - only keywords that passed verify_keywords
      rejected_keywords    - keywords dropped, with a reason
      grounding            - {"passed", "issues", "first_attempt_issues", "attempts",
                              "attribution_warnings"}  (warnings don't affect "passed")
    """
    if not resume.strip() or not jd.strip():
        raise llm.LLMError("Both a resume and a job description are required.")
    section_text = (section_text or resume).strip()

    prompt = build_improve_prompt(resume, jd, section_name, section_text, request)
    result = _ask(prompt)
    issues = check_grounding(result["improved_text"], resume, jd)
    first_issues, attempts = issues, 1

    # Self-correction: tell the model exactly what was unsupported and ask again.
    while issues and attempts <= max_fix_attempts:
        problems = "\n".join(f"- {i['detail']}" for i in issues)
        fixed = _ask(prompt + FIX_TEMPLATE.format(previous=result["improved_text"],
                                                  problems=problems), schema=FIX_SCHEMA)
        result = {**result, "improved_text": fixed["improved_text"]}
        issues = check_grounding(result["improved_text"], resume, jd)
        attempts += 1

    accepted, rejected = verify_keywords(result["keyword_suggestions"], resume)
    # A Skills list is legitimately regrouped, so line-level attribution would be noise there.
    attribution = ([] if section_name.startswith("Skills")
                   else check_attribution(result["improved_text"], section_text))
    return {
        **result,
        "section": section_name,
        "original_text": section_text,
        "keyword_suggestions": accepted,
        "rejected_keywords": rejected,
        "grounding": {
            "passed": not issues,
            "issues": issues,
            "first_attempt_issues": first_issues,
            "attempts": attempts,
            "attribution_warnings": attribution,
        },
    }
