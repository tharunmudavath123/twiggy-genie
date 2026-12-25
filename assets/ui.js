const $ = (id) => document.getElementById(id);
const money = (n) => "₹" + n.toLocaleString("en-IN");
let token = sessionStorage.token,
  profile,
  cart,
  cap,
  etaLimit,
  approvedRevision,
  speaking = false,
  busy = false,
  picks = [],
  offset = 0,
  timeout,
  planner = "Local planner";
const code = location.hash.startsWith("#join=") ? location.hash.slice(6) : null;
const stages = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];
function node(root, tag, text = "", cls = "") {
  let el = document.createElement(tag);
  el.textContent = text;
  el.className = cls;
  root.append(el);
  return el;
}
function btn(root, title, fn, cls = "") {
  let b = node(root, "button", title, cls);
  b.onclick = () =>
    Promise.resolve()
      .then(() => fn(b))
      .catch(error);
  return b;
}
function error(e) {
  let message = e.message || String(e);
  if ($("modal").open) {
    $("issue").textContent = message;
    return;
  }
  clearTimeout(timeout);
  $("notice").hidden = false;
  $("notice").textContent = message;
  timeout = setTimeout(() => ($("notice").hidden = true), 5000);
}
async function api(path, body, method = body ? "POST" : "GET") {
  const r = await fetch("/api/" + path, {
    method,
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    let d = (await r.json()).detail;
    if (r.status === 401 && path !== "login") {
      delete sessionStorage.token;
      throw Error("Session expired. Reload to start again.");
    }
    throw Error(typeof d === "string" ? d : d?.[0]?.msg || "Request failed");
  }
  return path === "chat" || path === "events" ? r : r.json();
}
const tool = (name, args = {}) => api("tools/" + name, args);
function modal(title, template) {
  $("title").textContent = title;
  $("issue").textContent = "";
  let p = $("panel");
  p.replaceChildren();
  if (template) p.append($(template).content.cloneNode(true));
  if (!$("modal").open) $("modal").showModal();
  return p;
}
$("close").onclick = () => $("modal").close();
function prefs() {
  let f = modal("Delivery & food", "profile").querySelector("form");
  for (let key of ["budget", "city", "address", "diet"])
    f.elements[key].value = profile[key];
  for (let a of [
    "dairy",
    "gluten",
    "peanut",
    "tree_nut",
    "soy",
    "egg",
    "shellfish",
  ]) {
    let label = node(f.querySelector("fieldset"), "label"),
      box = node(label, "input");
    box.type = "checkbox";
    box.name = "allergens";
    box.value = a;
    box.checked = profile.allergens.includes(a);
    label.append(a.replace("_", " "));
  }
  let coords =
    profile.lat == null ? {} : { lat: profile.lat, lng: profile.lng };
  function locationLabel() {
    $("coords").textContent =
      coords.lat == null ? "City centre estimate" : "Using saved coordinates";
  }
  locationLabel();
  f.elements.city.onchange = () => {
    coords = {};
    locationLabel();
  };
  $("locate").onclick = () =>
    navigator.geolocation?.getCurrentPosition(
      (p) => {
        coords = { lat: p.coords.latitude, lng: p.coords.longitude };
        locationLabel();
      },
      () => error("Location was unavailable."),
    );
  f.onsubmit = async (e) => {
    e.preventDefault();
    const data = new FormData(f);
    try {
      await api(
        "profile",
        {
          ...Object.fromEntries(data),
          allergens: data.getAll("allergens"),
          ...coords,
        },
        "PUT",
      );
      location.reload();
    } catch (e) {
      error(e);
    }
  };
}
$("edit").onclick = $("location").onclick = prefs;
$("account").onclick = () => {
  let p = modal("Your account", "auth"),
    f = p.querySelector("form");
  node(
    p,
    "small",
    sessionStorage.member
      ? "Signed in."
      : "Guest session. Sign up to save future orders. Your guest cart will stay separate.",
  );
  f.onsubmit = async (e) => {
    e.preventDefault();
    try {
      let data = Object.fromEntries(new FormData(f));
      if (e.submitter.value === "signup") data.profile = profile;
      sessionStorage.token = (await api(e.submitter.value, data)).token;
      sessionStorage.member = "yes";
      location.reload();
    } catch (e) {
      error(e);
    }
  };
  btn(p, "Sign out", async () => {
    await api("logout", {});
    sessionStorage.clear();
    location.reload();
  });
};
$("history").onclick = async () => {
  let p = modal("Recent orders");
  try {
    let orders = await api("history");
    if (!orders.length) node(p, "p", "No orders yet.");
    for (const o of orders) {
      node(
        p,
        "strong",
        o.cart.items.map((d) => d.quantity + " × " + d.name).join(", "),
      );
      node(
        p,
        "small",
        [o.status.replaceAll("_", " "), money(o.cart.total), o.order_id].join(
          " · ",
        ),
      );
    }
    if (orders.length)
      btn(p, "Track latest order", () => {
        $("modal").close();
        send("Track order");
      });
  } catch (e) {
    error(e);
  }
};
$("results").onclick = async () => {
  let p = modal("Evaluation results");
  try {
    let report = await api("report");
    node(
      p,
      "strong",
      report.passed + " of " + report.tasks + " sample tasks passed",
    );
    for (let [k, v] of Object.entries(report).slice(2))
      node(p, "p", k.replaceAll("_", " ") + " · " + (v ?? "unknown"));
    node(
      p,
      "small",
      "Recorded local run using the rule-based planner. Includes refusals and clarifications.",
    );
  } catch (e) {
    error(e);
  }
};
async function share() {
  let p = modal("Group order");
  if (!cart.items.length) {
    node(
      p,
      "p",
      "Choose a dish first. Everyone orders from the same restaurant.",
    );
  } else {
    node(
      p,
      "p",
      "Anyone with the link can add dishes for 15 minutes. Only you can check out. Creating another link expires this one.",
    );
    btn(
      p,
      "Create invite link",
      async (b) => {
        let r = await api("share", {});
        let link = node(p, "input");
        link.readOnly = true;
        link.value = location.origin + "/#join=" + r.code;
        b.remove();
        btn(p, "Copy link", async (b) => {
          link.select();
          await navigator.clipboard.writeText(link.value);
          b.textContent = "Copied";
        });
      },
      "primary",
    );
  }
  btn(p, "Stop sharing", async () => {
    await api("share", null, "DELETE");
    $("modal").close();
  });
}
$("invite").onclick = share;
async function join() {
  const p = modal("Add to a group cart");
  const menu = await api("group", { code });
  node(p, "strong", menu.restaurant);
  node(
    p,
    "small",
    "Your diet: " +
      profile.diet +
      " · Avoiding: " +
      (profile.allergens.join(", ") || "none") +
      ". Review preferences first. The host chooses when to order.",
  );
  btn(p, "Edit my preferences", prefs);
  for (const d of menu.dishes) {
    let line = node(p, "div", "", "row"),
      desc = node(line, "div", d.name + " · " + money(d.price));
    node(
      desc,
      "small",
      "Allergens: " + (d.allergens.join(", ") || "none listed"),
    );
    btn(line, "Add", async (b) => {
      b.disabled = true;
      try {
        await api("group", { code, dish_id: d.id });
        b.textContent = "Added";
      } catch (e) {
        b.disabled = false;
        throw e;
      }
    });
  }
}
async function suggestions() {
  let hour = Number(
    new Date().toLocaleString("en-GB", {
      timeZone: "Asia/Kolkata",
      hourCycle: "h23",
      hour: "2-digit",
    }),
  );
  let [name, pattern] =
    hour < 6
      ? ["Late night", /rice|dosa|roll/i]
      : hour < 11
        ? ["Breakfast", /idli|upma|dosa|vada|paratha/i]
        : hour < 16
          ? ["Lunch", /thali|rice|biryani|salad/i]
          : hour < 19
            ? ["Evening", /chaat|puri|roll|pav/i]
            : ["Dinner", /biryani|thali|paneer|rice/i];
  $("period").textContent =
    name.toUpperCase() + "  /  " + profile.city.toUpperCase();
  $("pickTitle").textContent = name + " picks";
  let data = await tool("search_restaurants", { limit: 100 });
  let used = new Set();
  picks = data.dishes
    .sort((a, b) => Number(pattern.test(b.name)) - Number(pattern.test(a.name)))
    .filter((x) => {
      let key = x.name.split(" (")[0];
      if (used.has(key)) return false;
      used.add(key);
      return true;
    });
  renderPicks();
}
function renderPicks() {
  const p = $("picks");
  p.replaceChildren();
  if (!picks.length)
    node(p, "small", "No matching dishes. Check your preferences.");
  $("refresh").hidden = picks.length <= 3;
  for (const d of picks
    .slice(offset)
    .concat(picks.slice(0, offset))
    .slice(0, 3)) {
    let tile = node(p, "div", "", "pick"),
      row = node(tile, "div", "", "row");
    node(row, "span", d.veg_type, "tag");
    node(row, "small", "★ " + d.rating);
    node(tile, "strong", d.name);
    node(tile, "small", d.restaurant + " · " + d.eta_minutes + " min");
    row = node(tile, "div", "", "row");
    node(row, "strong", money(d.price));
    btn(row, "+", () => send("Add " + d.id, d.name)).setAttribute(
      "aria-label",
      "Add " + d.name,
    );
  }
}
$("refresh").onclick = () => {
  offset = (offset + 2) % picks.length;
  renderPicks();
};
async function refresh() {
  const next = await tool("view_cart");
  if (cart && next.revision < cart.revision) return;
  if (cart && next.revision !== cart.revision && !busy) {
    $("confirm").hidden = true;
    $("preview").hidden = false;
  }
  cart = next;
  const shield = $("shield");
  shield.hidden = !cart.items.length;
  shield.replaceChildren();
  if (cart.items.length) {
    node(shield, "strong", "Genie Safety Shield");
    const budget = Math.min(cart.budget, cap ?? cart.budget);
    for (const [key, label] of Object.entries({
      diet: "Diet matches",
      listed_allergens: "No listed conflicts",
      open: "Restaurant open",
      budget: money(cart.total) + " of " + money(budget),
    })) {
      const ok = cart.checks[key] && (key !== "budget" || cart.total <= budget);
      node(shield, "small", (ok ? "✓ " : "! ") + label, ok ? "" : "blocked");
    }
    const ok = etaLimit == null || cart.eta_minutes <= etaLimit;
    node(
      shield,
      "small",
      (ok ? "✓ " : "! ") +
        cart.eta_minutes +
        " min est. · " +
        cart.location_basis +
        (etaLimit ? " · " + etaLimit + " min limit" : ""),
      ok ? "" : "blocked",
    );
    node(
      shield,
      "small",
      approvedRevision === cart.revision
        ? "Awaiting your confirmation"
        : "Review required",
    );
    node(shield, "small", "Menu labels only. Cross-contact unknown.");
  }
  const list = $("items");
  list.replaceChildren();
  $("count").textContent = cart.items.reduce((s, x) => s + x.quantity, 0);
  $("preview").disabled = !cart.items.length;
  if (!cart.items.length) {
    const empty = node(list, "div", "", "empty");
    empty.innerHTML =
      '<svg width="76" height="70" viewBox="0 0 80 76" fill="none" stroke="#265547" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"><circle cx="40" cy="38" r="36" stroke="none" fill="#fff1dc"/><path d="M20 29h41l4 32H16z" fill="#fbd395"/><path d="M30 34V23a10 10 0 0120 0v11M31 43v2m18-2v2m-14 4q5 6 10 0M12 21l5 2m47-8-4 5"/></svg>';
    node(empty, "strong", "Your bag is empty");
    node(empty, "small", "Pick a dish or ask Genie to start.");
  }
  for (let x of cart.items) {
    const row = node(list, "div", "", "product"),
      part = node(row, "div");
    node(part, "strong", x.name);
    node(part, "small", x.restaurant + " · " + money(x.price * x.quantity));
    node(
      part,
      "small",
      "Spice " + x.spice_level + "/5 · " + x.eta_minutes + " min",
    );
    node(
      part,
      "small",
      "Allergens: " + (x.allergens.join(", ") || "none listed"),
    );
    let step = node(row, "div", "", "step");
    btn(step, "−", () =>
      send("Set " + x.id + " " + (x.quantity - 1), "Remove one " + x.name),
    );
    node(step, "span", x.quantity);
    btn(step, "+", () =>
      send("Set " + x.id + " " + (x.quantity + 1), "One more " + x.name),
    );
  }
  $("total").textContent = money(cart.total);
}
async function lines(r, fn) {
  let buf = "";
  for await (let chunk of r.body.pipeThrough(new TextDecoderStream())) {
    let parts = (buf + chunk).split("\n");
    buf = parts.pop();
    parts.forEach(fn);
  }
}
function chatLine(t, c = "") {
  const line = node($("thread"), "p", t, c);
  scroll();
  return line;
}
function scroll() {
  $("thread").scrollTop = $("thread").scrollHeight;
}
function setBusy(value) {
  busy = value;
  $("composer").setAttribute("aria-busy", String(value));
  for (const button of document.querySelectorAll(
    "#clear, #invite, #edit, #location, #composer .send, .chips button, .step button, #tracking button",
  )) {
    button.disabled = value;
  }
  $("preview").disabled = value || !cart?.items.length;
  if (value) $("status").textContent = "Updating your cart…";
  else statusLabel();
}
async function send(text, label = text) {
  if (busy || !text.trim()) return;
  setBusy(true);
  $("input").value = "";
  $("confirm").hidden = true;
  $("preview").hidden = false;
  document.querySelector(".desk").classList.add("active");
  chatLine(label, "me");
  let trace = node($("thread"), "details", "", "trace"),
    heading = node(trace, "summary", "Checking cart…"),
    previewed = false,
    answer = chatLine(""),
    calls = [];
  try {
    await lines(await api("chat", { text }), (line) => {
      if (!line) return;
      let e = JSON.parse(line);
      if (e.tool) {
        calls.push(e.tool.replaceAll("_", " "));
        heading.textContent = calls.at(-1) + " …";
        node(trace, "small", calls.at(-1) + " " + JSON.stringify(e.input));
      }
      if (e.intent_chunks)
        heading.textContent =
          "Reading preferences · " + e.intent_chunks + " fragments";
      if (e.finished) {
        heading.textContent =
          calls.length + " tool calls · " + (e.ok ? "Complete" : "Blocked");
        node(
          trace,
          "small",
          (e.ok ? "✓ " : "Blocked ") +
            e.ms +
            " ms · " +
            JSON.stringify(e.output),
        );
      }
      if (e.choice) {
        const d = e.choice;
        node(
          trace.parentNode,
          "small",
          "★ " +
            d.rating +
            " · Spice " +
            d.spice +
            "/5 · " +
            d.prep +
            " min prep + " +
            d.travel +
            " min travel",
        );
        trace.parentNode.append(answer);
      }
      if (e.planner) {
        planner = e.planner === "model" ? "AI planner" : "Local fallback";
        statusLabel();
      }
      if (e.text) {
        answer.textContent += e.text;
        previewed = e.preview;
        etaLimit = e.eta_limit;
        cap = e.cap;
        approvedRevision = undefined;
      }
      scroll();
    });
    await refresh();
    const ready = previewed === cart.revision && cart.items.length;
    if (ready) {
      approvedRevision = cart.revision;
      $("shield").children[6].textContent = "Awaiting your confirmation";
    }
    if (!calls.length) trace.remove();
    $("confirm").hidden = !ready;
    $("preview").hidden = !!ready;
    $("yes").textContent = answer.textContent.includes("review once")
      ? "Yes, review again"
      : "Yes, place order";
    if (text.toLowerCase() === "clear cart")
      document.querySelector(".desk").classList.remove("active");
    if (speaking) {
      speechSynthesis.cancel();
      speechSynthesis.speak(new SpeechSynthesisUtterance(answer.textContent));
    }
  } catch (e) {
    error(e);
  } finally {
    setBusy(false);
  }
}
$("composer").onsubmit = (e) => {
  e.preventDefault();
  send($("input").value);
};
document
  .querySelectorAll(".chips button")
  .forEach((b) => (b.onclick = () => send(b.textContent)));
for (let [id, t] of Object.entries({
  yes: "yes",
  no: "no",
  preview: "preview",
  clear: "Clear cart",
}))
  $(id).onclick = () => send(t);
$("voice").onclick = () => {
  if (!window.speechSynthesis) return error("Speech output unavailable.");
  speaking = !speaking;
  $("voice").textContent = "Read aloud · " + (speaking ? "On" : "Off");
  if (!speaking) speechSynthesis.cancel();
};
$("mic").onclick = () => {
  const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Rec) return error("Voice input unavailable in this browser.");
  let rec = new Rec();
  rec.lang = "en-IN";
  rec.onresult = (e) => {
    $("input").value = e.results[0][0].transcript;
    $("input").focus();
  };
  rec.onerror = () =>
    error("Couldn’t capture speech. Check microphone permissions.");
  rec.onstart = () => ($("status").textContent = "Listening…");
  rec.onend = statusLabel;
  rec.start();
};
function statusLabel() {
  $("status").textContent = planner + " · Demo delivery";
}
function track([id, s, timeline = []]) {
  let p = $("tracking");
  p.hidden = false;
  p.replaceChildren();
  node(p, "h3", "Order " + id);
  node(p, "p", s.replaceAll("_", " "));
  for (const e of timeline)
    node(
      p,
      "small",
      new Date(e.at * 1000).toLocaleTimeString() +
        " · " +
        e.status.replaceAll("_", " "),
    );
  if (s !== "CANCELLED") {
    let bar = node(p, "progress");
    bar.max = 5;
    bar.value = stages.indexOf(s) + 1;
    if (stages.indexOf(s) < 2)
      btn(p, "Cancel order", () => send("Cancel order"), "link").disabled =
        busy;
  }
  chatLine("Delivery update · " + s.toLowerCase().replaceAll("_", " "), "live");
}
async function events() {
  while (true) {
    try {
      await lines(await api("events"), (line) => {
        if (!line.startsWith("data: ")) return;
        const e = JSON.parse(line.slice(6));
        if (Array.isArray(e)) track(e);
        else if (!busy && e.revision !== cart.revision) refresh().catch(error);
      });
    } catch (e) {
      if (!sessionStorage.token) return;
    }
    await new Promise((r) => setTimeout(r, 4000));
  }
}
async function start() {
  if (!token)
    sessionStorage.token = token = (
      await api("eval/token", {
        city: "Bengaluru",
        diet: "veg",
        allergens: ["peanut"],
        budget: 500,
      })
    ).token;
  profile = await api("profile");
  $("location").textContent = profile.city + " ⌄";
  $("account").textContent = sessionStorage.member ? "A" : "G";
  for (let value of [
    profile.diet,
    money(profile.budget) + " limit",
    ...profile.allergens.map((x) => "No " + x.replace("_", " ")),
  ])
    node($("prefs"), "span", value, "tag");
  statusLabel();
  await refresh();
  events();
  await suggestions();
  if (code) await join();
}
window.addEventListener("offline", () =>
  error("Offline. Reconnect before ordering."),
);
window.addEventListener("online", () => refresh().catch(error));
start().catch(error);
