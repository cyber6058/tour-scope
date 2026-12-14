"""A bounded, read-only agent. Qwen chooses the investigation. Code checks the claim."""

import json
import uuid
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from .feed import SCENES, compare, receipt_result, scan
from .tracing import Steps, messages, run_trace, simplify

PROMPT = """You route travel queries. Return only the tool name.\x20
refresh: health of updates on the list, success, failure, price checks.
discover: new or missing products, full inventory, market coverage, completeness of the list.
Which update failed? refresh
What is missing from the tracker? discover
Is the catalog fully covered? discover
Were the tracked prices updated? refresh
Any trip not in the list? discover
Are my watched items up to date? refresh"""
DISCOVERY = "Did we miss anything the supplier sells today?"
HEALTH = "Did all of our scheduled checks succeed?"
POLICIES = ("counts", "ids", "proof")


@lru_cache
def allowed_prompts():
    """Only the built-in synthetic questions may be sent from this demo."""
    path = Path(__file__).resolve().parent.parent / "tests" / "questions.json"
    examples = json.loads(path.read_text("utf8"))
    return frozenset((HEALTH, DISCOVERY)).union(*examples.values())


def run(model, book, feed, question, policy="proof", *, tag=None, conversation=None):
    if book.cloud and (
        SCENES.get(feed.key) is not feed or question not in allowed_prompts()
    ):
        raise ValueError("Only built-in examples may be sent.")
    if policy not in POLICIES:
        raise ValueError("Unknown policy")
    if not question.strip() or len(question) > 350:
        raise ValueError("Ask one short question.")
    run_id = "ts-" + uuid.uuid4().hex[:16]
    steps = Steps(feed.key, policy, book.clock)
    with run_trace(
        feed.key, policy, question, run_id, conversation=conversation, clock=steps.clock
    ) as root:
        result = steps.choose(model, PROMPT, question, ["refresh", "discover"])
        route = result["choice"]
        receipt = steps.call("read_watchlist", {}, feed.receipt)
        evidence = None
        if route == "refresh":
            report = steps.call(
                "inspect_refresh", receipt, lambda: receipt_result(receipt)
            )
        else:

            def read(n):
                return steps.call(
                    "read_supplier_page", {"page": n}, lambda: feed.page(n)
                )

            data = scan(read, receipt)
            evidence = asdict(data)
            args = {
                "unique": len(data.ids),
                "tracked_count": len(receipt["tracked"]),
                "complete": data.complete,
                "reason": data.reason,
            }
            if policy != "counts":
                args.update(supplier_ids=list(data.ids), tracked_ids=receipt["tracked"])
            report = steps.call(
                "compare_" + policy, args, lambda: compare(policy, **args)
            )
            root.set_attribute("tour.pages", data.pages)
            root.set_attribute("tour.distinct", len(data.ids))
            root.set_attribute("tour.rows", data.rows)
            root.set_attribute("tour.complete", data.complete)
            root.set_attribute("tour.stop", data.reason)
        outcome = report["status"]
        text = (
            ("Refresh" if route == "refresh" else "Catalog")
            + " / "
            + outcome
            + " — "
            + report["detail"]
        )
        if tag:
            root.set_attribute("tour.block", tag)
        for k, v in {
            "gen_ai.output.messages": messages("assistant", text),
            "tour.verdict": outcome,
            "tour.route": route,
            "tour.precision": report["quantity"],
            "tour.tools": len(steps.sequence) - 1,
            "tour.updated": len(receipt["updated"]),
            "tour.tracked": len(receipt["tracked"]),
        }.items():
            root.set_attribute(k, v)
    spans = book.get(root.trace_id)
    lookup = {s["span_id"]: s for s in spans}
    if len(spans) != len(steps.sequence) + 1 or any(
        ident not in lookup for op, ident in steps.sequence
    ):
        raise RuntimeError("Mismatch between Sentry spans and actual calls.")
    top = lookup[root.span_id]

    def times(s):
        return round(1000 * (s["end_timestamp"] - s["start_timestamp"]), 3)

    events = []
    for op, ident in steps.sequence:
        s = lookup[ident]
        a = simplify(s)
        if a["gen_ai.conversation.id"] != (conversation or run_id):
            raise RuntimeError("Conversation mismatch")
        if op == "chat":
            if (a["gen_ai.usage.input_tokens"], a["gen_ai.usage.output_tokens"]) != (
                result["input"],
                result["output"],
            ):
                raise RuntimeError("Token mismatch")
        events.append(
            {
                "op": op,
                "id": ident,
                "ms": times(s),
                "offset": round(
                    (s["start_timestamp"] - top["start_timestamp"]) * 1000, 3
                ),
                "args": a.get("gen_ai.tool.call.arguments"),
                "result": a.get("gen_ai.tool.call.result"),
            }
        )
    return dict(
        run=run_id,
        conversation=conversation or run_id,
        trace=root.trace_id,
        root=root.span_id,
        policy=policy,
        question=question,
        case=feed.key,
        model=model.name,
        route=route,
        receipt=receipt,
        evidence=evidence,
        report=report,
        answer=text,
        input=result["input"],
        output=result["output"],
        tools=len(events) - 1,
        ms=times(top),
        events=events,
    )
