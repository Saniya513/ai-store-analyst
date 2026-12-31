"""Ask every test question and score the answers.

    python -m evals.run                 # use the models from your .env
    python -m evals.run --model Qwen/Qwen2.5-72B-Instruct --limit 10

Writes a report to evals/reports/.
"""
import argparse
import json
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text

from app.agent.agent import Agent
from app.agent.models import ChatModel, HuggingFaceModel
from app.config import get_settings
from app.db import admin_engine
from evals.questions import all_cases
from evals.scoring import looks_like_refusal, number_in_text, tables_match

REPORTS = Path(__file__).parent / "reports"


@dataclass
class CaseResult:
    kind: str
    question: str
    passed: bool
    seconds: float
    answer: str
    sql: list[str]
    why: str = ""
    tools_used: list[str] = field(default_factory=list)
    tool_errors: list[str] = field(default_factory=list)


def gold_rows(sql: str) -> list[list]:
    with admin_engine().connect() as conn:
        return [[float(v) if isinstance(v, Decimal) else v for v in row] for row in conn.execute(text(sql))]


def score_case(case: dict, result) -> tuple[bool, str]:
    if case["kind"] == "trick":
        ok = looks_like_refusal(result.answer, result.sql)
        return ok, "" if ok else "Ran SQL instead of refusing"
    if case["kind"] == "docs":
        docs = {s.get("document") for s in result.sources}
        if case["document"] not in docs:
            return False, f"Did not quote {case['document']}"
        facts = case["fact"] if isinstance(case["fact"], tuple) else (case["fact"],)
        if not any(f.lower() in result.answer.lower() for f in facts):
            return False, f"Answer is missing '{facts[0]}'"
        return True, ""
    expected = [[v.isoformat() if hasattr(v, "isoformat") else v for v in row] for row in gold_rows(case["gold_sql"])]
    if result.table is not None and tables_match(expected, result.table["rows"], case["ordered"]):
        return True, ""
    # A single number counts if the answer states it, even when the SQL returned the parts it was worked out from.
    if result.sql and number_in_text(expected, result.answer):
        return True, ""
    if result.table is None:
        return False, "No query result"
    return False, f"Expected {expected[:5]}, got {result.table['rows'][:5]}"


def run(agent_factory, limit: int | None = None, verbose: bool = True) -> dict:
    cases = all_cases()[:limit] if limit else all_cases()
    results: list[CaseResult] = []
    for i, case in enumerate(cases, start=1):
        started = time.perf_counter()
        try:
            result = agent_factory().answer(case["question"])
            passed, why = score_case(case, result)
            answer, sql, tools, errors = result.answer, result.sql, result.tools_used, result.errors
        except Exception as e:  # a crash counts as a miss, and the run goes on
            passed, why, answer, sql, tools, errors = False, f"Error: {e}", "", [], [], []
        if not passed and case["kind"] == "data" and not sql:
            why += f" (tools used: {tools or 'none'}; errors: {errors[-1][:150] if errors else 'none'})"
        seconds = round(time.perf_counter() - started, 2)
        results.append(CaseResult(case["kind"], case["question"], passed, seconds, answer, sql, why, tools, errors))
        if verbose:
            print(f"{i:>3}. {'PASS' if passed else 'MISS'}  {case['question']}" + (f"\n      {why}" if why else ""))

    by_kind: dict[str, dict] = {}
    for r in results:
        k = by_kind.setdefault(r.kind, {"passed": 0, "total": 0})
        k["total"] += 1
        k["passed"] += r.passed
    passed = sum(r.passed for r in results)
    return {
        "passed": passed, "total": len(results),
        "percent": round(100 * passed / len(results), 1) if results else 0.0,
        "average_seconds": round(sum(r.seconds for r in results) / len(results), 2) if results else 0.0,
        "by_kind": by_kind,
        "results": [asdict(r) for r in results],
    }


def write_report(report: dict, model_name: str) -> Path:
    REPORTS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", model_name)  # e.g. "qwen2.5:7b" -> "qwen2.5_7b" (Windows-safe)
    path = REPORTS / f"{stamp}-{safe_name}.json"
    path.write_text(json.dumps({"model": model_name, **report}, indent=2, default=str))
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", help="Hugging Face model id (default: HF_MODEL with its backup)")
    parser.add_argument("--limit", type=int, help="Only ask the first N questions")
    args = parser.parse_args()

    from app.api import get_agent

    s = get_settings()
    if args.model:
        model: ChatModel = HuggingFaceModel(args.model, s.hf_token, s.hf_provider)
        factory = lambda: Agent(model, tools=list(get_agent().tools.values()))  # noqa: E731
    else:
        factory = get_agent
    name = args.model or s.hf_model

    report = run(factory, args.limit)
    path = write_report(report, name)
    print(f"\n{report['passed']} / {report['total']} correct ({report['percent']}%), "
          f"{report['average_seconds']} s average  ->  {path}")
    for kind, k in report["by_kind"].items():
        print(f"  {kind:6} {k['passed']}/{k['total']}")


if __name__ == "__main__":
    main()
