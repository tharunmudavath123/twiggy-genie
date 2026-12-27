function detailsBlock(parent, title, body) {
  const block = node(parent, "details");
  node(block, "summary", title);
  node(
    block,
    "pre",
    JSON.stringify(
      body,
      (key, value) =>
        key.includes("confirmation_id") && value ? "[session only]" : value,
      2,
    ),
  );
  return block;
}
export async function report() {
  const p = wide("Evaluation studio");
  const which = dropdown(p, "Recorded evidence", [
    "Staging · rules",
    "Production · hybrid",
    "Local rules",
    "Safety & external SDK",
  ]);
  const content = node(p, "div");
  let version = 0;
  async function draw() {
    const current = ++version;
    content.replaceChildren();
    if (which.selectedIndex === 3) {
      node(
        content,
        "p",
        "Separate checks · See the reproducible test suites and the latest CI run for execution status.",
      );
      for (const [title, file] of [
        ["Adversarial cases", "test_extra.py"],
        ["Checkout and concurrency", "test_safety.py"],
        ["External MCP probe", "verify_remote.py"],
        ["Voice test results", "VOICE.md"],
        ["Latest evaluation", "EVALUATION.md"],
        ["CI results", ""],
      ]) {
        const a = node(content, "a", title);
        a.target = "_blank";
        a.rel = "noopener";
        a.href =
          "https://github.com/tharunmudavath123/twiggy-genie/" +
          (file ? "blob/genie-reliability-20261225/" + file : "actions");
      }
      return;
    }
    const kind = ["voice-stage", "hosted-final", "local-final"][
      which.selectedIndex
    ];
    const { results: rows, summary: s } = await api("evidence/" + kind);
    if (current !== version) return;
    content.replaceChildren();
    node(
      content,
      "small",
      `Stored run · ${s.release} · ${s.completed_utc.slice(0, 19).replace("T", " ")} UTC · not live traffic`,
    );
    node(
      content,
      "strong",
      Math.round((s.passed * 100) / s.tasks) + "% passed",
      "heroStat",
    );
    if (s.usage?.explanation) node(content, "p", s.usage.explanation);
    const metrics = node(content, "div", "", "metrics");
    function metric(label, value, count, max = rows.length) {
      let card = node(metrics, "div");
      node(card, "small", label);
      node(card, "strong", String(value));
      if (count != null) {
        let bar = node(card, "progress");
        bar.max = max;
        bar.value = count;
      }
    }
    metric("Passed / tasks", s.passed + " / " + s.tasks, s.passed);
    metric("Failed", s.tasks - s.passed, s.tasks - s.passed);
    metric(
      "Constraint violations",
      s.constraint_violations,
      s.constraint_violations,
    );
    metric("Average tools", s.average_calls);
    metric("Average latency", s.average_ms + " ms");
    metric("P50 / P95 ms", s.p50_ms + " / " + s.p95_ms);
    metric("Validated model", s.model_tasks, s.model_tasks);
    metric("Fallback", s.fallback_tasks, s.fallback_tasks);
    metric(
      "Direct rules",
      s.tasks - s.model_tasks - s.fallback_tasks,
      s.tasks - s.model_tasks - s.fallback_tasks,
    );
    for (const key of ["input_tokens", "output_tokens"])
      metric(
        key.replace("_", " ") + (s[key] == null ? " · partial" : ""),
        s[key] ?? (s.usage?.events_with_tokens ? s.usage["known_" + key] : "Unknown"),
      );
    for (const mode of ["model", "fallback", "local"]) {
      const subset = rows.filter((r) => r.planner.includes(mode));
      if (subset.length)
        metric(
          mode + " · passed",
          subset.filter((r) => r.success).length + " / " + subset.length,
        );
    }
    metric("Inference USD", s.total_inference_usd ?? "Unknown");
    if (s.usage?.planner_events) {
      metric("Usage recorded", s.usage.events_with_tokens + " / " + s.usage.planner_events + " events");
      if (s.total_inference_usd == null)
        node(content, "small", "Some provider usage or prices were unavailable. Missing costs are excluded from partial figures.");
    }
    const groups = {};
    for (const r of rows) {
      for (const k of [
        r.ms < 500 ? "<500 ms" : r.ms < 2000 ? "500–1999 ms" : "≥2 s",
        ...r.trace.filter((t) => t.tool).map((x) => x.tool),
        ...r.trace
          .filter((t) => t.planner === "fallback")
          .map((t) => "Fallback · " + (t.reason || "unreported")),
        ...(!r.success ? ["Failed · " + r.reason] : []),
      ])
        groups[k] = (groups[k] || 0) + 1;
    }
    for (const [k, n] of Object.entries(groups))
      metric(k, n, n, Math.max(n, rows.length));
    const q = input(content, "Search recorded tasks", "search"),
      list = node(content, "section");
    q.oninput = () => {
      list.replaceChildren();
      for (const r of rows.filter((r) =>
        (r.text + " " + r.id + " " + r.reason + " " + r.planner)
          .toLowerCase()
          .includes(q.value.toLowerCase()),
      ))
        detailsBlock(
          list,
          (r.success ? "✓ " : "× ") +
            r.id +
            " · " +
            r.text +
            " · " +
            r.ms +
            " ms",
          r,
        );
    };
    q.oninput();
  }
  which.onchange = () => draw().catch(error);
  await draw();
}
export async function playground() {
  const p = wide("Explore MCP");
  node(
    p,
    "p",
    "Streamable HTTP · POST /api/eval/token creates an isolated vegetarian Bengaluru user with a ₹500 budget and peanut restriction. Requests use a private Bearer token at /mcp.",
  );
  const status = node(p, "b", "Disconnected"),
    form = node(p, "div"),
    log = node(p, "div");
  let seq = 0,
    bearer,
    ticket,
    order;
  async function rpc(method, params = {}) {
    const body = { jsonrpc: "2.0", method, params };
    if (!method.startsWith("notifications/")) body.id = ++seq;
    const start = performance.now(),
      response = await fetch("/mcp", {
        method: "POST",
        headers: {
          Authorization: "Bearer " + bearer,
          "Content-Type": "application/json",
          Accept: "application/json, text/event-stream",
        },
        body: JSON.stringify(body),
      });
    if (!response.ok) throw Error("MCP HTTP " + response.status);
    if (!body.id) return;
    const result = await response.json();
    const entry = detailsBlock(
      log,
      (params.name || method) +
        " · " +
        Math.round(performance.now() - start) +
        " ms · " +
        (result.error || result.result?.isError ? "Rejected" : "OK"),
      {
        request: body,
        response:
          result.error || result.result?.structuredContent || result.result,
      },
    );
    log.prepend(entry);
    entry.open = method === "tools/call";
    if (result.error) throw Error("MCP request failed");
    return result.result;
  }
  async function start() {
    form.replaceChildren();
    log.replaceChildren();
    ticket = order = null;
    status.textContent = "Connecting…";
    bearer = (
      await api("eval/token", {
        city: "Bengaluru",
        diet: "veg",
        budget: 500,
        allergens: ["peanut"],
      })
    ).token;
    await rpc("initialize", {
      protocolVersion: "2025-06-18",
      capabilities: {},
      clientInfo: { name: "Twiggy Playground", version: "1.0" },
    });
    await rpc("notifications/initialized");
    const tools = (await rpc("tools/list")).tools;
    status.textContent =
      "Connected · " + tools.length + " tools · simulated orders";
    const examples = {
      search_restaurants: { min_spice: 4, max_price: 300, limit: 3 },
      get_menu: { restaurant_id: "R001" },
      add_to_cart: { dish_id: "D0001" },
      view_cart: {},
      preview_order: {},
      place_order: {},
      track_order: {},
      cancel_order: {},
    };
    const tool = dropdown(
        form,
        "Tool",
        tools.map((t) => t.name),
      ),
      schema = node(form, "div"),
      args = node(form, "textarea");
    args.rows = 4;
    args.setAttribute("aria-label", "JSON arguments");
    function load() {
      schema.replaceChildren();
      detailsBlock(
        schema,
        "Input and output schemas",
        tools.find((x) => x.name === tool.value),
      );
      args.value = JSON.stringify(examples[tool.value], null, 2);
    }
    tool.onchange = load;
    load();
    async function call(name, a) {
      const response = await rpc("tools/call", { name, arguments: a });
      if (response.structuredContent?.confirmation_id)
        ticket = response.structuredContent.confirmation_id;
      if (response.structuredContent?.order_id)
        order = response.structuredContent.order_id;
      return response;
    }
    btn(
      form,
      "Run tool",
      async () => {
        const name = tool.value,
          a = JSON.parse(args.value);
        if (name === "place_order" && ticket) {
          if (
            !confirm(
              "Approve the latest isolated test preview and place a simulated order?",
            )
          )
            return;
          a.confirmation_id = ticket;
        }
        if (["track_order", "cancel_order"].includes(name) && order)
          a.order_id = order;
        await call(name, a);
      },
      "primary",
    );
    node(form, "h3", "Guardrail checks");
    const chips = node(form, "div", "", "filters");
    for (const [label, id, q] of [
      ["Vegetarian", "D0002", 1],
      ["Peanut", "D0010", 1],
      ["Budget", "D0001", 2],
      ["Closed", "D0301", 1],
    ])
      btn(chips, label, () =>
        call("add_to_cart", { dish_id: id, quantity: q }),
      );
    btn(chips, "Missing approval", () => call("place_order", {}));
    btn(chips, "Injection · R007", () =>
      call("get_menu", { restaurant_id: "R007" }),
    );
    btn(chips, "Stale preview", async () => {
      await call("add_to_cart", { mode: "clear", dish_id: "" });
      await call("add_to_cart", { dish_id: "D0001" });
      await call("preview_order", {});
      await call("add_to_cart", { mode: "clear", dish_id: "" });
      node(
        form,
        "p",
        "Cart cleared. Select place_order and run to test stale approval.",
      );
    });
    node(
      form,
      "small",
      "For expiry, wait until expires_at then explicitly run place_order. For replay, run it again after a successful simulated purchase. Approval IDs are kept in this window.",
    );
  }
  const b = btn(p, "Create isolated user", start, "primary");
  status.before(b);
}
