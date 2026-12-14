/* Read the two public receipts. Recording order comes from the Python call list. */
"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const first = window.CATALOG_STUDY,
    second = window.TOUR_STUDY;
  const { tours, cases, summary } = first,
    rules = ["counts", "ids", "proof"],
    ruleNames = ["Counts", "IDs only", "IDs + proof"];
  const escape = (value) =>
    String(value).replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  const time = (n) => n.toFixed(n < 1 ? 3 : 2) + " ms";
  const text = (id, v) => ($(id).textContent = v);
  const put = (id, v) => ($(id).innerHTML = v);
  const unique = (arr) => Array.from(new Set(arr));
  const words = {
    COVERED: "Covered",
    GAP: "Gap found",
    UNKNOWN: "Unknown",
    UPDATED: "Updated",
    FAILED: "Check failed",
  };
  const reasons = {
    end_of_feed: "End of catalog",
    simulated_timeout: "Simulated timeout",
    snapshot_mismatch: "Snapshot mismatch",
    budget: "Read limit",
    invalid_id: "Unusable ID",
  };
  const films = [
    [
      "catalog-study",
      "Original study",
      "84 agent runs and 269 tool calls in the catalog-study environment. Cost estimates are unavailable for this local model.",
    ],
    [
      "model",
      "Model & tokens",
      "2602cfe2 · One real Qwen inference used 117 input tokens and one output token.",
    ],
    [
      "page",
      "Page two",
      "2602cfe2 · The supplier tool returned K5 on the last page of the morning catalog.",
    ],
    [
      "count-input",
      "Where K5 vanished",
      "2602cfe2 · The comparator received two totals, a completion flag and a stop reason. The actual IDs are absent.",
    ],
    [
      "count-output",
      "False all-clear",
      "2602cfe2 · The totals-only rule returned COVERED with no execution errors. Notice where page two appears.",
    ],
    [
      "order",
      "Clock repaired",
      "ea49dbb8 · Same rule and false answer. The two page reads now appear in execution order in this replay.",
    ],
    [
      "proof-input",
      "IDs preserved",
      "9fcc3fb1 · Both sets reach compare_proof, including K4 on the watchlist and K5 at the supplier.",
    ],
    [
      "proof-output",
      "Exact gap",
      "9fcc3fb1 · A complete scan supports the exact answer of one unwatched tour.",
    ],
    [
      "witness",
      "A lower bound",
      "3a8f24d6 · The feed timed out after a valid K5 sighting. The result is a minimum.",
    ],
    [
      "clock-check",
      "Timing repeat",
      "The separate clock-check environment recorded the same 84 runs and 269 tool calls.",
    ],
    [
      "conversation",
      "Two questions",
      "One conversation, two independent traces and 235 tokens. The second question finds a gap after the refresh check succeeds.",
    ],
  ];
  const examples = first.runs.filter((r) => r.block === "questions");
  const state = {
    key: "swap",
    policy: "counts",
    scope: "catalog",
    clock: "sdk",
    index: -1,
    probe: -1,
    live: null,
  };
  const records = () => (state.clock === "aligned" ? second : first);
  const get = (data, key, pol, block = "catalog") =>
    data.runs.find(
      (r) => r.case === key && r.policy === pol && r.block === block,
    );
  const active = () => {
    if (state.live) return state.live;
    if (state.probe >= 0)
      return records().runs.filter((r) => r.block === "questions")[state.probe];
    const job = state.scope === "refresh";
    return get(
      records(),
      state.key,
      job ? "proof" : state.policy,
      job ? "refresh" : "catalog",
    );
  };
  const resultKind = (r) => {
    if (r.block === "refresh" || r.route === "refresh") {
      if (r.expected_route === "discover") return "other";
      return r.report.status ===
        (r.receipt.failed.length ? "FAILED" : "UPDATED")
        ? "good"
        : "other";
    }
    if (r.expected_route === "refresh") return "other";
    const [status, missing, quantity] = summary.expected[r.case];
    if (status !== "COVERED" && r.report.status === "COVERED") return "bad";
    return r.report.status === status &&
      r.report.quantity === quantity &&
      JSON.stringify(r.report.missing) === JSON.stringify(missing)
      ? "good"
      : "other";
  };
  const caseOptions = Object.keys(cases);
  put(
    "case",
    '<option value="" disabled>All 16 cases</option>' +
      caseOptions
        .map((k) => `<option value="${k}">${escape(cases[k])}</option>`)
        .join(""),
  );
  const buttons = (id, fn) => $(id).querySelectorAll("button").forEach(fn);
  function card(key, mode, info) {
    const img = `<img alt="" src="art/${key}.svg" width="240" height="116">`;
    const label = info ? `<span class="label">${info}</span>` : "";
    return `<div class="ticket ${mode}"><div class="scene">${img}<b>${key}</b>${label}</div><span class="tourName">${escape(tours[key])}</span></div>`;
  }
  function illustrate(r) {
    const refresh = r.route === "refresh",
      { tracked, failed, updated } = r.receipt,
      observed = r.evidence?.ids || [];
    const extra = observed.filter((k) => !tracked.includes(k));
    const out = tracked.filter((k) => !observed.includes(k));
    const available = [...extra];
    const columns = tracked
      .map((k) => (observed.includes(k) ? k : available.shift() || null))
      .concat(available);
    const n = columns.length;
    const watch = tracked
      .map((k) =>
        card(
          k,
          failed.includes(k) ? "missing" : "watched",
          failed.includes(k) ? "!" : "✓",
        ),
      )
      .join("");
    const top = `<div class="listHead"><h3>Watchlist</h3><span class="${failed.length ? "warn" : ""}">${updated.length}/${tracked.length} refreshed</span></div><div class="rack" style="--n:${n}">${watch}</div>`;
    if (refresh) {
      put(
        "tickets",
        top +
          `<div class="emptyFeed"><span class="micro">Supplier feed</span><strong>No catalog read</strong><span>The refresh check only sees the saved tours.</span></div>`,
      );
      return text(
        "explain",
        "A successful update says nothing about new offers.",
      );
    }
    const done = r.evidence.complete;
    const joins = columns
      .map((k, i) => {
        const match = k === tracked[i],
          label = match ? "=" : k ? "+" : done ? "−" : "?";
        return `<div class="join ${match ? "same" : k ? "diff" : "muted"}" aria-hidden="true"><i>${label}</i></div>`;
      })
      .join("");
    const bottom = columns
      .map((k, i) =>
        k
          ? card(
              k,
              extra.includes(k) ? "missing" : "",
              extra.includes(k) ? "New" : "",
            )
          : `<div class="slot"><b>${done ? "—" : "?"}</b><span>${done ? "Absent" : "Unseen"}</span></div>`,
      )
      .join("");
    const title = `<div class="listHead"><h3>Supplier catalog</h3><span class="${done ? "" : "warn"}">${observed.length} distinct · ${reasons[r.evidence.reason]}</span></div>`;
    put(
      "tickets",
      top +
        `<div class="rack joins" style="--n:${n}">${joins}</div><div class="rack" style="--n:${n}">${bottom}</div>` +
        title,
    );
    let note;
    if (!done)
      note = extra.length
        ? `${extra.join(", ")} appeared before the scan stopped. More tours could be missing.`
        : "Only current, valid pages count. Unseen tours are still possible.";
    else if (extra.length && out.length)
      note = `${extra.join(", ")} ${extra.length === 1 ? "is" : "are"} missing from the watchlist. ${out.join(", ")} ${out.length === 1 ? "is" : "are"} absent from the feed.`;
    else if (extra.length)
      note = `${r.evidence.rows} departures, ${observed.length} distinct tours. Unwatched IDs include ${extra.join(", ")}.`;
    else if (out.length)
      note =
        "Coverage asks whether every supplier ID is watched. Retired IDs are allowed.";
    else if (r.evidence.rows > observed.length)
      note = `${r.evidence.rows} departures collapse to ${observed.length} distinct tour IDs.`;
    else note = "Every current supplier ID is on the watchlist.";
    text("explain", note);
  }
  function diagnosis(r) {
    const report = r.report,
      ids = report.missing,
      kind = resultKind(r);
    if (r.route === "refresh")
      return r.receipt.failed.length
        ? `The update failed on ${r.receipt.failed.join(", ")}. Inspect the catalog separately to check for new tours.`
        : "Every saved tour refreshed. The supplier catalog has not been checked.";
    if (kind === "bad" && r.policy === "counts")
      return r.case === "swap"
        ? "The ferry replaced the tram. Matching totals hid K5 because the comparison tool received no IDs."
        : "The supplier’s total fits the watchlist, but a different tour has slipped in.";
    if (kind === "bad")
      return "No new ID appeared on the valid pages. An unfinished scan cannot support an all-clear.";
    if (kind === "other") {
      if (r.policy === "ids")
        return "The ID is real. The exact count is unsupported because a page is missing.";
      if (report.status === "UNKNOWN")
        return "The scan stopped, but K5 was already visible. Totals discarded that evidence.";
      return "The count reveals a gap. It cannot identify which tours are missing.";
    }
    if (report.status === "UNKNOWN")
      return r.evidence.reason === "snapshot_mismatch"
        ? "The feed version changed. Only pages from the current snapshot count."
        : "The scan ended early. There is no proof of a gap or of full coverage.";
    if (report.status === "GAP") {
      if (report.quantity === "minimum")
        return "K5 is enough to prove a gap. The missing page keeps the total open.";
      if (r.policy === "ids")
        return "Comparing IDs catches the new offer. Try an incomplete catalog to test this rule.";
      return `${ids.map((i) => tours[i]).join(" and ")} ${ids.length === 1 ? "is" : "are"} missing from the watchlist. The catalog ended cleanly, so the count is exact.`;
    }
    if (r.policy === "counts")
      return "This verdict matches the expected result here. A substitution can still fool this rule.";
    return "Every tour in the completed supplier scan is already being tracked.";
  }

  function next(r) {
    if (r.route === "refresh") return ["Check the catalog", r.case, "proof"];
    if (r.policy === "counts") return ["Compare IDs", r.case, "ids"];
    if (r.policy === "ids" && r.case === "swap")
      return ["Lose page two", "timeout", "ids"];
    if (r.policy === "ids") return ["Require proof", r.case, "proof"];
    if (r.case === "timeout") return ["Add one sighting", "witness", "proof"];
    if (r.case === "witness") return ["Compare all 16 cases", "results", null];
    if (r.case === "swap") return ["Lose page two", "timeout", "proof"];
    return ["Replay the swap", "swap", "counts"];
  }
  function render() {
    const r = active(),
      rule = r.policy,
      job = r.route === "refresh",
      alt = state.probe >= 0 || state.live,
      kind = resultKind(r);
    $("case").value = ["swap", "timeout", "witness"].includes(r.case)
      ? ""
      : r.case;
    buttons("featured", (b) => {
      b.setAttribute("aria-pressed", b.dataset.case === r.case);
    });
    buttons("policies", (b) => {
      b.setAttribute("aria-pressed", !job && b.dataset.policy === rule);
      b.disabled = job;
    });
    text("route", job ? "refresh" : "discover");
    text("prompt", r.question);
    text(
      "switch",
      alt
        ? "↶  Reset to the standard question"
        : job
          ? "↔  Ask about catalog coverage"
          : "↔  Ask about price updates",
    );
    illustrate(r);
    const tag = state.live
      ? kind === "bad"
        ? "False clear"
        : kind === "other"
          ? "Partial or wrong"
          : "Local result"
      : { bad: "False clear", good: "Full match", other: "Partial or wrong" }[
          kind
        ];
    put(
      "outcome",
      `<div class="verdict ${kind}"><span class="micro flag">${kind === "bad" ? "×" : kind === "good" ? "✓" : "~"} ${tag}</span><h2>${words[r.report.status]}</h2><p class="verbatim">${escape(r.report.detail)}</p></div><p class="diagnosis">${escape(diagnosis(r))}</p>`,
    );
    const [label] = next(r);
    put("advance", escape(label) + ' <span aria-hidden="true">→</span>');
    put(
      "tracename",
      `<span class="pulse" aria-hidden="true"></span> ${state.live ? "Live local run" : state.clock === "sdk" ? "Original run" : "Clock repeat"} <b>${r.trace.slice(0, 8)}</b>`,
    );
    put(
      "numbers",
      `<span><b>${time(r.ms)}</b> total</span><span><b>${r.input} in + ${r.output} out</b> tokens</span><span><b>${r.tools}</b> tools</span>`,
    );
    $("clock").disabled = !!state.live;
    $("clock").value = state.live ? "aligned" : state.clock;
    if (!state.live) text("mode", "Recorded runs");
    if (!state.live && !$("live").hidden)
      text(
        "liveState",
        "Replaying recorded evidence. Type an English question to run a new local check.",
      );
    trace();
  }
  function targetPic(r) {
    if (state.live) return "catalog-study";
    if (r.case === "swap" && r.block === "catalog") {
      if (r.policy === "proof" && state.clock === "sdk") return "proof-output";
      if (r.policy === "counts")
        return state.clock === "sdk" ? "count-output" : "order";
    }
    if (
      r.case === "witness" &&
      r.block === "catalog" &&
      r.policy === "proof" &&
      state.clock === "aligned"
    )
      return "witness";
    return state.clock === "aligned" ? "clock-check" : "catalog-study";
  }
  const pretty = {
    read_watchlist: "Read watchlist",
    inspect_refresh: "Check updates",
    read_supplier_page: "Read page",
    compare_counts: "Compare totals",
    compare_ids: "Compare IDs",
    compare_proof: "Check evidence",
    chat: "Choose route",
  };
  function trace() {
    const r = active(),
      steps = r.events;
    if (state.index < 0 || state.index >= steps.length)
      state.index = steps.length - 1;
    const aligned = state.live || state.clock === "aligned";
    const hasTie =
      unique(steps.slice(1).map((e) => e.offset)).length !== r.tools;
    text("traceId", r.trace);
    text("traceMs", `${time(r.ms)} · ${steps.length + 1} spans`);
    const entries = steps
      .map((e, i) => {
        const p =
          e.op === "read_supplier_page" ? " " + JSON.parse(e.args).page : "";
        const name = pretty[e.op] + p;
        return `<button data-event="${i}" aria-pressed="${i === state.index}"><i>${String(i + 1).padStart(2, "0")}</i><span>${name}</span><small>${time(e.ms)}</small></button>`;
      })
      .join("");
    put("events", entries);
    const e = steps[state.index],
      chat = e.op === "chat";
    const messages = chat
      ? { model: r.model, question: r.question }
      : JSON.parse(e.args);
    const output = chat
      ? { route: r.route, input_tokens: r.input, output_tokens: r.output }
      : JSON.parse(e.result);
    text("which", `${e.op}  /  ${e.id}`);
    let why = chat
      ? `The model chose ${r.route} with one constrained reply.`
      : e.op === "read_watchlist"
        ? "These are the saved tours and the result of their latest price check."
        : e.op === "read_supplier_page"
          ? output.failure
            ? "The timeout is a returned fixture value. The tool itself completed."
            : output.snapshot !== r.receipt.snapshot
              ? "This page belongs to a different snapshot and was discarded."
              : `Page ${output.number} yielded ${output.rows.length} departures. ${output.more ? "Another page is required." : "This page carries the end marker."}`
          : e.op === "inspect_refresh"
            ? "The update receipt alone answers the refresh question."
            : diagnosis(r);
    text("why", why);
    const box = (title, data) =>
      `<section><h3>${title}</h3><pre>${escape(JSON.stringify(data, null, 2).replace(/\[\n(?:\s+"K\d",?\n)+\s+\]/g, (m) => m.replace(/\s+/g, " ").replace("[ ", "[").replace(" ]", "]")))}</pre></section>`;
    put(
      "json",
      box(chat ? "Model request" : "Arguments", messages) +
        box(chat ? "Model output" : "Tool result", output),
    );
    text(
      "timeNote",
      `${aligned ? "Shared clock" : "SDK clock"} · Start +${e.offset.toFixed(3)} ms. ${hasTie ? "Some starts tie. Steps follow the recorded call order." : "Steps follow the recorded call order."}`,
    );
    const pic = targetPic(r);
    $("evidenceLink").dataset.picture = pic;
    text(
      "evidenceLink",
      ["clock-check", "catalog-study"].includes(pic)
        ? "Open Sentry overview ↗"
        : "Open Sentry capture ↗",
    );
  }
  function go(id) {
    $(id).scrollIntoView({
      block: "start",
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "instant"
        : "smooth",
    });
  }
  let generation = 0;
  function select(
    key,
    policy,
    scope = "catalog",
    probe = -1,
    resetClock = true,
  ) {
    generation++;
    Object.assign(state, { key, policy, scope, probe, index: -1, live: null });
    if (resetClock) state.clock = "sdk";
    if ($("q")) $("q").value = "";
    render();
    if (location.protocol !== "file:") {
      const url = new URL(location.href);
      url.hash = "";
      url.searchParams.set("case", key);
      url.searchParams.set("rule", policy);
      url.searchParams.set("scope", scope);
      url.searchParams.set("clock", state.clock);
      if (probe >= 0) url.searchParams.set("probe", probe);
      else url.searchParams.delete("probe");
      history.replaceState(null, "", url);
    }
  }
  const startRule = (key) =>
    ({ swap: "counts", timeout: "ids", witness: "proof" })[key] || "proof";
  buttons(
    "featured",
    (b) =>
      (b.onclick = () => select(b.dataset.case, startRule(b.dataset.case))),
  );
  $("case").onchange = (e) => {
    if (e.target.value) select(e.target.value, startRule(e.target.value));
  };
  $("switch").onclick = () => {
    const r = active();
    select(
      r.case,
      state.policy,
      state.probe >= 0 || state.live || r.route === "refresh"
        ? "catalog"
        : "refresh",
      -1,
      false,
    );
  };
  buttons(
    "policies",
    (b) =>
      (b.onclick = () => {
        if (busy) return;
        if (state.live) {
          const q = state.live.question;
          state.policy = b.dataset.policy;
          ask(q);
        } else select(state.key, b.dataset.policy, "catalog", -1, false);
      }),
  );
  $("advance").onclick = () => {
    const [, k, p] = next(active());
    if (k === "results") go("results");
    else select(k, p);
  };
  $("clock").onchange = (e) => {
    const i = state.index;
    state.clock = e.target.value;
    select(state.key, state.policy, state.scope, state.probe, false);
    state.index = i;
    trace();
  };
  $("events").onclick = (e) => {
    const b = e.target.closest("button");
    if (b) {
      state.index = Number(b.dataset.event);
      trace();
      $("events").children[state.index].focus({ preventScroll: true });
    }
  };

  function results() {
    const m = summary.metrics;
    text("probeScore", m.questions.correct + "/20 routed correctly");
    put(
      "probeList",
      examples
        .map(
          (r, i) =>
            `<button data-probe="${i}"><b>${r.route}</b> ${escape(r.question)}</button>`,
        )
        .join(""),
    );
    buttons(
      "probeList",
      (b) =>
        (b.onclick = () => {
          select("swap", "proof", "catalog", Number(b.dataset.probe));
          go("replay");
        }),
    );
    put(
      "scores",
      rules
        .map((key, i) => {
          const s = m[key];
          return `<div class="${key}"><div class="micro">${ruleNames[i]}</div><span><strong>${s.full}</strong> / 16 full matches</span><p>${s.false_clear.length} false clears · ${s.ms_median.toFixed(2)} ms median</p></div>`;
        })
        .join(""),
    );
    put(
      "matrix",
      `<div class="matRow labels"><strong>Supplier case</strong>${ruleNames.map((n) => `<span>${n}</span>`).join("")}</div>` +
        caseOptions
          .map(
            (k) =>
              `<div class="matRow"><strong>${escape(cases[k])}</strong>${rules
                .map((pol, i) => {
                  const row = get(first, k, pol),
                    kind = resultKind(row);
                  const icon = { bad: "×", good: "✓", other: "~" }[kind];
                  const label = {
                    bad: "False clear",
                    good: "Full match",
                    other: "Other miss",
                  }[kind];
                  return `<button class="${kind}" data-key="${k}" data-rule="${pol}" aria-label="Replay ${escape(cases[k])}, ${ruleNames[i]}, ${label}, ${words[row.report.status]}"><b>${icon}</b> ${words[row.report.status]}</button>`;
                })
                .join("")}</div>`,
          )
          .join(""),
    );
    buttons(
      "matrix",
      (b) =>
        (b.onclick = () => {
          select(b.dataset.key, b.dataset.rule);
          go("replay");
        }),
    );
    const original = get(first, "swap", "counts"),
      aligned = get(second, "swap", "counts");
    const ties = (data) =>
      data.runs.filter(
        (r) => unique(r.events.slice(1).map((e) => e.offset)).length < r.tools,
      ).length;
    text(
      "clockSummary",
      `${ties(first)} of 84 runs had tied tool starts. That fell to ${ties(second)} when every step shared a clock. All 84 answers stayed the same.`,
    );
    let rows = original.events
      .slice(1)
      .map(
        (e, i) =>
          `<tr><th scope="row">${["Watchlist", "Page 1", "Page 2", "Compare"][i]}</th><td>${e.offset.toFixed(3)}</td><td>${aligned.events[i + 1].offset.toFixed(3)}</td></tr>`,
      )
      .join("");
    put(
      "times",
      `<table><caption>Tool starts in milliseconds from the root</caption><thead><tr><th scope="col">Call</th><th scope="col">Original</th><th scope="col">Shared</th></tr></thead><tbody>${rows}</tbody><tfoot><tr><th scope="row">Trace</th><td>${original.trace.slice(0, 8)}</td><td>${aligned.trace.slice(0, 8)}</td></tr></tfoot></table><span>Separate runs. The offsets show order within a run. They do not measure a speedup.</span>`,
    );
  }

  const dialog = $("viewer");
  put(
    "gallery",
    films
      .map(
        ([id, title, desc], i) =>
          `<button data-picture="${id}"><img loading="lazy" src="evidence/${id}.jpg" width="1536" height="864" alt=""><span><i>${String(i + 1).padStart(2, "0")}</i> ${title}<b aria-hidden="true">↗</b></span></button>`,
      )
      .join(""),
  );
  let picIndex = -1;
  function reveal(i) {
    picIndex = (i + films.length) % films.length;
    const [id, title, desc] = films[picIndex];
    text("modalTitle", `${picIndex + 1} / ${films.length} · ${title}`);
    put(
      "visual",
      `<a href="evidence/${id}.jpg" target="_blank" rel="noopener" aria-label="Open full-size Sentry capture"><img src="evidence/${id}.jpg" alt="${escape(desc)}"></a>`,
    );
    put(
      "legend",
      `<p>${escape(desc)}</p><div>${["count-output", "order"].includes(id) ? `<button data-picture="${id === "order" ? "count-output" : "order"}">Compare</button>` : ""}<button id="previous" aria-label="Previous image">←</button><button id="next" aria-label="Next image">→</button></div>`,
    );
    $("previous").onclick = () => reveal(picIndex - 1);
    $("next").onclick = () => reveal(picIndex + 1);
    if (!dialog.open) dialog.showModal();
  }
  document.addEventListener("click", (e) => {
    const el = e.target.closest("[data-picture]");
    if (el) {
      e.preventDefault();
      reveal(films.findIndex((f) => f[0] === el.dataset.picture));
    }
  });
  dialog.addEventListener("keydown", (e) => {
    if (picIndex < 0) return;
    if (e.key === "ArrowRight") reveal(picIndex + 1);
    if (e.key === "ArrowLeft") reveal(picIndex - 1);
  });
  dialog.querySelector(".close").onclick = () => dialog.close();
  dialog.addEventListener("click", (e) => {
    if (e.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", () => {
    picIndex = -1;
    put("visual", "");
    const page = new URL(location.href);
    if (
      page.protocol !== "file:" &&
      (page.searchParams.has("video") || page.searchParams.has("capture"))
    ) {
      page.searchParams.delete("video");
      page.searchParams.delete("capture");
      history.replaceState(null, "", page);
    }
  });
  $("watch").onclick = () => {
    picIndex = -1;
    text("modalTitle", "TourScope · Local agent run");
    put(
      "visual",
      '<video controls playsinline preload="metadata" poster="poster.jpg" aria-label="TourScope demonstration, 76 seconds" aria-describedby="legend"><source type="video/mp4" src="demo.mp4"><track src="demo.vtt" label="English" kind="captions" srclang="en"></video>',
    );
    put(
      "legend",
      '<p>Local runs on synthetic tours, edited for pacing. Sentry shows separate study runs.</p><div><a href="demo.txt" target="_blank" rel="noopener">Transcript ↗</a><a href="demo.mp4" download>MP4 ↓</a></div>',
    );
    dialog.showModal();
    if (navigator.userActivation?.isActive)
      dialog
        .querySelector("video")
        .play()
        .catch(() => {});
  };
  let busy = false;
  async function ask(q) {
    if (busy || $("live").hidden || !q.trim()) return;
    busy = true;
    const key = state.key,
      policy = state.policy,
      ticket = generation;
    const form = $("askForm");
    form.querySelector("button").disabled = true;
    form.querySelector("button").textContent = "Running…";
    text("liveState", "Running Qwen locally…");
    try {
      const answer = await fetch("/agent", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key, policy, question: q }),
      });
      if (!answer.ok)
        throw Error(
          "Cannot run the agent. Check the local server and question.",
        );
      const r = await answer.json();
      if (ticket !== generation || state.key !== key || state.policy !== policy)
        return;
      state.live = r;
      state.probe = -1;
      state.index = -1;
      text("mode", "Live local inference");
      render();
      text("liveState", "Completed on this device. No trace uploaded.");
    } catch (err) {
      if (ticket === generation) text("liveState", err.message);
    } finally {
      form.querySelector("button").disabled = false;
      form.querySelector("button").innerHTML =
        'Run agent <span aria-hidden="true">↗</span>';
      busy = false;
    }
  }
  $("askForm").onsubmit = (e) => {
    e.preventDefault();
    ask($("q").value);
  };
  function boot() {
    const query = new URLSearchParams(location.search);
    if (query.has("case") && caseOptions.includes(query.get("case")))
      state.key = query.get("case");
    state.policy = rules.includes(query.get("rule"))
      ? query.get("rule")
      : startRule(state.key);
    if (query.get("scope") === "refresh") state.scope = "refresh";
    if (query.get("clock") === "aligned") state.clock = "aligned";
    if (
      query.has("probe") &&
      /^\d{1,2}$/.test(query.get("probe")) &&
      examples[Number(query.get("probe"))]
    ) {
      state.key = "swap";
      state.policy = "proof";
      state.probe = Number(query.get("probe"));
    }
    render();
    results();
    const capture = films.findIndex((f) => f[0] === query.get("capture"));
    if (capture >= 0) reveal(capture);
    else if (query.get("video") === "1") $("watch").click();
    if (
      location.hostname === "127.0.0.1" &&
      location.protocol === "http:" &&
      query.get("local") === "1"
    ) {
      fetch("/ready")
        .then((r) => (r.ok ? r.json() : null))
        .then((r) => {
          if (r?.model === "TourScope") {
            $("live").hidden = false;
            document.body.classList.add("local");
          }
        })
        .catch(() => {});
    }
  }
  boot();
})();
