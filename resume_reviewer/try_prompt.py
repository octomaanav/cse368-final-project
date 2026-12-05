"""Run the prompt on your own test files.
Usage:  python try_prompt.py resume.txt job.txt
"""
import json
import sys
from backend import llm

if len(sys.argv) != 3:
    raise SystemExit("Usage: python try_prompt.py <resume.txt> <job_description.txt>")

resume = open(sys.argv[1], encoding="utf-8").read()
jd = open(sys.argv[2], encoding="utf-8").read()

try:
    print(json.dumps(llm.analyze(resume, jd), indent=2))
except llm.LLMError as e:
    raise SystemExit(f"FAIL: {e}")
