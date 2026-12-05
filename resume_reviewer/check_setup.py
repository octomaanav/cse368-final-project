"""Verify the local LLM works. Run from the project root:  python check_setup.py"""
from backend import llm

try:
    models = llm.list_models()
    print("Ollama is running. Models found:", models)
    if not llm.is_ready():
        raise SystemExit(f"FAIL: '{llm.MODEL}' not pulled. Run `ollama pull {llm.MODEL}`.")

    print(f"Testing {llm.MODEL}...")
    reply = llm.chat(
        "What does an entry level software engineer do?",
        system="You are a concise assistant. Answer in one sentence.",
    )
    print("Reply:", reply)
    print("OK: setup works.")
except llm.LLMError as e:
    raise SystemExit(f"FAIL: {e}")
