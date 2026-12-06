"""Evaluation harness: run every case in cases.json through the real LLM and score it.
    python -m evaluation.run_eval                  # all cases, 3 runs each
    python -m evaluation.run_eval --runs 1 --cases strong_swe,weak_swe

Writes evaluation/results/<timestamp>/results.json (every raw LLM output)
"""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from backend import improve, llm
from evaluation import metrics

ROOT = Path(__file__).resolve().parent.parent
CASES_FILE = Path(__file__).resolve().parent / "cases.json"


def load_cases(ids: list[str] | None) -> list[dict]:
    cases = json.loads(CASES_FILE.read_text())
    if ids:
        cases = [c for c in cases if c["id"] in ids]
    for c in cases:
        c["resume_text"] = (ROOT / c["resume"]).read_text(encoding="utf-8")
        c["jd_text"] = (ROOT / c["jd"]).read_text(encoding="utf-8")
    return cases


def run_case(case: dict, runs: int, do_improve: bool) -> dict:
    resume, jd = case["resume_text"], case["jd_text"]
    out = {"id": case["id"], "description": case["description"],
           "expected": case["expected"], "runs": []}

    for i in range(runs):
        t0 = time.time()
        analysis = llm.analyze(resume, jd)
        out["runs"].append({
            "seconds": round(time.time() - t0, 1),
            "output": analysis,
            "metrics": metrics.score_analysis(analysis, resume, jd, case["expected"]),
        })
        print(f"  analyze run {i + 1}/{runs}: score={analysis['score']} "
              f"({out['runs'][-1]['seconds']}s)", flush=True)
    out["consistency"] = metrics.consistency([r["output"] for r in out["runs"]])

    if do_improve:
        name = case.get("improve_section", improve.WHOLE_RESUME)
        sections = improve.split_sections(resume)
        text = sections.get(name, resume)
        t0 = time.time()
        result = improve.improve_section(resume, jd, section_text=text, section_name=name)
        out["improvement"] = {
            "seconds": round(time.time() - t0, 1),
            "output": result,
            "metrics": metrics.score_improvement(result),
        }
        print(f"  improve '{name}': passed={result['grounding']['passed']} "
              f"attempts={result['grounding']['attempts']} ({out['improvement']['seconds']}s)",
              flush=True)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=int, default=3, help="analyze() runs per case (consistency)")
    p.add_argument("--cases", help="comma-separated case ids (default: all)")
    p.add_argument("--no-improve", action="store_true", help="skip the improvement assistant")
    p.add_argument("--out", help="output folder (default: evaluation/results/<timestamp>)")
    args = p.parse_args()

    if not llm.is_ready():
        raise SystemExit(f"Ollama is not running or '{llm.MODEL}' is not pulled. Run check_setup.py.")

    cases = load_cases(args.cases.split(",") if args.cases else None)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = Path(args.out) if args.out else Path(__file__).resolve().parent / "results" / stamp
    out_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for case in cases:
        print(f"[{case['id']}]", flush=True)
        try:
            results.append(run_case(case, args.runs, not args.no_improve))
        except llm.LLMError as e:
            print(f"  FAILED: {e}", flush=True)

    settings = {"date": datetime.now().strftime("%Y-%m-%d %H:%M"), "model": llm.MODEL,
                "temperature": llm.DEFAULT_OPTIONS["temperature"], "runs": args.runs}
    (out_dir / "results.json").write_text(json.dumps({"settings": settings, "results": results}, indent=2))
    print(f"\nWrote {out_dir / 'results.json'}")


if __name__ == "__main__":
    main()
