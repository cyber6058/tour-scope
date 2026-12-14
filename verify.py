"""Check a replay directly against SDK records and recompute scores. Stdlib only.

These checks establish internal consistency. A local file cannot prove that a
remote service accepted a span. Compare trace prefixes with the Sentry images.
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from tourscope.feed import SCENES, TOURS, compare, receipt_result, scan

ROOT = Path(__file__).resolve().parent
POLICIES = ("counts", "ids", "proof")


def check(test, explanation):
    if not test:
        raise ValueError(explanation)


def study_at(folder):
    wrapped = (folder / "study.js").read_text("utf8").strip()
    prefix = "window.TOUR_STUDY="
    check(wrapped.startswith(prefix) and wrapped.endswith(";"), "Unknown replay format")
    return json.loads(wrapped[len(prefix) : -1])


def index_spans(spans):
    by_trace = defaultdict(dict)
    seen = set()
    for s in spans:
        k = s["trace_id"]
        i = s["span_id"]
        check(
            re.fullmatch("[a-f0-9]{32}", k) and re.fullmatch("[a-f0-9]{16}", i),
            "Malformed span ID",
        )
        check((k, i) not in seen, "Duplicate span")
        seen.add((k, i))
        by_trace[k][i] = s
    return by_trace


def content(attrs, key):
    return json.loads(attrs["gen_ai." + key + ".messages"])[0]["parts"][0]["content"]


def elapsed(s):
    return round((s["end_timestamp"] - s["start_timestamp"]) * 1000, 3)


def reconcile(r, group):
    root = group[r["root"]]
    a = root["attributes"]
    check(
        root["is_segment"] and a["sentry.op"] == "gen_ai.invoke_agent", "Missing root"
    )
    check(
        a["tour.fixture"] == r["case"]
        and a["tour.policy"] == r["policy"]
        and a["tour.block"] == r["block"],
        "Wrong experimental cell",
    )
    check(
        a["tour.run"] == r["run"] and elapsed(root) == r["ms"],
        "Root ID or duration changed",
    )
    check(
        a["tour.verdict"] == r["report"]["status"]
        and a["tour.precision"] == r["report"]["quantity"],
        "Verdict changed",
    )
    check(
        content(a, "input") == r["question"] and content(a, "output") == r["answer"],
        "Root text changed",
    )
    steps = r["events"]
    check(
        steps[0]["op"] == "chat" and steps[1]["op"] == "read_watchlist", "Initial steps"
    )
    check(len(steps) == r["tools"] + 1 == len(group) - 1, "Step count")
    check({e["id"] for e in steps} == set(group) - {r["root"]}, "Missing child")
    ordered = a.get("tour.clock") == "aligned"
    last = root["start_timestamp"]
    for ordinal, e in enumerate(steps, 1):
        s = group[e["id"]]
        b = s["attributes"]
        check(
            b["gen_ai.conversation.id"]
            == r["conversation"]
            == a["gen_ai.conversation.id"],
            "Conversation split",
        )
        check(
            not s["is_segment"] and s["parent_span_id"] == r["root"], "Orphaned child"
        )
        check(s["start_timestamp"] <= s["end_timestamp"], "Negative duration")
        if ordered:
            check(
                b.get("tour.step") == ordinal,
                "Recorded step differs from the call order",
            )
            check(
                last
                <= s["start_timestamp"]
                <= s["end_timestamp"]
                <= root["end_timestamp"],
                "Nonsequential child timestamps on the shared clock",
            )
        last = s["end_timestamp"]
        check(
            elapsed(s) == e["ms"]
            and round((s["start_timestamp"] - root["start_timestamp"]) * 1000, 3)
            == e["offset"],
            "Span timing",
        )
        if e["op"] == "chat":
            check(
                b["sentry.op"] == "gen_ai.chat"
                and b["gen_ai.response.model"] == r["model"],
                "Model changed",
            )
            check(
                content(b, "input") == r["question"]
                and content(b, "output") == r["route"] == a["tour.route"],
                "Router output changed",
            )
            for field in ["input", "output"]:
                check(
                    b["gen_ai.usage." + field + "_tokens"] == r[field],
                    "Token count changed",
                )
            check(
                b["gen_ai.usage.total_tokens"] == r["input"] + r["output"],
                "Bad token total",
            )
        else:
            check(
                b["sentry.op"] == "gen_ai.execute_tool"
                and b["gen_ai.tool.name"] == e["op"],
                "Tool changed",
            )
            check(
                b["gen_ai.tool.call.arguments"] == e["args"]
                and b["gen_ai.tool.call.result"] == e["result"],
                "Recorded arguments or output changed",
            )


def replay_tools(r):
    """Re-run only the deterministic tools on the captured arguments."""
    f = SCENES[r["case"]]
    events = r["events"]
    receipt = f.receipt()
    check(
        json.loads(events[1]["result"]) == r["receipt"] == receipt, "Watchlist changed"
    )
    tail = events[-1]
    if r["route"] == "refresh":
        check(
            len(events) == 3
            and tail["op"] == "inspect_refresh"
            and r["evidence"] is None,
            "Unexpected tools on refresh",
        )
        check(json.loads(tail["args"]) == receipt, "Wrong receipt")
        report = receipt_result(receipt)
    else:
        check(
            r["route"] == "discover" and tail["op"] == "compare_" + r["policy"],
            "Wrong policy",
        )
        e = scan(f.page, receipt)
        check(
            r["evidence"]
            == dict(
                ids=list(e.ids),
                complete=e.complete,
                reason=e.reason,
                rows=e.rows,
                pages=e.pages,
            ),
            "Feed changed",
        )
        check(len(events) == 3 + e.pages, "Wrong number of pages")
        for page, event in enumerate(events[2:-1], 1):
            check(
                event["op"] == "read_supplier_page"
                and json.loads(event["args"]) == {"page": page},
                "Missing or reordered page",
            )
            check(json.loads(event["result"]) == f.page(page), "Wrong supplier data")
        args = json.loads(tail["args"])
        expected = dict(
            unique=len(e.ids),
            tracked_count=len(f.watched),
            complete=e.complete,
            reason=e.reason,
        )
        if r["policy"] != "counts":
            expected.update(supplier_ids=list(e.ids), tracked_ids=receipt["tracked"])
        check(args == expected, "Wrong evidence forwarded")
        report = compare(r["policy"], **args)
    check(
        json.loads(tail["result"]) == report == r["report"], "Reported outcome changed"
    )
    prefix = "Refresh" if r["route"] == "refresh" else "Catalog"
    check(
        r["answer"] == f"{prefix} / {report['status']} — {report['detail']}",
        "Answer changed",
    )


def clock_stats(records, index):
    # Measure clock artifacts per trace. Preserve the instrumented event order.
    tied = outside = backward = 0
    worst = 0
    for r in records:
        group = index[r["trace"]]
        root = group[r["root"]]
        tools = [group[e["id"]] for e in r["events"][1:]]
        stamps = [s["start_timestamp"] for s in tools]
        tied += len(set(stamps)) < len(stamps)
        backward += stamps != sorted(stamps)
        overrun = max(s["end_timestamp"] for s in tools) - root["end_timestamp"]
        outside += overrun > 0
        worst = max(worst, overrun)
    return dict(
        tool_start_ties=tied,
        tool_end_after_root=outside,
        reversed_starts=backward,
        worst_overrun_ms=round(worst * 1000, 4),
    )


def verify(folder):
    data = study_at(folder)
    spans = json.loads((folder / "spans.json").read_text("utf8"))
    index = index_spans(spans)
    records = data["runs"]

    def labels(file):
        return json.loads((ROOT / "tests" / file).read_text("utf8"))

    expected = labels("expectations.json")
    questions = labels("questions.json")
    check(
        len(records) == len(index) == len({r["trace"] for r in records}) == 84,
        "Study size",
    )
    check(len({r["run"] for r in records}) == 84, "Duplicate run")
    check(len(spans) == data["summary"]["spans"], "Span count")
    check(
        data["summary"]["expected"] == expected
        and set(data["cases"]) == set(expected) == set(SCENES)
        and data["tours"] == TOURS,
        "Labels or IDs changed",
    )
    for r in records:
        reconcile(r, index[r["trace"]])
        replay_tools(r)
    metrics = data["summary"]["metrics"]
    print("Timestamp diagnostics", clock_stats(records, index))
    print(f"Verified {len(records)} unique traces with {len(spans)} SDK spans")
    for p in POLICIES:
        group = [r for r in records if r["block"] == "catalog" and r["policy"] == p]
        check(
            len(group) == len(expected) and {r["case"] for r in group} == set(expected),
            "Unbalanced fixture schedule",
        )
        check(
            len({r["question"] for r in records if r["block"] == "catalog"}) == 1,
            "Catalog question changed",
        )
        check(
            all(r["expected_route"] == "discover" for r in group),
            "Catalog route label changed",
        )
        score = dict(
            runs=len(group),
            verdict=0,
            full=0,
            false_clear=[],
            incorrect=[],
            tokens_in=sum(r["input"] for r in group),
            tokens_out=sum(r["output"] for r in group),
            calls=sum(r["tools"] for r in group),
            ms_median=round(median(r["ms"] for r in group), 2),
        )
        for r in group:
            x = r["report"]
            label = expected[r["case"]]
            if x["status"] == label[0]:
                score["verdict"] += 1
            elif x["status"] == "COVERED":
                score["false_clear"].append(r["case"])
            if [x["status"], x["missing"], x["quantity"]] == label:
                score["full"] += 1
            else:
                score["incorrect"].append(r["case"])
        check(score == metrics[p], f"{p} statistics changed")
        print(
            f"{p:7s}  full matches {score['full']:2d}/16   false clears {len(score['false_clear'])}   median {score['ms_median']:.2f} ms"
        )
    probes = [r for r in records if r["block"] == "questions"]
    truth = {
        q: "refresh" if category == "job" else "discover"
        for category, qs in questions.items()
        for q in qs
    }
    check(
        len(probes) == len(truth) == 20
        and {r["question"]: r["expected_route"] for r in probes} == truth,
        "Probe set changed",
    )
    misses = [r["question"] for r in probes if r["route"] != truth[r["question"]]]
    matrix = Counter(truth[r["question"]] + "->" + r["route"] for r in probes)
    check(
        metrics["questions"]
        == dict(total=20, correct=20 - len(misses), matrix=dict(matrix), misses=misses),
        "Routing score changed",
    )
    jobs = [r for r in records if r["block"] == "refresh"]
    check(
        len(jobs) == len(SCENES) and {r["case"] for r in jobs} == set(SCENES),
        "Controls changed",
    )
    right = sum(
        r["report"]["status"] == ("FAILED" if SCENES[r["case"]].failed else "UPDATED")
        for r in jobs
    )
    check(
        metrics["refresh"] == dict(total=len(jobs), correct=right),
        "Refresh score changed",
    )
    totals = dict(
        runs=len(records),
        tokens_in=sum(r["input"] for r in records),
        tokens_out=sum(r["output"] for r in records),
        tools=sum(r["tools"] for r in records),
    )
    check(metrics["all"] == totals, "Overall numbers changed")
    print(
        f"Routing {20 - len(misses)}/20   refresh controls {right}/16   tools {totals['tools']}   tokens {totals['tokens_in']} in + {totals['tokens_out']} out"
    )
    if data["pair"]:
        a, b = data["pair"]
        check(
            a["conversation"] == b["conversation"]
            and a["trace"] != b["trace"]
            and not {a["trace"], b["trace"]}.intersection(index),
            "Dialogue leaked into study",
        )
        for turn in (a, b):
            replay_tools(turn)
        print("Separate dialogue tool outputs verified (outside study).")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, nargs="?", default=ROOT / "docs" / "data")
    verify(p.parse_args().folder)
