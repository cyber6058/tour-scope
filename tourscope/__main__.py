"""Run one local question or send a fixed synthetic reproduction to Sentry."""

import argparse
import json
import os

from .agent import DISCOVERY, HEALTH, POLICIES, run
from .feed import SCENES
from .model import Qwen
from .tracing import TraceBook


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", choices=list(SCENES), default="swap")
    p.add_argument("--policy", choices=[*POLICIES, "all"], default="all")
    q = p.add_mutually_exclusive_group()
    q.add_argument("--health", action="store_true", help="Ask about the job only")
    q.add_argument("--ask", help="English question (offline only)")
    p.add_argument(
        "--send",
        action="store_true",
        help="Explicitly send synthetic examples to SENTRY_DSN",
    )
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    dsn = ""
    if args.send:
        if args.ask is not None:
            p.error("Custom questions are offline only.")
        dsn = os.getenv("SENTRY_DSN", "")
        if not dsn:
            p.error("SENTRY_DSN is not set.")
    model = Qwen()
    book = TraceBook(dsn, "demo" if dsn else "local")
    query = args.ask if args.ask is not None else HEALTH if args.health else DISCOVERY
    try:
        for pol in POLICIES if args.policy == "all" else [args.policy]:
            r = run(model, book, SCENES[args.case], query, pol)
            if args.json:
                print(json.dumps(r, ensure_ascii=False))
            else:
                print(f"\n{pol.upper()}    {query}\n{r['answer']}")
                print(" > ".join(x["op"] for x in r["events"]))
                print(
                    f"{r['input']} in / {r['output']} out · {r['tools']} tools · {r['ms']:.2f} ms"
                )
                print(
                    "Sentry SDK trace",
                    r["trace"],
                    "(send requested)" if dsn else "(local capture)",
                )
    finally:
        book.finish()


if __name__ == "__main__":
    main()
