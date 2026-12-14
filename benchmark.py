"""Reproduce the public study. Fixed inputs only. Offline by default."""

import argparse
import json
import os
import random
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

from tourscope.agent import DISCOVERY, HEALTH, POLICIES, run
from tourscope.feed import SCENES
from tourscope.model import Qwen
from tourscope.tracing import TraceBook

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / "tests" / name).read_text("utf8"))


def label(row):
    r = row["report"]
    return [r["status"], r["missing"], r["quantity"]]


def summary(rows, expect):
    out = {}
    for policy in POLICIES:
        group = [r for r in rows if r["block"] == "catalog" and r["policy"] == policy]
        assert len(group) == len(expect) == len({r["case"] for r in group})
        out[policy] = dict(
            runs=len(group),
            verdict=sum(label(r)[0] == expect[r["case"]][0] for r in group),
            full=sum(label(r) == expect[r["case"]] for r in group),
            false_clear=[
                r["case"]
                for r in group
                if label(r)[0] == "COVERED" and expect[r["case"]][0] != "COVERED"
            ],
            incorrect=[r["case"] for r in group if label(r) != expect[r["case"]]],
            tokens_in=sum(r["input"] for r in group),
            tokens_out=sum(r["output"] for r in group),
            ms_median=round(median(r["ms"] for r in group), 2),
            calls=sum(r["tools"] for r in group),
        )
    scope = [r for r in rows if r["block"] == "questions"]
    out["questions"] = {
        "total": len(scope),
        "correct": sum(r["expected_route"] == r["route"] for r in scope),
        "misses": [r["question"] for r in scope if r["expected_route"] != r["route"]],
    }
    out["questions"]["matrix"] = dict(
        Counter(r["expected_route"] + "->" + r["route"] for r in scope)
    )
    health = [r for r in rows if r["block"] == "refresh"]
    out["refresh"] = {
        "total": len(health),
        "correct": sum(
            label(r)[0] == ("FAILED" if r["case"] == "partial" else "UPDATED")
            for r in health
        ),
    }
    out["all"] = dict(
        runs=len(rows),
        tokens_in=sum(r["input"] for r in rows),
        tokens_out=sum(r["output"] for r in rows),
        tools=sum(r["tools"] for r in rows),
    )
    return out


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("--out", type=Path, default=Path("local/study"))
    cmd.add_argument(
        "--send",
        action="store_true",
        help="Send only these fictional cases to the project's SENTRY_DSN",
    )
    cmd.add_argument(
        "--clock",
        choices=["sdk", "aligned"],
        default="aligned",
        help="Use sdk for the original timing baseline",
    )
    args = cmd.parse_args()
    if args.out.exists():
        cmd.error("Use a fresh output directory to preserve the prior run.")
    dsn = os.environ.get("SENTRY_DSN") if args.send else ""
    if args.send and not dsn:
        cmd.error("Set SENTRY_DSN to a Sentry project DSN.")
    model = Qwen()
    # Exclude one fixed model warm-up from the measured runs and cloud transport.
    model.reply("Choose an action.", "Warm-up", ["ready", "stop"])
    args.out.mkdir(parents=True)
    stage = "catalog-study" if args.clock == "sdk" else "clock-check"
    book = TraceBook(dsn, stage if dsn else "local", clock=args.clock)
    expected = read("expectations.json")
    assert set(SCENES) == set(expected)
    schedule = []
    for i, case in enumerate(SCENES):
        # Rotate the starting order. No fixture is counted more than once per policy.
        k = i % 3
        for policy in POLICIES[k:] + POLICIES[:k]:
            schedule.append(("catalog", case, policy, DISCOVERY, "discover"))
        schedule.append(("refresh", case, "proof", HEALTH, "refresh"))
    hold = [
        ("questions", "swap", "proof", q, "refresh" if label == "job" else "discover")
        for label, questions in read("questions.json").items()
        for q in questions
    ]
    random.Random(331).shuffle(hold)
    rows = []
    stamp = datetime.now(UTC).isoformat()
    try:
        with (args.out / "runs.jsonl").open("x", encoding="utf-8") as f:
            for block, key, pol, q, aim in schedule + hold:
                row = run(model, book, SCENES[key], q, pol, tag=block)
                row.update(block=block, expected_route=aim)
                rows.append(row)
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                if len(rows) % 16 == 0:
                    print("recorded", len(rows), flush=True)
    finally:
        book.finish()
        book.save(args.out / "spans.json")
    assert len(rows) == len({r["trace"] for r in rows}) == 84
    assert len(book.rows) == sum(r["tools"] + 2 for r in rows)
    metrics = summary(rows, expected)
    result = dict(
        utc=stamp,
        clock=args.clock,
        mode="send-requested" if args.send else "local",
        metrics=metrics,
        spans=len(book.rows),
        expected=expected,
    )
    (args.out / "summary.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), "utf-8"
    )
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
