"""Sentry SDK 3.x manual GenAI spans. Offline until explicit opt-in.

The same serialization hook feeds a local receipt and (only in send mode)
the Sentry transport. Never log the user's machine name, command line or DSN.
"""

import json
import re
import threading
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter_ns

import sentry_sdk as sdk
from sentry_sdk import ai
from sentry_sdk.transport import Transport

from . import __version__

AGENT = "TourScope"


def packed(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def messages(role, x):
    return packed([{"role": role, "parts": [{"type": "text", "content": x}]}])


class Offline(Transport):
    def capture_envelope(self, envelope):
        # No network. Keep only the sanitized records captured by the SDK hook.
        return


def simplify(span):
    return span["attributes"]


class TraceClock:
    """Use one UTC anchor for a short synchronous run.

    Measure real instants, including sub-millisecond tools. No artificial delays,
    timestamp sorting or minimum duration. Step numbers survive UI rounding.
    """

    def __init__(self, mode):
        self.mode = mode
        self.utc = datetime.now(UTC)
        self.origin = perf_counter_ns()
        self.next_step = 0

    def now(self):
        return self.utc + timedelta(
            microseconds=(perf_counter_ns() - self.origin) // 1000
        )

    @contextmanager
    def span(self, name, attributes):
        if self.mode == "sdk":
            with sdk.start_span(name=name, attributes=attributes) as span:
                yield span
            return
        step = self.next_step
        self.next_step += 1
        attributes = {**attributes, "tour.clock": "aligned", "tour.step": step}
        with sdk.start_span(
            name=name, attributes=attributes, start_timestamp=self.now()
        ) as span:
            try:
                yield span
            except BaseException:
                span.status = "error"
                raise
            finally:
                span.end(end_timestamp=self.now())


class TraceBook:
    def __init__(self, dsn="", stage="local", *, clock="aligned"):
        if clock not in ("sdk", "aligned"):
            raise ValueError("Unknown clock")
        self.clock = clock
        self.rows = []
        self.lock = threading.Lock()
        self.cloud = bool(dsn)
        if dsn and not re.fullmatch(
            r"https://[0-9a-f]+@o[0-9]+\.ingest(?:\.[a-z0-9-]+)?\.sentry\.io/[0-9]+",
            dsn,
        ):
            raise ValueError("Use the project's public HTTPS Sentry ingest DSN.")
        if not re.fullmatch(r"[a-z0-9-]{1,26}", stage):
            raise ValueError("Invalid experiment label")

        def before(span, hint):
            # Explicit allowlist: no raw command arguments, hostname or runtime identifiers.
            span["attributes"] = {
                k: v
                for k, v in span["attributes"].items()
                if k.startswith(("gen_ai.", "tour."))
                or k
                in {
                    "sentry.op",
                    "sentry.origin",
                    "sentry.sdk.name",
                    "sentry.sdk.version",
                    "sentry.release",
                    "sentry.environment",
                    "sentry.segment.name",
                    "sentry.segment.id",
                    "sentry.trace_lifecycle",
                    "sentry.platform",
                    "sentry.segment.name.source",
                }
            }
            with self.lock:
                self.rows.append(json.loads(packed(span)))
            return span

        self.guard = sdk.init(
            dsn=dsn or "https://local@example.invalid/1",
            **({} if dsn else {"transport": Offline}),
            traces_sample_rate=1.0,
            auto_enabling_integrations=False,
            default_integrations=False,
            send_client_reports=False,
            environment=stage,
            release="tourscope@" + __version__,
            server_name="synthetic",
            before_send_span=before,
            before_send=lambda event, hint: None,
            data_collection={"gen_ai": {"inputs": False, "outputs": False}},
        )

    def get(self, trace):
        rows = sorted(
            [x for x in self.rows if x["trace_id"] == trace],
            key=lambda x: x["start_timestamp"],
        )
        if len(rows) < 3:
            raise RuntimeError("Missing Sentry spans")
        root = [s for s in rows if s.get("is_segment")]
        if (
            len(root) != 1
            or simplify(root[0])["gen_ai.operation.name"] != "invoke_agent"
        ):
            raise RuntimeError("Not one agent per trace")
        if len({s["span_id"] for s in rows}) != len(rows):
            raise RuntimeError("Duplicate spans")
        if any(
            s.get("parent_span_id") != root[0]["span_id"]
            for s in rows
            if s is not root[0]
        ):
            raise RuntimeError("Detached child span")
        return rows

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.rows, indent=2, ensure_ascii=False), encoding="utf8"
        )

    def finish(self):
        sdk.flush(timeout=30)


@contextmanager
def run_trace(scene, policy, question, run_id, *, conversation=None, clock):
    with sdk.isolation_scope() as iso, sdk.new_scope() as scope:
        # SDK contexts can otherwise group multiple CLI runs under one trace.
        iso.set_new_propagation_context()
        scope.set_new_propagation_context()
        ai.set_conversation_id(conversation or run_id)
        attrs = {
            "sentry.op": "gen_ai.invoke_agent",
            "gen_ai.operation.name": "invoke_agent",
            "gen_ai.agent.name": AGENT,
            "gen_ai.input.messages": messages("user", question),
            "tour.fixture": scene,
            "tour.policy": policy,
            "tour.run": run_id,
        }
        with clock.span("invoke_agent " + AGENT, attrs) as root:
            yield root


class Steps:
    def __init__(self, scene, policy, clock):
        self.clock = TraceClock(clock)
        self.common = {
            "tour.fixture": scene,
            "tour.policy": policy,
            "gen_ai.agent.name": AGENT,
        }
        self.sequence = []

    def call(self, name, args, fn):
        attrs = {
            **self.common,
            "sentry.op": "gen_ai.execute_tool",
            "gen_ai.operation.name": "execute_tool",
            "gen_ai.tool.name": name,
            "gen_ai.tool.call.arguments": packed(args),
        }
        with self.clock.span("execute_tool " + name, attrs) as span:
            result = fn()
            span.set_attribute("gen_ai.tool.call.result", packed(result))
            self.sequence.append((name, span.span_id))
            if "failure" in result:
                span.set_attribute(
                    "tour.page_state",
                    result["failure"] or ("more" if result.get("more") else "end"),
                )
            for k in (
                "status",
                "complete",
                "reason",
                "quantity",
                "unique",
                "rows_seen",
                "evidence_type",
                "decision",
            ):
                if k in result:
                    span.set_attribute("tour." + k, result[k])
            if "missing" in result:
                span.set_attribute("tour.unwatched_ids", packed(result["missing"]))
            return result

    def choose(self, model, system, user, tools):
        attrs = {
            **self.common,
            "sentry.op": "gen_ai.chat",
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": "llama.cpp",
            "gen_ai.request.model": model.name,
            "gen_ai.request.temperature": 0.0,
            "gen_ai.request.max_tokens": 9,
            "gen_ai.system_instructions": system,
            "gen_ai.input.messages": messages("user", user),
        }
        with self.clock.span("chat " + model.name, attrs) as span:
            result = model.reply(system, user, tools)
            for k, v in {
                "gen_ai.response.model": model.name,
                "gen_ai.response.finish_reasons": packed([result["finish"]]),
                "gen_ai.output.messages": messages("assistant", result["choice"]),
                "gen_ai.usage.input_tokens": result["input"],
                "gen_ai.usage.output_tokens": result["output"],
                "gen_ai.usage.total_tokens": result["input"] + result["output"],
                "tour.route": result["choice"],
            }.items():
                span.set_attribute(k, v)
            self.sequence.append(("chat", span.span_id))
            return result
