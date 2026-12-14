"""Two independent turns, one frozen feed and one Sentry conversation."""

import argparse
import json
import os
import uuid

from tourscope.agent import DISCOVERY, HEALTH, run
from tourscope.feed import SCENES
from tourscope.model import Qwen
from tourscope.tracing import TraceBook


def pair(model, book):
    shared = "check-" + uuid.uuid4().hex[:16]
    return [
        run(
            model,
            book,
            SCENES["swap"],
            question,
            "proof",
            tag="dialogue",
            conversation=shared,
        )
        for question in (HEALTH, DISCOVERY)
    ]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--send", action="store_true", help="Send the two fixed turns to Sentry"
    )
    args = p.parse_args()
    dsn = os.environ.get("SENTRY_DSN") if args.send else ""
    if args.send and not dsn:
        p.error("Set SENTRY_DSN first.")
    model = Qwen()
    book = TraceBook(dsn, "dialogue" if dsn else "local")
    try:
        rows = pair(model, book)
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    finally:
        book.finish()


if __name__ == "__main__":
    main()
