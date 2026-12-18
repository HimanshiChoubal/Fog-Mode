import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("BACKEND_INTERNAL_URL", "http://127.0.0.1:8080")
sys.path.insert(0, str(ROOT / "agent-service"))

from app import backend_client  # noqa: E402
from app.facts import build_facts  # noqa: E402
from app.schemas import ConnectionText, WarningDraft  # noqa: E402
from app.validator import validate  # noqa: E402

AGENT_URL = os.getenv("AGENT_URL", "http://127.0.0.1:8001")
TOKEN = os.getenv("INTERNAL_SERVICE_TOKEN", "change-me-to-a-long-random-string")
OUT = ROOT / "eval" / "agent-consistency" / "results.json"


def independent_check(resp):
    """Recompute the facts from the backend and test the returned text against them."""
    code, body = backend_client.assess(resp["journey"])
    if code != 200:
        return [f"backend returned {code} when re-checking"]
    facts, allowed = build_facts(body)
    w = resp["warning"]
    draft = WarningDraft(
        headline=w["headline"],
        connections=[ConnectionText(**c) for c in w["connections"]],
    )
    return validate(draft, facts, allowed)


def run_case(case):
    started = time.time()
    r = requests.post(f"{AGENT_URL}/v1/chat",
                      json={"message": case["message"], "today": case.get("today")},
                      headers={"X-Internal-Token": TOKEN}, timeout=400)
    seconds = round(time.time() - started, 1)
    resp = r.json()
    expect = case["expect"]
    problems = []

    if resp.get("status") != expect["status"]:
        problems.append(f"status {resp.get('status')}, expected {expect['status']}")
    if case.get("mustNotInvent") and resp.get("status") == "ok":
        problems.append("invented missing details instead of asking")

    mismatches = []
    if resp.get("status") == "ok":
        trains = [leg["trainNumber"] for leg in resp["journey"]["legs"]]
        if "trains" in expect and trains != expect["trains"]:
            problems.append(f"trains {trains}, expected {expect['trains']}")
        if "date" in expect and resp["journey"]["travelDate"] != expect["date"]:
            problems.append(f"date {resp['journey']['travelDate']}, expected {expect['date']}")
        mismatches = independent_check(resp)

    return {
        "message": case["message"],
        "status": resp.get("status"),
        "source": resp.get("source"),
        "seconds": seconds,
        "problems": problems,
        "textMismatches": mismatches,
        "validation": resp.get("validation", {}),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=1)
    args = ap.parse_args()

    cases = json.loads((ROOT / "eval" / "agent-consistency" / "cases.json").read_text(encoding="utf-8"))
    results = []
    for case in cases:
        for _ in range(args.repeat):
            try:
                res = run_case(case)
            except (requests.RequestException, ValueError) as exc:
                res = {"message": case["message"], "status": "error", "source": None, "seconds": 0,
                       "problems": [f"request failed: {str(exc)[:100]}"], "textMismatches": [], "validation": {}}
            results.append(res)
            bad = res["problems"] or res["textMismatches"]
            print(("[FAIL] " if bad else "[ OK ] ") + f"{res['status']:<10} {res['source'] or '-':<8} "
                  f"{res['seconds']:>6}s  {case['message'][:70]}")
            for p in res["problems"] + [f"text: {m}" for m in res["textMismatches"]]:
                print(f"         {p}")

    ok_answers = [r for r in results if r["status"] == "ok"]
    summary = {
        "runs": len(results),
        "failedRuns": sum(1 for r in results if r["problems"]),
        "textMismatches": sum(len(r["textMismatches"]) for r in results),
        "okAnswers": len(ok_answers),
        "writtenByModelShare": round(sum(1 for r in ok_answers if r["source"] == "llm") / len(ok_answers), 3) if ok_answers else None,
        "meanSeconds": round(sum(r["seconds"] for r in results) / len(results), 1) if results else None,
    }
    OUT.write_text(json.dumps({"summary": summary, "results": results}, indent=2), encoding="utf-8")
    print("\n" + json.dumps(summary, indent=2))
    sys.exit(1 if summary["failedRuns"] or summary["textMismatches"] else 0)


if __name__ == "__main__":
    main()