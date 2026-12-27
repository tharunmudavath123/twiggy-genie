const $ = (id) => document.getElementById(id);
const money = (n) => "₹" + n.toLocaleString("en-IN");
let lastPreview;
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
    $("issue").classList.remove("success");
    $("issue").textContent = message;
    return;
  }
  $("issue").classList.remove("success");
  clearTimeout(timeout);
  $("notice").hidden = false;
  $("notice").textContent = message;
  timeout = setTimeout(() => ($("notice").hidden = true), 5000);
}
async function api(path, body, method = body ? "POST" : "GET", signal) {
  const r = await fetch("/api/" + path, {
    signal:
      path === "events"
        ? undefined
        : signal || AbortSignal.timeout?.(path === "chat" ? 30000 : 20000),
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
  $("modal").classList.remove("wide");
  $("title").textContent = title;
  $("issue").classList.remove("success");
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
function loginPanel() {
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
}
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
      "Recorded hosted benchmark with model and fallback counts. Includes refusals and clarifications.",
    );
  } catch (e) {
    error(e);
  }
};
async function share() {
  let p = modal("Genie Party");
  if (sessionStorage.party) partyPanel(p, sessionStorage.party);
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
        sessionStorage.party = r.code;
        partyPanel(p, r.code);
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
    delete sessionStorage.party;
    $("modal").close();
  });
}
$("invite").onclick = share;
async function join() {
  const p = modal("Add to a group cart");
  const menu = await api("group", { code });
  node(p, "strong", menu.restaurant);
  if (menu.catalogue_name) node(p, "small", "Catalogue · " + menu.restaurant_id + " · " + menu.catalogue_name);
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
  partyPanel(p, code, menu);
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
  $("period").textContent = "YOUR AI FOOD ASSISTANT";
  const data = await tool("search_restaurants", { limit: 100 });
  recommendations = data.dishes.sort(
    (a, b) => Number(pattern.test(b.name)) - Number(pattern.test(a.name)),
  );
  filterPicks(0);
}
const dishNames = [
  "Aloo Paratha",
  "Bhel Puri",
  "Butter Chicken",
  "Chettinad Chicken",
  "Chicken Kathi Roll",
  "Chilli Paneer",
  "Chocolate Brownie",
  "Chole Bhature",
  "Crab Masala",
  "Dabeli",
  "Dal Makhani",
  "Egg Biryani",
  "Egg Fried Rice",
  "Fish Fry",
  "Fruit Custard",
  "Grilled Chicken Bowl",
  "Gulab Jamun",
  "Hyderabadi Chicken Biryani",
  "Idli Sambar",
  "Jeera Rice",
  "Kadai Paneer",
  "Kung Pao Chicken",
  "Lemon Rice",
  "Masala Dosa",
  "Medu Vada",
  "Millet Khichdi",
  "Mutton Biryani",
  "Mysore Masala Dosa",
  "Paneer Biryani",
  "Paneer Butter Masala",
  "Paneer Tikka Salad",
  "Pani Puri",
  "Pav Bhaji",
  "Peanut Chikki",
  "Prawn Curry",
  "Quinoa Salad",
  "Rasmalai",
  "Rava Upma",
  "Rogan Josh",
  "Schezwan Fried Rice",
  "Sprouts Chaat",
  "Vada Pav",
  "Veg Dum Biryani",
  "Veg Hakka Noodles",
  "Veg Manchurian",
  "Veg Thali",
];
let recommendations = [],
  expanded = false,
  filterIndex = 0;
const icon = (name) =>
  '<svg class="ico" aria-hidden="true"><use href="#i-' + name + '"/></svg>';
