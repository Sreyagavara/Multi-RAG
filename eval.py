"""
Does the router actually help?

    uv run eval.py

Runs every question in eval/questions.json twice, once searching all allowed
departments and once with the router, then compares:

    correct      answered with the expected fact, or correctly refused
    routing      did the router pick the department that owns the answer
    seconds      average time per question

Each question is a handful of cheap model calls, so a full run costs a few
cents with gpt-4o-mini.

To add a case, add a line to eval/questions.json:
    department   the department that owns the answer, or null
    answerable   false when this person must NOT get an answer
    contains     text the answer should contain (commas and case are ignored)
"""

import json
import sys
import time

from assistant import config
from assistant.pipeline import Assistant

sys.stdout.reconfigure(encoding="utf-8")

CASES = json.loads((config.ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))


def normal(text: str) -> str:
    return text.replace(",", "").lower()


def is_correct(case: dict, answer) -> bool:
    if not case["answerable"]:
        return not answer.answered  # refusing is the right answer here
    return answer.answered and normal(case["contains"]) in normal(answer.text)


def run(assistant: Assistant, use_router: bool) -> list[dict]:
    rows = []
    for case in CASES:
        started = time.time()
        answer = assistant.ask(case["question"], username=case["username"], use_router=use_router)
        rows.append(
            {
                "case": case,
                "answer": answer,
                "seconds": time.time() - started,
                "correct": is_correct(case, answer),
            }
        )
    return rows


def routing_result(row: dict) -> str:
    expected = row["case"]["department"]
    routed = row["answer"].routed_to
    if expected is None:
        return "n/a"
    if not routed:
        return "unsure"
    return "right" if expected in routed else "wrong"


assistant = Assistant()
results = {"router off": run(assistant, False), "router on": run(assistant, True)}

print(f"{'':12}{'correct':>10}{'avg seconds':>14}")
for name, rows in results.items():
    correct = sum(row["correct"] for row in rows)
    seconds = sum(row["seconds"] for row in rows) / len(rows)
    print(f"{name:12}{f'{correct}/{len(rows)}':>10}{seconds:>14.1f}")

routing = [routing_result(row) for row in results["router on"]]
print()
print(
    "routing: "
    f"{routing.count('right')} right, {routing.count('wrong')} wrong, "
    f"{routing.count('unsure')} unsure (searched all)"
)

print()
for name, rows in results.items():
    for row in rows:
        if not row["correct"]:
            case = row["case"]
            print(f"[{name}] wrong: ({case['username']}) {case['question']}")
            print(f"    got: {row['answer'].text}")
