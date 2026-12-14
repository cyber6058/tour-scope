"""Build the replay from a *reviewed synthetic* study directory. Never publishes it."""

import argparse
import json
from pathlib import Path

from tourscope.feed import SCENES, TOURS


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("destination", type=Path, help="New data folder")
    cli.add_argument(
        "--pair", type=Path, help="Optional independent dialogue.py JSON output"
    )
    opts = cli.parse_args()
    src = opts.source
    dst = opts.destination
    records = [
        json.loads(line) for line in (src / "runs.jsonl").read_text("utf8").splitlines()
    ]
    study = {
        "summary": read(src / "summary.json"),
        "tours": TOURS,
        "cases": {k: f.title for k, f in SCENES.items()},
        "runs": records,
        "pair": read(opts.pair) if opts.pair else [],
    }
    dst.mkdir(parents=True, exist_ok=False)
    payload = json.dumps(
        study, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    (dst / "study.js").write_text(
        "window.TOUR_STUDY=" + payload + ";\n", "utf-8", newline="\n"
    )
    spans = read(src / "spans.json")
    (dst / "spans.json").write_text(
        json.dumps(spans, ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n"
    )
    print(
        f"Saved {len(records)} runs and {len(spans)} SDK spans. Check with python verify.py {dst}"
    )


if __name__ == "__main__":
    main()
