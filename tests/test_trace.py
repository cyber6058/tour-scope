"""Real Sentry SDK, no network. A test double keeps model weights optional in CI."""

import contextlib
import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from dialogue import pair
from tourscope.__main__ import main
from tourscope.agent import DISCOVERY, HEALTH, run
from tourscope.feed import SCENES, Feed
from tourscope.tracing import Offline, TraceBook


class FixedRouter:
    name = "test-only"

    def reply(self, system, user, options):
        return {
            "choice": "refresh" if user == HEALTH else "discover",
            "input": 11,
            "output": 1,
            "finish": "stop",
        }


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.book = TraceBook()
        self.model = FixedRouter()
        self.addCleanup(self.book.finish)

    def test_token_and_parent_contract(self):
        row = run(self.model, self.book, SCENES["swap"], DISCOVERY)
        spans = self.book.get(row["trace"])
        attrs = [s["attributes"] for s in spans]
        self.assertEqual(len(spans), 6)
        chat = next(a for a in attrs if a["gen_ai.operation.name"] == "chat")
        self.assertEqual(chat["gen_ai.usage.input_tokens"], 11)
        self.assertEqual(chat["gen_ai.usage.output_tokens"], 1)
        self.assertEqual(chat["gen_ai.usage.total_tokens"], 12)
        self.assertEqual(
            sum(a["gen_ai.operation.name"] == "execute_tool" for a in attrs), 4
        )
        self.assertEqual(
            {s["parent_span_id"] for s in spans if not s["is_segment"]}, {row["root"]}
        )
        self.assertEqual(
            {a["gen_ai.conversation.id"] for a in attrs}, {row["conversation"]}
        )
        self.assertTrue(all(s["end_timestamp"] >= s["start_timestamp"] for s in spans))
        for key in (
            "server_name",
            "sentry.server_name",
            "process.command_args",
            "host.name",
            "user.ip",
        ):
            self.assertTrue(all(key not in a for a in attrs))

    def test_input_loss_is_visible_on_the_real_tool_boundary(self):
        v0, v2 = [
            run(self.model, self.book, SCENES["swap"], DISCOVERY, policy)
            for policy in ("counts", "proof")
        ]
        self.assertEqual(json.loads(v0["events"][-2]["result"])["rows"], ["K5"])
        self.assertNotIn("supplier_ids", json.loads(v0["events"][-1]["args"]))
        self.assertIn("K5", json.loads(v2["events"][-1]["args"])["supplier_ids"])
        self.assertEqual(v0["input"], v2["input"])
        self.assertEqual(v0["tools"], v2["tools"])

    def test_independent_turns_share_only_the_conversation(self):
        first, second = pair(self.model, self.book)
        self.assertEqual(first["conversation"], second["conversation"])
        self.assertNotEqual(first["trace"], second["trace"])
        self.assertNotEqual(first["run"], second["run"])
        self.assertIsNone(first["evidence"])
        self.assertEqual(first["report"]["status"], "UPDATED")
        self.assertEqual(second["report"]["missing"], ["K5"])

    def test_offline_uses_a_null_transport_even_with_a_dsn_in_environment(self):
        import sentry_sdk

        with patch.dict(
            "os.environ", {"SENTRY_DSN": "https://example@example.invalid/1"}
        ):
            other = TraceBook()
            self.addCleanup(other.finish)
            self.assertIsInstance(sentry_sdk.get_client().transport, Offline)

    def test_custom_questions_never_reach_cloud_path(self):
        with (
            patch("sys.argv", ["tourscope", "--ask", "example", "--send"]),
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            main()
        cloud = SimpleNamespace(cloud=True)
        with self.assertRaises(ValueError):
            run(self.model, cloud, SCENES["swap"], "unlisted")
        with self.assertRaises(ValueError):
            run(self.model, cloud, Feed("swap", "", ()), DISCOVERY)
        with self.assertRaises(ValueError):
            TraceBook("http://untrusted.invalid/1")
        with self.assertRaises(ValueError):
            TraceBook("https://123@o123.ingest.us.sentry.io.invalid/1")

    def test_detached_or_duplicate_records_fail(self):
        first = run(self.model, self.book, SCENES["match"], DISCOVERY)
        self.book.rows[0]["parent_span_id"] = "bad"
        with self.assertRaisesRegex(RuntimeError, "Detached"):
            self.book.get(first["trace"])
        self.book.rows.append(self.book.rows[0])
        with self.assertRaisesRegex(RuntimeError, "Duplicate"):
            self.book.get(first["trace"])
