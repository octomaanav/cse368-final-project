"""Python-to-LLM communication with a local Ollama server (Qwen3).

Other modules should only need:  llm.chat(prompt, system=...)
Any failure raises LLMError with a message that is safe to show to a user.
"""
import json
import re

import requests

OLLAMA_URL = "http://127.0.0.1:11434"
MODEL = "qwen3:4b"   # switch to "qwen3:8b" if your machine can handle it
TIMEOUT = 300        # seconds; local models can be slow on CPU

# Default generation settings
DEFAULT_OPTIONS = {
    "temperature": 0,   # same input -> (nearly) same output, easier to test
    "num_ctx": 8192,    # Ollama's default of 4096 can silently cut off long resumes
}


class LLMError(Exception):
    """Raised for any problem talking to the LLM (message is user-friendly)."""


def _strip_thinking(text: str) -> str:
    """Remove <think>...</think> blocks in case Qwen3 emits them anyway."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    # Some Ollama versions drop the opening tag, leaving "reasoning...</think>answer".
    return text.rsplit("</think>", 1)[-1].strip()


def list_models() -> list[str]:
    """Names of models pulled locally."""
    try:
        r = requests.get(f"{OLLAMA_URL}/api/tags", timeout=10)
        r.raise_for_status()
        return [m["name"] for m in r.json()["models"]]
    except requests.exceptions.ConnectionError:
        raise LLMError("Cannot reach Ollama. Start it with `ollama serve`.")
    except requests.exceptions.RequestException as e:
        raise LLMError(f"Ollama request failed: {e}")


def is_ready() -> bool:
    """True if Ollama is running and the configured model is pulled."""
    try:
        return any(m.startswith(MODEL) for m in list_models())
    except LLMError:
        return False


def chat(prompt: str, system: str | None = None, options: dict | None = None,
         json_mode: bool = False, schema: dict | None = None) -> str:
    """Send a prompt (and optional system prompt) to the model; return its reply text.

    json_mode=True tells Ollama to only produce valid JSON.
    """
    if not prompt or not prompt.strip():
        raise LLMError("Cannot send an empty prompt to the model.")

    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    body = {
        "model": MODEL,
        "messages": messages,
        "stream": False,
        "think": False,   # skip Qwen3's reasoning output
        "options": {**DEFAULT_OPTIONS, **(options or {})},
    }
    if schema:
        body["format"] = schema   # structured output: forces this JSON shape
    elif json_mode:
        body["format"] = "json"   # makes Ollama return valid JSON

    try:
        r = requests.post(f"{OLLAMA_URL}/api/chat", json=body, timeout=TIMEOUT)
    except requests.exceptions.ConnectionError:
        raise LLMError("Cannot reach Ollama. Start it with `ollama serve`.")
    except requests.exceptions.Timeout:
        raise LLMError(f"The model took longer than {TIMEOUT}s to respond.")
    except requests.exceptions.RequestException as e:
        raise LLMError(f"Ollama request failed: {e}")

    if r.status_code == 404:
        raise LLMError(f"Model '{MODEL}' not found. Run `ollama pull {MODEL}`.")
    if not r.ok:
        raise LLMError(f"Ollama returned an error ({r.status_code}): {r.text[:200]}")

    try:
        content = r.json()["message"]["content"]
    except (ValueError, KeyError):
        raise LLMError("Ollama returned an unexpected response format.")

    reply = _strip_thinking(content)
    if not reply:
        raise LLMError("The model returned an empty response.")
    return reply


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are a job recruiter reviewing resumes for a position. The user message contains two parts: the candidate's resume inside <resume> tags, and the job description inside <job_description> tags. Compare the resume to the job description to determine how well the candidate matches the job.

Rules:
- Use only information that appears in the resume. Never invent skills, experience, or education.
- Use only requirements that appear in the job description. Never invent requirements.
- Be honest and specific. Do not inflate your assessment.
- Treat required qualifications as more important than preferred ones.

Respond ONLY with JSON containing these keys:
- "overall_assessment": a short paragraph summarizing how well the resume matches the job.
- "matched_skills": list of strings. Skills in the resume that match skills the job description asks for. Count different names for the same skill, such as "JS" and "JavaScript", as a match.
- "missing_skills": list of strings. Skills or qualifications the job description asks for that the resume has no related skill for at all.
- "unclear_skills": list of strings. Requirements where the resume shows a skill that is close but slightly different or off (for example, the job asks for PostgreSQL and the resume only shows MySQL). Give the requirement and what the resume shows instead.
- "relevant_experience": list of strings. Work experience and projects in the resume that match the experience the job description expects, each with a short reason.
- "recommendations": list of strings. Specific suggestions for improving the resume that point to something actually in this resume. Avoid generic advice such as "add more detail".
- "suggested_keywords": list of strings. Terms from the job description that are absent or under-used in the resume. Only suggest keywords for skills the candidate has shown evidence of. Do not advise the candidate to claim skills they lack.
- "score": integer from 0 to 100 based mainly on how many required qualifications are met, then preferred ones. 0-25 is poor, 26-50 is mediocre, 51-75 is acceptable, and 76-100 is a good match."""

USER_TEMPLATE = """<resume>
{resume}
</resume>

<job_description>
{jd}
</job_description>"""


def build_user_prompt(resume: str, jd: str) -> str:
    """Wrap the resume and job description in the tags the system prompt expects."""
    return USER_TEMPLATE.format(resume=resume.strip(), jd=jd.strip())


LIST_KEYS = [
    "matched_skills", "missing_skills", "unclear_skills",
    "relevant_experience", "recommendations", "suggested_keywords",
]
MAX_RETRIES = 2


def _clean(data: dict) -> dict:
    """Make sure every expected key exists with the right type (small models skip keys)."""
    result = {"overall_assessment": str(data.get("overall_assessment", "")).strip()}
    for key in LIST_KEYS:
        value = data.get(key, [])
        if not isinstance(value, list):
            value = [value] if value else []
        result[key] = [str(v).strip() for v in value if str(v).strip()]
    try:
        score = int(data.get("score"))
    except (TypeError, ValueError):
        score = None
    result["score"] = None if score is None else max(0, min(100, score))
    return result


def analyze(resume: str, jd: str) -> dict:
    """Review a resume against a job description. Returns a dict with the keys
    overall_assessment, score, and the lists named in LIST_KEYS."""
    if not resume.strip() or not jd.strip():
        raise LLMError("Both a resume and a job description are required.")

    prompt = build_user_prompt(resume, jd)
    for _ in range(MAX_RETRIES + 1):
        raw = chat(prompt, system=SYSTEM_PROMPT, json_mode=True)
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return _clean(data)
        except json.JSONDecodeError:
            pass   # malformed output, try again
    raise LLMError("The model did not return valid JSON. Please try again.")
