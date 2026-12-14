"""Adversarial checks against the public, reviewed replay. No API or model needed."""

import copy
import json
import unittest

from compare_clocks import DATA, comparable
from verify import clock_stats, index_spans, reconcile, replay_tools, study_at


class PublicEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = study_at(DATA)
        cls.index = index_spans(json.loads((DATA / "spans.json").read_text("utf8")))
        cls.row = next(
            r
            for r in cls.data["runs"]
            if r["case"] == "swap" and r["policy"] == "counts"
        )

    def test_first_pass_coarse_clock_is_a_measured_fact(self):
        facts = clock_stats(self.data["runs"], self.index)
        self.assertEqual(
            (facts["tool_start_ties"], facts["tool_end_after_root"]), (81, 32)
        )
        for r in self.data["runs"]:
            reconcile(r, self.index[r["trace"]])
            replay_tools(r)

    def test_aligned_replay_preserves_calls_and_marks_order(self):
        other = DATA / "aligned"
        aligned = study_at(other)
        index = index_spans(json.loads((other / "spans.json").read_text("utf8")))
        facts = clock_stats(aligned["runs"], index)
        self.assertEqual(
            (facts["tool_start_ties"], facts["tool_end_after_root"]), (0, 0)
        )
        for left, right in zip(self.data["runs"], aligned["runs"], strict=True):
            self.assertEqual(comparable(left), comparable(right))
            reconcile(right, index[right["trace"]])
            replay_tools(right)
        first = aligned["runs"][0]
        broken = copy.deepcopy(index[first["trace"]])
        broken[first["events"][-1]["id"]]["attributes"]["tour.step"] = 999
        with self.assertRaisesRegex(ValueError, "step differs"):
            reconcile(first, broken)

    def test_reject_changed_token_count(self):
        r = self.row
        with self.assertRaisesRegex(ValueError, "Token"):
            reconcile(r | {"input": 999}, self.index[r["trace"]])

    def test_reject_changed_tool_request(self):
        r = copy.deepcopy(self.row)
        r["events"][-1]["args"] = "{}"
        self.assertNotEqual(comparable(r), comparable(self.row))
        with self.assertRaisesRegex(ValueError, "arguments"):
            reconcile(r, self.index[r["trace"]])
        with self.assertRaisesRegex(ValueError, "evidence forwarded"):
            replay_tools(r)

    def test_detect_page_inversion_even_if_timestamps_tie(self):
        r = copy.deepcopy(self.row)
        r["events"][2:4] = reversed(r["events"][2:4])
        with self.assertRaisesRegex(ValueError, "reordered page"):
            replay_tools(r)
