"""Compare instrumented runs without using a model, API credentials or network."""

import argparse
import json
from pathlib import Path

from verify import check, clock_stats, index_spans, study_at, verify

DATA = Path(__file__).resolve().parent / "docs" / "data"


def comparable(r):
    # Trace IDs, timestamps and conversation IDs are expected to vary between runs.
    return {
        k: v
        for k, v in r.items()
        if k not in ("run", "trace", "conversation", "root", "events", "ms")
    } | {"calls": [(e["op"], e["args"], e["result"]) for e in r["events"]]}


def paired(first, second):
    runs = []
    diagnostic = []
    for path, expected in ((first, "sdk"), (second, "aligned")):
        data = study_at(path)
        rows = data["runs"]
        index = index_spans(json.loads((path / "spans.json").read_text("utf8")))
        check(
            all(
                s["attributes"].get("tour.clock", "sdk") == expected
                for g in index.values()
                for s in g.values()
            ),
            "Mixed clocks",
        )
        runs.append(rows)
        diagnostic.append(clock_stats(rows, index))
    for i, (a, b) in enumerate(zip(*runs, strict=True)):
        check(
            comparable(a) == comparable(b),
            f"Different prompt, route, tokens or tool exchange at run {i + 1}",
        )
    check(
        not {r["trace"] for r in runs[0]}.intersection(r["trace"] for r in runs[1]),
        "Reused trace",
    )
    print(
        f"{len(runs[0])} matched pairs with identical questions, routes, tokens, tool payloads and answers"
    )
    for k in diagnostic[0]:
        print(f"{k:22s}  {diagnostic[0][k]} -> {diagnostic[1][k]}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline", type=Path, nargs="?", default=DATA)
    cli.add_argument("repeat", type=Path, nargs="?", default=DATA / "aligned")
    args = cli.parse_args()
    for folder in (args.baseline, args.repeat):
        verify(folder)
    paired(args.baseline, args.repeat)