function picture(parent, d) {
  const box = node(parent, "div", "", "photo");
  const index = dishNames.indexOf(d.name.split(" (")[0]);
  if (index >= 0) {
    box.dataset.src = "/assets/menu" + Math.floor(index / 16) + ".webp";
    lazy.observe(box);
    if ("requestIdleCallback" in window)
      requestIdleCallback(
        () => {
          if (box.isConnected)
            box.style.backgroundImage = "url(" + box.dataset.src + ")";
        },
        { timeout: 1200 },
      );
    box.style.backgroundPosition =
      ((index % 4) * 100) / 3 +
      "% " +
      (Math.floor((index % 16) / 4) * 100) / 3 +
      "%";
  }
  return box;
}
function filterPicks(i) {
  filterIndex = i;
  const tests = [
    () => true,
    (d) => d.spice_level >= 4,
    (d) => d.eta_minutes <= 30,
    (d) => d.price < 200,
    (d) => d.jain_friendly && d.veg_type === "veg",
  ];
  const used = new Set();
  picks = recommendations.filter(tests[i]).filter((d) => {
    let k = d.name.split(" (")[0];
    if (used.has(k)) return false;
    used.add(k);
    return true;
  });
  offset = 0;
  document
    .querySelectorAll("#filters button")
    .forEach((b, j) => b.setAttribute("aria-pressed", String(i === j)));
  renderPicks();
}
document
  .querySelectorAll("#filters button")
  .forEach((b, i) => (b.onclick = () => filterPicks(i)));
function details(d) {
  let p = modal(d.name);
  picture(p, d);
  node(p, "strong", d.restaurant + " · ★ " + d.rating);
  node(
    p,
    "small",
    d.veg_type +
      " · Spice " +
      d.spice_level +
      "/5" +
      (d.jain_friendly ? " · Jain friendly" : ""),
  );
  node(
    p,
    "div",
    "Listed allergens · " +
      (d.allergens.join(", ").replaceAll("_", " ") || "None listed"),
  );
  node(
    p,
    "small",
    d.prep_minutes +
      " min prep + " +
      d.travel_minutes +
      " min travel · " +
      d.eta_minutes +
      " min estimated",
  );
  node(
    p,
    "small",
    "Illustrative image. Ask the restaurant about cross-contact.",
  );
  btn(
    p,
    "Add to cart · " + money(d.price),
    () => {
      $("modal").close();
      manual(d, 1);
    },
    "primary",
  );
}
function renderPicks() {
  const p = $("picks");
  p.replaceChildren();
  if (!picks.length) {
    let empty = node(p, "div", "No dishes match these filters.", "noresults");
    btn(
      empty,
      filterIndex ? "Show all" : "Edit preferences",
      () => (filterIndex ? filterPicks(0) : prefs()),
      "link",
    );
  }
  $("all").hidden = picks.length <= 3;
  $("refresh").hidden = $("prev").hidden = expanded || picks.length <= 3;
  $("all").innerHTML = expanded
    ? "Show less"
    : "View all " + icon("arrow-right");
  for (const d of expanded
    ? picks
    : [...picks.slice(offset), ...picks.slice(0, offset)].slice(0, 3)) {
    dishCard(p, d);
  }
}
$("all").onclick = () => {
  expanded = !expanded;
  renderPicks();
};
for (let [id, direction] of [
  ["prev", -1],
  ["refresh", 1],
])
  $(id).onclick = () => {
    offset = (offset + direction * 3 + picks.length) % picks.length;
    renderPicks();
  };
