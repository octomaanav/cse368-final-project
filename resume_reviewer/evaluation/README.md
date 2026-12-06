# Member 3: Resume Improvement Assistant & Evaluation

## Resume Improvement Assistant (Option B)

The improvement assistant lets a user pick one section of their resume (Skills, Experience, Projects, etc.), optionally add a focus note, and get a rewritten version tailored to the job description.

Main files:
- `backend/improve.py` — splits the resume into sections, prompts the LLM to rewrite one section, and runs checks on the result.
- `backend/skills.py` — skill list and string-matching helpers used to verify claims without calling the LLM.
- `improve_ui.py` — Streamlit UI for the review and improvement assistant.

To keep the model from inventing qualifications:
1. The rewrite prompt forbids adding unmentioned skills or numbers and tells the model to use `[placeholders]` for missing metrics and list missing requirements separately.
2. `check_grounding()` checks every number and known skill in the rewrite against the resume (ignoring skills only mentioned as "planning to learn" or uncertain). If anything unsupported shows up, the model gets one retry with the specific issues listed; anything still left is flagged in the UI.
3. `verify_keywords()` checks suggested keywords against the resume and drops any whose evidence quote isn't actually in the resume.
4. `check_attribution()` warns if a rewrite attaches a real skill from elsewhere in the resume onto a bullet that didn't originally mention it.

The Ollama call uses a JSON schema (`IMPROVE_SCHEMA`) in `format` because `qwen3:4b` otherwise occasionally returned a partial JSON object on temperature 0.

Run the standalone UI:
```bash
streamlit run improve_ui.py
```

Or embed the section inside the main Streamlit app:
```python
from improve_ui import render_improvement_assistant

render_improvement_assistant(resume_text, jd_text)
```

## Unit Tests

```bash
pip install -r requirements.txt
python -m pytest
```

This runs 52 unit tests with `llm.chat` mocked out, so Ollama does not need to be running.

## Evaluation

`evaluation/cases.json` defines 7 synthetic resume/job-description pairs with expected score ranges, required skills, expected gaps, and skills that must not be claimed (including a reworded pair for consistency and a "planning to learn" trap case).

Run the evaluation against Ollama:
```bash
python -m evaluation.run_eval
python -m evaluation.run_eval --runs 1 --cases strong_swe,weak_swe
```

Results and per-run metrics (`evaluation/metrics.py`) are saved under `evaluation/results/<timestamp>/results.json`. See [ANALYSIS.md](ANALYSIS.md) for the findings, hallucination examples, and limitations.
