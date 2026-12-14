# TourScope

[![Four updated. One missed. A K5 ferry ticket covers the K4 tram.](docs/cover.png)](https://cyber6058.github.io/tour-scope/)

**[Try the replay](https://cyber6058.github.io/tour-scope/)** · [Watch 76 seconds](https://cyber6058.github.io/tour-scope/?video=1) · [Read the DEV submission](https://dev.to/cyber6058/my-agent-missed-the-ferry-sentry-showed-me-where-k5-vanished-32b0) · [Transcript](docs/demo.txt) · [Sentry captures](docs/evidence/) · [Verify the results](#verify-the-results)

A price tracker refreshed every tour on its watchlist. The supplier replaced a harbor tram with an island ferry. Both lists still contained four offers.

TourScope is a small, read-only agent for travel inventory checks. It separates “Did the scheduled checks succeed?” from “Have we missed anything the supplier sells?” The [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02) prompted this experiment. The model calls and traces are real. Every offer, receipt and feed failure is synthetic.

## Try the failure

The public replay requires no login. The **Run agent** form is available with [local inference](#run-it-locally). The video uses edited captures from local runs and shows the corresponding failure in a separate recorded Sentry experiment.

1. [Compare totals](https://cyber6058.github.io/tour-scope/?case=swap&rule=counts). Open **Inspect the trace**. The [page two result](docs/evidence/page.jpg) contains `K5`. The [comparison input](docs/evidence/count-input.jpg) contains two fours, a completion flag and a stop reason. The IDs have vanished.
2. [Pass the IDs](https://cyber6058.github.io/tour-scope/?case=swap&rule=ids). The ferry reappears. Then [lose the last page](https://cyber6058.github.io/tour-scope/?case=timeout&rule=ids). The agent confidently says everything is covered.
3. [Require a complete scan](https://cyber6058.github.io/tour-scope/?case=timeout&rule=proof). Now the answer is unknown. [Put K5 on the first page twice](https://cyber6058.github.io/tour-scope/?case=witness&rule=proof). Its two departures prove at least one unwatched tour, even after the same timeout.

The key question is which claims the tool's input can support.

| Current supplier IDs outside the watchlist | One complete, valid snapshot | Scan interrupted |
| --- | --- | --- |
| None seen | Covered | Unknown |
| One or more seen | Gap, exact distinct count | Gap, minimum distinct count |

Coverage means every supplier offer is watched. A retired ID on the watchlist is allowed. Labels reflect a single snapshot and assume stable IDs. An incomplete, stale or mixed snapshot cannot certify coverage.

## What ran

[Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) runs on four CPU threads via [llama-cpp-python](https://github.com/abetlen/llama-cpp-python) and [llama.cpp](https://github.com/ggml-org/llama.cpp). One greedy ChatML completion picks `refresh` or `discover` under a small grammar. The [prompt](tourscope/agent.py) contains six examples. It gets the user's question without the case, catalog or expected answer. The [Python tools](tourscope/feed.py) execute the selected investigation and produce the final claim. They never update prices, book travel or contact a real supplier.

```text
invoke_agent TourScope
  chat Qwen2.5-1.5B-Instruct-Q4_K_M
  read_watchlist
  refresh  → inspect_refresh
  discover → read_supplier_page × 1…8 → compare_counts | compare_ids | compare_proof
```

[Manual Sentry instrumentation](tourscope/tracing.py) wraps the real calls in `gen_ai.invoke_agent`, `gen_ai.chat` and `gen_ai.execute_tool` spans. The chat span includes model, messages, route and token counts reported by llama.cpp. Tool spans carry arguments and results. The root records the final claim. The model never has to regenerate the ID list.

## What changed

Each comparison saw the same [16 fixtures](tourscope/feed.py), the same discovery question and the same model. The starting rule rotated across cases. A full match requires the expected verdict, ID list **and** degree of certainty. A false clear is a `COVERED` verdict where a gap or an unknown was expected.

| Rule | Verdict alone | Full match | False clears | Median root | Tool calls | Input + output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Counts | 11/16 | 9/16 | 4 | 136.86 ms | 59 | 1,872 + 16 |
| IDs only | 12/16 | 11/16 | 4 | 138.13 ms | 59 | 1,872 + 16 |
| IDs + proof | 16/16 | 16/16 | 0 | 140.03 ms | 59 | 1,872 + 16 |

The middle rule fixes substitutions and ignores completeness. **All four false clears moved** from `swap, replaced, unseen, less` to `timeout, old, mixed, silent`. [Replay each cell](https://cyber6058.github.io/tour-scope/#results). These are three deliberately constructed alternatives. Adding a set difference does not require removing the completeness check.

The primary study also has 16 refresh controls and [20 separate routing questions](tests/questions.json). The model chose the expected route on 20/20 of those short English prompts. In all, [84 invocations](docs/evidence/catalog-study.jpg) made 84 model calls and 269 tool calls, consuming 9,844 input and 84 output tokens. One local warm-up was excluded. The timings include local inference with prefix reuse and in-memory tool execution. Model loading, telemetry flushing and supplier network latency are outside the measurement. A timeout is a simulated return value. Local CPU inference incurred no hosted inference fees. Electricity and hardware costs were unmeasured.

These small designed cases expose failure modes. They cannot estimate error rates for real suppliers or general language understanding.

### A second failure in the timeline

Sentry displayed page two above page one on the [original run](docs/evidence/count-output.jpg). All four tool spans had the same start offset of +130.100 ms. The SDK receipts show 81/84 traces with tied tool starts and 32/84 with a tool ending after its parent, by up to 0.848 ms. This happened on the test Windows system with CPython 3.12.10, [Sentry SDK 3.1.0](https://github.com/getsentry/sentry-python/blob/3.1.0/sentry_sdk/traces.py) and very short synchronous tools.

I kept the original spans intact. For a new run, `TraceClock` anchors UTC once per invocation and uses elapsed `perf_counter_ns()` for each start and end. `tour.step` preserves call order when a display rounds timestamps. There are no extra delays. The [repeat](docs/evidence/clock-check.jpg) had zero ties and zero overruns. All 84 pairs agreed on inputs, routes, token counts, tool payloads and answers. The repeat tests timing integrity. Different elapsed times between batches do not establish a speedup.

| Follow a trace | ID or conversation | Evidence |
| --- | --- | --- |
| Original false clear | `2602cfe251774327b322f7f080d5aaf4` | [Chat](docs/evidence/model.jpg) · [Page 2](docs/evidence/page.jpg) · [Input](docs/evidence/count-input.jpg) · [Output](docs/evidence/count-output.jpg) |
| Completed scan | `9fcc3fb17dca4360a487bf2cd202d8df` | [Both ID sets](docs/evidence/proof-input.jpg) · [Exact result](docs/evidence/proof-output.jpg) |
| Clock repeat, same error | `ea49dbb81ad946eab2b64112bce83053` | [Chronological tools](docs/evidence/order.jpg) |
| Partial scan, known gap | `3a8f24d62e834d10ae562a4ce6b6c904` | [Minimum result](docs/evidence/witness.jpg) |
| Two questions, outside both studies | `check-e4c056618bd84891` | [Sentry Conversations](docs/evidence/conversation.jpg) |

## Verify the results

With Python 3.11+ from the project root, these commands need only the standard library. The first checks both studies and pairs all 84 runs. The second serves the replay on loopback. You can also open `docs/index.html` directly.

```sh
python compare_clocks.py
python serve.py
```

The [baseline](docs/data/spans.json) and [repeat](docs/data/aligned/spans.json) contain 437 spans each. They are sanitized receipts from the SDK's `before_send_span` hook, captured as the studies ran. The [screenshots](docs/evidence/) show the Sentry UI. The [verifier](verify.py) joins receipts to replay rows by trace and span IDs, checks parents, usage and payloads, replays the deterministic tools and scores the answers against the [prewritten labels](tests/expectations.json). A separate [two-turn conversation](dialogue.py) uses independent traces with one conversation ID and 235 tokens.

## Run it locally

Tested with 64-bit Python 3.12 on Windows. Use a fresh virtual environment. The model download is about 1.12 GB. The downloader checks a pinned revision, size and SHA-256. A build toolchain is needed if no matching CPU wheel is available.

```sh
python -m venv .venv
# Activate with .\.venv\Scripts\Activate.ps1 on Windows or source .venv/bin/activate on POSIX.
python -m pip install -r requirements.txt --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
python -m unittest discover -s tests
python get_model.py
python serve.py --live
```

Open the printed `127.0.0.1` URL, including `?local=1`. Type a short English question, then choose **Run agent**. The top bar distinguishes recorded replays from live results. Try these CLI runs in the same environment.

```sh
python -m tourscope --case swap --policy all
python -m tourscope --case swap --health --policy proof
python -m tourscope --case timeout --policy proof
python -m tourscope --case witness --policy proof --ask "Which tours did we miss?"
python dialogue.py
```

The [tests](tests/) include all 256 subsets of the eight synthetic IDs with both a clean end and a timeout. The SDK tests use a small routing stand-in so they run without weights. **All published study rows use real Qwen calls.**

### Reproduce both batches

Use new output directories on each attempt. Timing, trace IDs and sometimes model decisions can vary by machine. The shared-clock check expects matching decisions and tool calls across batches.

```sh
python benchmark.py --clock sdk --out local/original
python benchmark.py --clock aligned --out local/repeat
python pack.py local/original local/baseline-export
python pack.py local/repeat local/repeat-export
python compare_clocks.py local/baseline-export local/repeat-export
```

### Optional Sentry delivery

The replay has no tracking script. The local server never sends traces. The CLI defaults to a null transport even if `SENTRY_DSN` is set. To reproduce one trace in your own Sentry project, set its public ingest DSN in the current process environment and run `python -m tourscope --case swap --policy proof --send`. Look for `TourScope` under AI Agents. `python dialogue.py --send` sends the two fixed turns. The benchmark also accepts `--send` and consumes tracing quota.

The send path accepts built-in synthetic examples only. It includes the demo prompt, synthetic tool inputs and outputs, model usage, timing and generated correlation IDs. Custom `--ask` text stays local. Use a separate project and keep credentials out of Git.

## Credits

Built for this challenge with assistance from OpenAI Codex for implementation, tests, visuals and writing. The project uses the [Qwen model](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF), llama.cpp, llama-cpp-python and the [Sentry Python SDK](https://github.com/getsentry/sentry-python). The Sentry captures show the service's own interface. The travel illustrations and music were created for this demo. The video was encoded with [FFmpeg](https://ffmpeg.org/). DM Sans, Fraunces and IBM Plex Mono are bundled via Fontsource under their respective [SIL Open Font Licenses](docs/fonts/).