function showChat(active) {
  document.querySelector(".desk").classList.toggle("active", active);
  $("discover").setAttribute("aria-pressed", String(!active));
  $("talk").setAttribute("aria-pressed", String(active));
  $("input").placeholder = active
    ? "Message Genie…"
    : innerWidth < 651
      ? "Ask Genie for a dish…"
      : "Try “Spicy veg under ₹300 in 30 minutes”";
  window.scrollTo({ top: 0, behavior: "instant" });
  if (active) scroll();
}
$("discover").onclick = $("back").onclick = () => showChat(false);
$("talk").onclick = () => {
  showChat(true);
  $("input").focus();
};
$("dock").onclick = () => $("side").scrollIntoView({ block: "start" });
new IntersectionObserver(
  ([item]) =>
    document.body.classList.toggle("cartVisible", item.isIntersecting),
  { threshold: 0.15 },
).observe(document.querySelector(".sum"));
async function refresh(next) {
  next = next || (await tool("view_cart"));
  if (cart && next.revision < cart.revision) return;
  if (cart && next.revision !== cart.revision && !busy) {
    retire();
    $("confirm").hidden = true;
    $("preview").hidden = false;
  }
  cart = next;
  window.dispatchEvent(new Event("genie-cart"));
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
    node(empty, "strong", "Your cart is empty");
    node(empty, "small", "Add a dish or ask Genie for ideas.");
  }
  for (let x of cart.items) {
    const row = node(list, "div", "", "product"),
      part = node(row, "div");
    row.prepend(picture(row, x));
    node(part, "strong", x.name);
    node(part, "small", x.restaurant + " · " + x.veg_type + " · " + money(x.price * x.quantity));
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
    btn(step, "−", () => manual(x, -1));
    step.lastChild.setAttribute("aria-label", "Remove one " + x.name);
    node(step, "span", x.quantity);
    btn(step, "+", () => manual(x, 1));
    step.lastChild.setAttribute("aria-label", "Add one " + x.name);
  }
  if (cart.items.length) {
    const remaining = Math.min(cart.budget, cap ?? cart.budget) - cart.total;
    let bar = node(shield, "progress");
    bar.max = Math.max(1, cart.total + remaining);
    bar.value = cart.total;
    node(shield, "strong", money(remaining) + " remaining");
  }
  syncButtons();
  const actions = cart.items.length
    ? [
        cart.items.length === 1 && cart.items[0].quantity === 1
          ? ["plus", "Make it two"]
          : ["sparkles", "Find a cheaper alternative"],
        ["flame", "Less spicy"],
        ["shopping-bag", "Preview order"],
        ["heart", "My usual"],
      ]
    : [
        ["flame", "Spicy veg under ₹300"],
        ["clock-3", "Vegetarian food within 30 minutes"],
        ["sparkles", "Surprise me"],
        ["heart", "My usual"],
      ];
  document.querySelectorAll(".chips button").forEach((b, i) => {
    const [symbol, label] = actions[i];
    b.dataset.text = label;
    b.innerHTML =
      icon(symbol) +
      " " +
      (cart.items.length
        ? label
        : ["Spicy under ₹300", "Under 30 min", "Surprise me", "My usual"][i]);
  });
  $("total").textContent = money(cart.total);
  $("clear").hidden = !cart.items.length;
  $("dock").hidden = !cart.items.length;
  $("dock").querySelector("span").textContent =
    "View cart (" + $("count").textContent + ") · " + money(cart.total);
  document
    .querySelector(".bag")
    .classList.toggle("filled", !!cart.items.length);
  document.body.classList.toggle("hasItems", !!cart.items.length);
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
function restaurantChoices(root, event, choose) {
  const list = node(root, "div", "", "contextActions nearbyList");
  event.restaurants.forEach((shop, i) => {
    const button = btn(list, "", () => choose("Open " + shop.name), "vFood nearbyShop");
    node(button, "span", String(i + 1), "vIndex");
    const info = node(button, "span");
    node(info, "strong", shop.name);
    node(info, "small", shop.cuisine + " · " + shop.km.toFixed(2) + " km · ★ " + shop.rating);
    node(info, "small", "Open · View menu →");
  });
  const actions = node(list, "div", "", "row");
  if (event.previous_restaurants) btn(actions, "Previous", () => choose("previous page"));
  if (event.more_restaurants) btn(actions, "More restaurants", () => choose("show more restaurants"));
}
async function send(text, label = text, session = null) {
  if (busy || !text.trim()) return;
  retire();
  planner = "Local rules";
  setBusy(true);
  $("input").value = "";
  $("confirm").hidden = true;
  $("preview").hidden = false;
  showChat(true);
  chatLine(label, "me");
  let trace = node($("thread"), "details", "", "trace"),
    heading = node(trace, "summary", "Checking cart…"),
    secondReview = false,
    previewed = false,
    answer = chatLine(""),
    calls = [];
  try {
    await lines(
      await api(
        "chat",
        {
          text,
          voice: session?.metadata,
          approval: session
            ? session.approval
            : /^(yes|confirm|haan|ha)\b/i.test(text.trim())
              ? lastPreview
              : undefined,
        },
        "POST",
        session?.signal,
      ),
      (line) => {
        if (!line) return;
        let e = JSON.parse(line);
        session?.event(e);
        if (e.progress) heading.textContent = e.progress;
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
        if (e.restaurants) restaurantChoices($("thread"), e, text => send(text));
        if (e.options) optionsCard(e.options, e.alternative);
        if (e.shortlist && !e.focus_id) optionsCard(e.shortlist, false, e.cart_edit);
        if (e.plans) for (const [i,plan] of e.plans.entries()) planCard($("thread"), {...plan, title: (i + 1) + ". " + plan.title});
        if (e.summary) {
          secondReview = e.summary.requires_second_confirmation;
          previewCard(e.summary);
          lastPreview = e.approval;
        }
        if (e.planner) {
          node(
            trace,
            "small",
            e.planner +
              " · " +
              (e.reason || "validated intent") +
              " · " +
              e.provider_ms +
              " ms · " +
              (e.input_tokens ?? "—") +
              " in / " +
              (e.output_tokens ?? "—") +
              " out",
          );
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
      },
    );
    await refresh();
    const ready = previewed === cart.revision && cart.items.length;
    if (ready && cap != null) {
      const active = document.querySelector(".receipt.liveTicket");
      if (active)
        active.querySelector(":scope > strong").textContent =
          money(cart.total) +
          " total · " +
          money(Math.min(cart.budget, cap) - cart.total) +
          " left";
    }
    if (ready) {
      approvedRevision = cart.revision;
      $("shield").children[6].textContent = "Awaiting your confirmation";
    }
    if (!calls.length) trace.remove();
    if (previewed != null && !ready) retire();
    $("confirm").hidden = !ready;
    $("preview").hidden = !!ready;
    $("yes").textContent = secondReview
      ? "Yes, review again"
      : "Yes, place order";
    if (text.toLowerCase() === "clear cart") showChat(false);
    if (speaking && !session) {
      speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(answer.textContent);
      utter.lang = $("lang").value;
      speechSynthesis.speak(utter);
    }
    return { ready, answer: answer.textContent };
  } catch (e) {
    if (session) throw e;
    error(e);
  } finally {
    setBusy(false);
  }
}
$("composer").onsubmit = (e) => {
  e.preventDefault();
  if (
    voiceDraft &&
    /^(yes|yes please|yes place it|confirm|haan|ha)[!.? ]*$/i.test(
      $("input").value.trim(),
    )
  )
    return error("Use the confirmation button to approve a voice order.");
  voiceDraft = false;
  send($("input").value);
};
document
  .querySelectorAll(".chips button")
  .forEach((b) => (b.onclick = () => send(b.dataset.text || b.textContent)));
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
function statusLabel() {
  $("status").textContent = planner + " · Demo delivery";
}
let ticker;
function track([id, s, timeline = [], finish, total]) {
  clearInterval(ticker);
  let p = $("tracking");
  p.hidden = false;
  p.replaceChildren();
  node(p, "h3", "Order " + id);
  node(p, "p", s.replaceAll("_", " ") + " · " + money(total));
  if (s !== "CANCELLED" && s !== "DELIVERED") {
    const timer = node(p, "small");
    function updateTime() {
      timer.textContent =
        "Demo delivery · " +
        Math.max(0, Math.ceil(finish - Date.now() / 1000)) +
        "s remaining";
    }
    updateTime();
    ticker = setInterval(updateTime, 1000);
  }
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
  const [current, initialCart] = await Promise.all([
    api("profile"),
    tool("view_cart"),
  ]);
  profile = current;
  if (innerWidth < 651) $("input").placeholder = "Ask Genie for a dish…";
  $("city").textContent = profile.city;
  $("account").textContent = sessionStorage.member ? "A" : "G";
  for (let value of [
    profile.diet,
    money(profile.budget) + " limit",
    ...profile.allergens.map((x) => "No " + x.replace("_", " ")),
  ])
    node($("prefs"), "span", value, "tag");
  statusLabel();
  await refresh(initialCart);
  events();
  await Promise.all([suggestions(), discoverMore()]);
  rankTaste();
  if (code) await join();
}
window.addEventListener("offline", () =>
  error("Offline. Reconnect before ordering."),
);
window.addEventListener("online", () => refresh().catch(error));
window.addEventListener("DOMContentLoaded", () => start().catch(error));
