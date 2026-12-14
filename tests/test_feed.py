"""Business invariants. No model, network or Sentry account required."""

import json
import unittest
from itertools import combinations, permutations
from pathlib import Path

from tourscope.feed import (
    SCENES,
    WATCH,
    Feed,
    Page,
    compare,
    receipt_result,
    scan,
    sheet,
    timeout,
)

LABELS = json.loads(Path(__file__).with_name("expectations.json").read_text("utf8"))


def assess(feed, policy="proof", budget=8):
    receipt = feed.receipt()
    e = scan(feed.page, receipt, max_pages=budget)
    args = dict(
        unique=len(e.ids),
        tracked_count=len(feed.watched),
        complete=e.complete,
        reason=e.reason,
    )
    if policy != "counts":
        args.update(supplier_ids=e.ids, tracked_ids=feed.watched)
    result = compare(policy, **args)
    return [result["status"], result["missing"], result["quantity"]]


class CatalogTests(unittest.TestCase):
    def test_reference_decisions(self):
        self.assertSetEqual(set(SCENES), set(LABELS))
        for key, feed in SCENES.items():
            with self.subTest(key=key):
                self.assertEqual(assess(feed), LABELS[key])

    def test_failure_moved_between_policies(self):
        for policy, expected in (
            ("counts", {"swap", "replaced", "unseen", "less"}),
            ("ids", {"timeout", "old", "mixed", "silent"}),
            ("proof", set()),
        ):
            self.assertEqual(
                {
                    k
                    for k, f in SCENES.items()
                    if assess(f, policy)[0] == "COVERED" and LABELS[k][0] != "COVERED"
                },
                expected,
            )

    def test_totals_alone_are_indistinguishable(self):
        self.assertEqual(
            assess(SCENES["match"], "counts"), assess(SCENES["swap"], "counts")
        )
        self.assertNotEqual(assess(SCENES["match"]), assess(SCENES["swap"]))

    def test_order_page_split_and_repeated_departures(self):
        for order in permutations(("K1", "K2", "K3", "K5")):
            for at in range(1, len(order)):
                f = Feed(
                    "split",
                    "",
                    (Page(order[:at], True), Page(order[at - 1 :] * 2, False)),
                )
                self.assertEqual(assess(f), LABELS["swap"])

    def test_finite_catalog_property(self):
        # All 256 subsets of eight known IDs, both end markers.
        ids = tuple("K" + str(i) for i in range(1, 9))
        for size in range(9):
            for rows in combinations(ids, size):
                new = [key for key in rows if key not in WATCH]
                ended = Feed("done", "", (Page(rows, False),))
                prefix = Feed("prefix", "", (Page(rows, True), timeout()))
                self.assertEqual(
                    assess(ended),
                    ["GAP", new, "exact"] if new else ["COVERED", [], "none"],
                )
                self.assertEqual(
                    assess(prefix),
                    ["GAP", new, "minimum"] if new else ["UNKNOWN", [], "unknown"],
                )

    def test_missing_page_and_empty_inventory_are_distinct(self):
        self.assertEqual(assess(SCENES["silent"])[0], "UNKNOWN")
        self.assertEqual(assess(SCENES["empty"])[0], "COVERED")

    def test_update_failure_is_independent_of_coverage(self):
        for key, job, scope in [
            ("swap", "UPDATED", "GAP"),
            ("partial", "FAILED", "COVERED"),
        ]:
            self.assertEqual(receipt_result(SCENES[key].receipt())["status"], job)
            self.assertEqual(assess(SCENES[key])[0], scope)

    def test_reject_stale_page_but_retain_fresh_witness(self):
        feed = Feed("drift", "", (sheet("15", True), sheet("8", False, "YESTERDAY")))
        self.assertEqual(assess(feed), ["GAP", ["K5"], "minimum"])
        self.assertEqual(assess(SCENES["old"]), ["UNKNOWN", [], "unknown"])

    def test_invalid_record_and_exhausted_budget(self):
        for invalid in ("", "   ", None, " K1", 4):
            feed = Feed("bad", "", (Page(("K1", invalid), False),))
            self.assertEqual(assess(feed), ["UNKNOWN", [], "unknown"])
        self.assertEqual(assess(SCENES["swap"], budget=1)[0], "UNKNOWN")
        self.assertEqual(assess(SCENES["edge"], budget=1), ["GAP", ["K5"], "minimum"])
        with self.assertRaises(ValueError):
            assess(SCENES["swap"], budget=0)

    def test_reject_inconsistent_arguments(self):
        kwargs = dict(
            tracked_ids=WATCH,
            tracked_count=4,
            unique=4,
            supplier_ids=WATCH,
            complete=True,
            reason="end_of_feed",
        )
        with self.assertRaises(ValueError):
            compare("counts", **kwargs)
        for patch in (
            {"unique": 3},
            {"complete": False},
            {"reason": "budget"},
            {"complete": 1},
        ):
            with self.assertRaises(ValueError):
                compare("proof", **(kwargs | patch))
