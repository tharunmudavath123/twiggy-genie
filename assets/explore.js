let feed,
  taste,
  voiceDraft = false,
  searchSerial = 0;
const lazy = new IntersectionObserver(
  (entries) => {
    for (const x of entries)
      if (x.isIntersecting) {
        x.target.style.backgroundImage = "url(" + x.target.dataset.src + ")";
        lazy.unobserve(x.target);
      }
  },
  { rootMargin: "320px" },
);
function wide(title) {
  const p = modal(title);
  $("modal").classList.add("wide");
  $("modal").scrollTop = 0;
  return p;
}
function rail(root, title) {
  const area = node(root, "section", "", "collection"),
    row = node(area, "div", "", "row");
  node(row, "h2", title);
  const arrows = node(row, "div", "", "controls");
  const list = node(area, "div", "", "rail");
  for (const [direction, key] of [
    [-1, "left"],
    [1, "right"],
  ]) {
    const b = btn(arrows, "", () =>
      list.scrollBy({
        left: direction * list.clientWidth * 0.85,
        behavior: "smooth",
      }),
    );
    b.innerHTML = icon("chevron-" + key);
    b.setAttribute("aria-label", "Scroll " + title + " " + key);
  }
  new ResizeObserver(
    () => (arrows.hidden = list.scrollWidth <= list.clientWidth + 1),
  ).observe(list);
  return list;
}
function retire() {
  document
    .querySelectorAll("#thread .contextActions")
    .forEach((x) => x.remove());
  document.querySelectorAll("#thread .options .qty").forEach((x) => x.remove());
  document.querySelectorAll(".receipt.liveTicket").forEach((r) => {
    r.classList.remove("liveTicket");
    r.querySelector(".buttons").replaceChildren();
    node(r, "small", "Preview superseded · review the current cart");
  });
}
function previewCard(q) {
  const box = node($("thread"), "section", "", "receipt liveTicket");
  node(box, "h3", q.items[0].restaurant);
  for (const x of q.items) {
    let r = node(box, "div", "", "row");
    picture(r, x);
    node(r, "strong", x.quantity + " × " + x.name);
    node(r, "b", money(x.quantity * x.price));
  }
  node(
    box,
    "small",
    "Diet and listed allergens checked · " +
      Math.max(...q.items.map((x) => x.prep_minutes)) +
      " min prep · " +
      q.eta_minutes +
      " min estimated",
  );
  node(
    box,
    "strong",
    money(q.total) +
      " total · " +
      money(Math.min(q.budget, cap ?? q.budget) - q.total) +
      " left",
  );
  const actions = node(box, "div", "", "row buttons");
  btn(
    actions,
    q.requires_second_confirmation ? "Review again" : "Confirm order",
    () => send("yes"),
    "primary",
  );
  btn(actions, "Edit cart", () => goCart());
  btn(actions, "Alternatives", () => send("Show similar options"));
  btn(actions, "Cancel preview", () => send("no"), "link");
  setTimeout(
    () => {
      if (!box.classList.contains("liveTicket")) return;
      actions.replaceChildren();
      node(actions, "small", "Preview expired");
      btn(actions, "Review again", () => send("preview"));
      $("confirm").hidden = true;
      $("preview").hidden = false;
      if ($("shield").children[6])
        $("shield").children[6].textContent = "Expired · review again";
    },
    Math.max(0, q.expires_at * 1000 - Date.now()),
  );
}
function goCart() {
  if ($("modal").open) $("modal").close();
  $("side").scrollIntoView({ block: "start" });
}
$("basket").onclick = goCart;
$("party").onclick = share;
function syncButtons() {
  document
    .querySelectorAll(".floating")
    .forEach((b) => (b.textContent = "View cart · " + money(cart.total)));
  $("basket").querySelector("span").textContent = $("count").textContent;
  $("basket").setAttribute(
    "aria-label",
    "View cart, " + $("count").textContent + " items",
  );
  for (const slot of document.querySelectorAll(".qty")) paintQty(slot);
}
function paintQty(slot) {
  const d = slot.d,
    quantity = cart.items.find((x) => x.id === d.id)?.quantity || 0;
  if (slot.dataset.units === String(quantity)) return;
  slot.dataset.units = String(quantity);
  slot.replaceChildren();
  if (!quantity) {
    const b = btn(slot, "", () => {
      if (slot.closest("#thread .options") && !cart.items.length)
        return send("Pick " + d.id, "Add " + d.name);
      return manual(d, 1);
    }, "add");
    b.innerHTML = "Add " + icon("plus");
    b.setAttribute("aria-label", "Add " + d.name);
  } else {
    btn(slot, "−", () => manual(d, -1)).setAttribute(
      "aria-label",
      "Remove one " + d.name,
    );
    node(slot, "b", quantity);
    btn(slot, "+", () => manual(d, 1)).setAttribute(
      "aria-label",
      "Add one " + d.name,
    );
  }
}
function dishCard(root, d, full = false, closed = false) {
  const tile = node(root, "article", "", "pick");
  const photo = picture(tile, d);
  node(photo, "span", "★ " + d.rating, "rating");
  const row = node(tile, "div", "", "row price");
  node(row, "strong", money(d.price));
  if (!closed) {
    const slot = node(row, "div", "", "qty");
    slot.d = d;
    paintQty(slot);
  } else node(row, "small", "Closed");
  const info = btn(tile, "", () => (closed ? null : details(d)), "foodinfo");
  info.disabled = closed;
  const title = node(info, "span", "", "foodname");
  node(title, "i", "", d.veg_type).title = d.veg_type;
  node(title, "strong", d.name);
  node(info, "small", d.restaurant + " · " + d.eta_minutes + " min");
  node(
    info,
    "small",
    "Spice " +
      d.spice_level +
      "/5" +
      (full
        ? " · Prep " + d.prep_minutes + " min"
        : d.jain_friendly
          ? " · Jain friendly"
          : ""),
  );
  if (full)
    node(
      info,
      "small",
      "Listed allergens · " + (d.allergens.join(", ") || "None listed"),
    );
  info.setAttribute("aria-description", d.veg_type);
  if (!closed) photo.onclick = () => details(d);
  const fav = btn(
    tile,
    "",
    async (b) => {
      if (!taste) return;
      const favorites = new Set(taste.favorites);
      if (favorites.has(d.id)) favorites.delete(d.id);
      else favorites.add(d.id);
      await saveTaste({ favorites: [...favorites] });
      document
        .querySelectorAll(".fav")
        .forEach((x) =>
          x.setAttribute(
            "aria-pressed",
            String(taste.favorites.includes(x.dataset.id)),
          ),
        );
    },
    "fav",
  );
  fav.innerHTML = icon("heart");
  fav.dataset.id = d.id;
  fav.setAttribute("aria-label", "Favourite " + d.name);
  fav.setAttribute("aria-pressed", String(!!taste?.favorites.includes(d.id)));
}
async function manual(d, delta) {
  if (busy) return;
  const switching =
    cart.items.length && cart.items[0].restaurant_id !== d.restaurant_id;
  if (
    switching &&
    !confirm(
      "Your cart can hold one restaurant. Replace everything with " +
        d.name +
        " from " +
        d.restaurant +
        "?",
    )
  )
    return;
  const bag = switching
    ? {}
    : Object.fromEntries(cart.items.map((x) => [x.id, x.quantity]));
  bag[d.id] = (bag[d.id] || 0) + delta;
  if (!bag[d.id]) delete bag[d.id];
  return apply(bag, null, delta > 0 ? "Added " + d.name : "Cart updated");
}
async function apply(items, plan, label = "Cart updated") {
  if (busy) return;
  setBusy(true);
  try {
    const result = await api("select", {
      items,
      revision: cart.revision,
      replace: true,
      plan,
    });
    retire();
    approvedRevision = undefined;
    $("confirm").hidden = true;
    $("preview").hidden = false;
    if (!result.items.length) cap = etaLimit = null;
    await refresh(result);
    $("issue").textContent = "";
    if ($("modal").open) {
      $("issue").textContent = label;
      $("issue").classList.add("success");
    } else error(label);
    $("count").animate(
      [{ transform: "scale(1.35)" }, { transform: "scale(1)" }],
      { duration: 230 },
    );
  } catch (e) {
    await refresh();
    error(e);
    if (!$("modal").open) {
      const p = modal("Let’s adjust your cart");
      node(p, "p", e.message);
      btn(p, "Find alternatives", () => {
        $("modal").close();
        send("Show similar options");
      });
      btn(p, "Review cart", goCart);
    }
  } finally {
    setBusy(false);
  }
}
async function addMeal(meal, plan) {
  if (
    cart.items.length &&
    !confirm("Replace your current cart with this meal?")
  )
    return;
  await apply(
    Object.fromEntries(meal.items.map((x) => [x.id, x.quantity])),
    plan,
    "Meal added · Review before ordering",
  );
}
function optionsCard(list, alternative, edit = false) {
  const holder = node($("thread"), "section", "", "options");
  node(holder, "h3", alternative ? "Other eligible dishes" : "Compare options");
  const shortcuts = node(holder, "div", "", "contextActions");
  if (!edit && list.length > 1) {
    for (const [label, prompt] of [
      ["Cheapest", "Which one is cheapest?"],
      ["Fastest", "Which one is fastest?"],
      ["Compare", "Compare the first and second options"],
    ])
      btn(shortcuts, label, () => send(prompt));
  }
  for (const [index, d] of list.entries()) {
    const line = node(holder, "div", "", "row");
    picture(line, d);
    let body = node(line, "div");
    btn(body, (index + 1) + ". " + d.name, () => details(d), "link");
    node(
      body,
      "small",
      d.restaurant + " · " + d.veg_type +
        " · " +
        money(d.price) +
        " · " +
        d.eta_minutes +
        " min · ★ " +
        d.rating,
    );
    const slot = node(line, "div", "", "qty");
    if (edit) {
      slot.className = "contextActions";
      btn(slot, "Select", () => send("option " + (index + 1)));
      continue;
    }
    slot.d = d;
    paintQty(slot);
  }
}
function planCard(root, plan, request = plan.request) {
  const card = node(root, "article", "", "meal");
  node(card, "strong", plan.title, "planTitle");
  node(card, "h3", plan.restaurant);
  if (plan.why) node(card, "small", plan.why, "planWhy");
  for (const x of plan.items) {
    const r = node(card, "div", "", "row");
    picture(r, x);
    node(r, "span", x.quantity + " × " + x.name);
  }
  node(
    card,
    "b",
    money(plan.total) + " · " + plan.eta + " min · ★ " + plan.rating,
  );
  node(
    card,
    "small",
    money(Math.round((plan.total / plan.people) * 100) / 100) +
      " per person · " +
      money(plan.remaining) +
      " left",
  );
  node(card, "small", "Assumes one unit each. Serving sizes vary.");
  btn(card, "Add complete meal", () => addMeal(plan, request), "primary");
}
function shopCard(root, r) {
  let b = btn(root, "", () => menu(r), "shop");
  picture(b, { name: r.photo });
  node(b, "strong", r.name + " · ★ " + r.rating);
  node(b, "small", r.cuisine + " · " + r.km.toFixed(1) + " km");
  node(
    b,
    "small",
    (r.open ? "Open · From " + r.eta + " min" : "Closed") +
      " · " +
      r.count +
      " matches",
  );
  node(b, "b", money(r.low) + " – " + money(r.high));
}
function input(root, title, type, value) {
  let l = node(root, "label", title),
    el = node(l, "input");
  el.type = type;
  el.value = value ?? "";
  return el;
}
function dropdown(root, title, values, current) {
  const l = node(root, "label", title),
    el = node(l, "select");
  for (const v of values) node(el, "option", v);
  if (current) el.value = current;
  return el;
}
async function menu(r) {
  const p = wide(r.name);
  const head = node(p, "div", "", "shophead");
  picture(head, { name: r.photo });
  const intro = node(head, "div");
  node(intro, "h3", r.cuisine + " · ★ " + r.rating);
  node(
    intro,
    "p",
    r.km.toFixed(1) +
      " km · " +
      (r.open ? "Open · From " + r.eta + " min" : "Closed"),
  );
  if (r.catalogue_name) node(intro, "small", "Catalogue · " + r.id + " · " + r.catalogue_name);
  node(intro, "small", "Showing diet, listed allergen and budget matches");
  btn(
    intro,
    "Ask Genie",
    () => {
      $("modal").close();
      showChat(true);
      $("input").value = "Show options from " + r.name;
      $("input").focus();
    },
    "link",
  );
  const filters = node(p, "div", "", "menuFilters");
  const q = input(filters, "Search menu", "search"),
    diet = dropdown(filters, "Diet", ["Profile", "Veg", "Jain"]),
    heat = dropdown(filters, "Spice", ["Any", "Mild", "Hot"]),
    price = input(filters, "Maximum ₹", "number", profile.budget);
  const grid = node(p, "div", "", "grid");
  const bottom = btn(p, "View cart", goCart, "primary floating");
  const res = await api("discovery?restaurant=" + encodeURIComponent(r.id));
  function update() {
    grid.replaceChildren();
    const matches = res.dishes.filter(
      (d) =>
        d.name.toLowerCase().includes(q.value.toLowerCase()) &&
        d.price <= Number(price.value || profile.budget) &&
        (diet.value === "Profile" ||
          (d.veg_type === "veg" &&
            (diet.value !== "Jain" || d.jain_friendly))) &&
        (heat.value === "Any" ||
          (heat.value === "Hot" ? d.spice_level >= 4 : d.spice_level <= 2)),
    );
    if (!matches.length) node(grid, "p", "No dishes meet those limits.");
    for (const item of matches) dishCard(grid, item, true, !r.open);
    bottom.textContent = "View cart · " + money(cart.total);
  }
  filters.oninput = update;
  update();
}
async function search(initial = "") {
  const p = wide("Explore food");
  const q = input(p, "Dish, restaurant or cuisine", "search", initial),
    content = node(p, "div");
  q.focus();
  let timer, controller;
  async function run(offset = 0) {
    controller?.abort();
    controller = new AbortController();
    content.setAttribute("aria-busy", "true");
    const key = ++searchSerial;
    const result = await api(
      "discovery?q=" +
        encodeURIComponent(q.value.trim() || " ") +
        "&offset=" +
        offset,
      undefined,
      "GET",
      controller.signal,
    ).catch((e) => {
      if (e.name !== "AbortError") throw e;
    });
    if (!result) return;
    content.removeAttribute("aria-busy");
    if (key !== searchSerial || !q.isConnected) return;
    content.replaceChildren();
    if (result.restaurants.length) {
      const list = rail(content, "Restaurants");
      for (const r of result.restaurants) shopCard(list, r);
    }
    node(content, "h3", result.count + " matching dishes");
    const grid = node(content, "div", "", "grid");
    for (const d of result.dishes) dishCard(grid, d, true);
    const controls = node(content, "div", "", "row");
    if (offset > 0) btn(controls, "Previous", () => run(offset - 30));
    if (result.count > offset + 30)
      btn(controls, "Next", () => run(offset + 30));
  }
  $("modal").addEventListener(
    "close",
    () => {
      clearTimeout(timer);
      controller?.abort();
    },
    { once: true },
  );
  q.oninput = () => {
    clearTimeout(timer);
    searchSerial++;
    timer = setTimeout(() => run().catch(error), 250);
  };
  await run();
}
$("searchBtn").onclick = $("browse").onclick = () => search().catch(error);
async function discoverMore() {
  const request = { budget: Math.min(profile.budget, 500), people: 2 };
  const [current, plans] = await Promise.all([
    api("discovery"),
    api("plans", request),
  ]);
  feed = current;
  taste = feed.taste;
  const cats = $("categories");
  cats.replaceChildren();
  for (const [label, name] of Object.entries(feed.categories)) {
    const b = btn(cats, "", () => search(label), "category");
    picture(b, { name });
    node(b, "span", label);
  }
  const extra = $("extra");
  extra.replaceChildren();
  if (feed.restaurants.length) {
    const list = rail(extra, "Top restaurants near you");
    feed.restaurants.forEach((r) => shopCard(list, r));
  }
  if (taste.recent.length) {
    const list = rail(extra, "Order again");
    for (const o of taste.recent) {
      let c = node(list, "article", "", "meal");
      picture(c, o.items[0]);
      node(c, "strong", o.items[0].restaurant);
      node(
        c,
        "small",
        o.items.map((i) => i.quantity + " × " + i.name).join(", "),
      );
      btn(c, "Reorder · Check current prices", () => addMeal(o, null));
    }
  }
  const prices = Object.keys(feed.cheap).filter((k) => feed.cheap[k].length);
  if (prices.length) {
    const list = rail(extra, "Budget bites");
    const tabs = node(extra, "div", "", "filters");
    list.before(tabs);
    function show(k) {
      list.replaceChildren();
      feed.cheap[k].forEach((d) => dishCard(list, d));
      [...tabs.children].forEach((b) =>
        b.setAttribute("aria-pressed", String(b.dataset.k === k)),
      );
    }
    for (const k of prices)
      btn(tabs, "Under ₹" + k, () => show(k)).dataset.k = k;
    show(prices[0]);
  }
  if (feed.fast.length) {
    let list = rail(extra, "Fastest delivery");
    feed.fast.forEach((d) => dishCard(list, d));
  }

  if (plans.length) {
    const list = rail(extra, "Genie’s smart combos");
    plans.forEach((x) => planCard(list, x, request));
  }
}
function optimizer() {
  const p = wide("Plan a meal");
  const form = node(p, "div", "", "menuFilters");
  const people = input(form, "People", "number", 2),
    budget = input(form, "Total ₹", "number", profile.budget),
    minutes = input(form, "Within minutes", "number", 45),
    spice = dropdown(form, "Min. spice", [0, 1, 2, 3, 4, 5]),
    diet = dropdown(form, "Also require", [
      "Profile",
      "veg",
      "jain",
      "eggetarian",
    ]),
    cuisine = dropdown(form, "Cuisine", ["Any", ...feed.cuisines]),
    avoid = input(
      form,
      "Avoid · comma separated",
      "text",
      profile.allergens.join(", "),
    );
  btn(
    p,
    "Compare meals",
    async () => {
      const body = {
        people: +people.value,
        budget: +budget.value,
        minutes: +minutes.value,
        min_spice: +spice.value,
        diet: diet.value === "Profile" ? "nonveg" : diet.value,
        cuisine: cuisine.value === "Any" ? "" : cuisine.value,
        avoid: avoid.value
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean),
      };
      result.replaceChildren();
      $("issue").textContent = "";
      const plans = await api("plans", body);
      if (!plans.length)
        node(
          result,
          "p",
          "No matching meal. Can you change the time, spice or budget?",
        );
      plans.forEach((x) => planCard(result, x, body));
    },
    "primary",
  );
  const result = node(p, "div", "", "grid");
}
$("optimize").onclick = optimizer;
$("decide").onclick = () =>
  send(cart.items.length ? "Show similar options" : "Decide for me");
async function saveTaste(change, reset = false) {
  taste = await api(
    "taste?reset=" + reset,
    {
      favorites: taste.favorites,
      cuisines: taste.cuisines,
      spice: taste.spice,
      ...change,
    },
    "PUT",
  );
}
async function tastePanel() {
  const p = wide("Your taste profile");
  await discoverMore();
  node(p, "small", "Based on up to 40 recent non-cancelled orders");
  node(
    p,
    "strong",
    taste.range
      ? "Spending · " + taste.range.map(money).join(" – ")
      : "No spending history yet",
  );
  if (taste.frequent.length)
    node(
      p,
      "p",
      "Recent favourites · " +
        taste.frequent
          .map((k) => feed.restaurants.find((r) => r.id === k)?.name || k)
          .join(", "),
    );
  const heat = dropdown(
    p,
    "Preferred spice · 0 for any",
    [0, 1, 2, 3, 4, 5],
    String(taste.spice),
  );
  const list = node(p, "div", "", "filters");
  for (const name of feed.cuisines)
    btn(list, name, (b) =>
      b.setAttribute(
        "aria-pressed",
        String(b.getAttribute("aria-pressed") !== "true"),
      ),
    ).setAttribute("aria-pressed", String(taste.cuisines.includes(name)));
  btn(
    p,
    "Save taste profile",
    async () => {
      await saveTaste({
        spice: +heat.value,
        cuisines: [...list.querySelectorAll("[aria-pressed=true]")].map(
          (b) => b.textContent,
        ),
      });
      location.reload();
    },
    "primary",
  );
  btn(
    p,
    "Reset tastes and forget previous recommendations",
    async () => {
      await saveTaste({ spice: 0, cuisines: [], favorites: [] }, true);
      location.reload();
    },
    "link",
  );
  if (feed.saved.length) {
    const grid = node(p, "div", "", "grid");
    feed.saved.forEach((x) => dishCard(grid, x));
  }
}
$("account").onclick = () => {
  const p = modal("Your profile");
  btn(p, "Account & sign-in", loginPanel);
  btn(p, "Taste profile & favourites", tastePanel);
  btn(p, "Delivery & restrictions", prefs);
  btn(p, "Genie Party", share);
  btn(p, "Conversation history", async () => {
    const panel = modal("Recent conversations");
    const history = await api("messages");
    if (!history.length) node(panel, "p", "Your messages will appear here.");
    for (const m of history.reverse()) {
      node(panel, "b", m.question);
      node(panel, "p", m.answer);
    }
  });
};
$("results").onclick = async () => {
  try {
    (await import("./lab.js")).report();
  } catch (e) {
    error(e);
  }
};
$("lab").onclick = async () => {
  try {
    (await import("./lab.js")).playground();
  } catch (e) {
    error(e);
  }
};
function partyPanel(p, key) {
  const box = node(p, "section", "", "partyStatus");
  let last = "",
    alive = true;
  async function update() {
    if (!box.isConnected || !$("modal").open || !alive) return;
    try {
      const data = await api("party", { code: key });
      if (JSON.stringify(data) !== last) {
        last = JSON.stringify(data);
        box.replaceChildren();
        node(
          box,
          "h3",
          "Shared cart · " + money(data.total) + " / " + money(data.budget),
        );
        node(
          box,
          "small",
          "Invitation ends " +
            new Date(data.expires * 1000).toLocaleTimeString(),
        );
        for (const person of data.people) {
          node(
            box,
            "strong",
            person.name +
              (person.mine ? " (you)" : "") +
              " · " +
              money(person.cost),
          );
          node(box, "small", person.items.join(", "));
        }
        if (data.host)
          btn(box, "Plan dinner for everyone", async () => {
            const plans = await api("party", { code: key, action: "plan" });
            const wrap = wide("Group recommendations");
            node(
              wrap,
              "small",
              "Matches participants who have contributed. Replacing the cart ends this invitation.",
            );
            if (!plans.length)
              node(
                wrap,
                "p",
                "No shared match at this restaurant within budget.",
              );
            plans.forEach((x) => planCard(wrap, x, null));
          });
        else
          btn(box, "Leave and remove my items", async () => {
            await api("party", { code: key, action: "leave" });
            alive = false;
            window.history.replaceState(null, "", location.pathname);
            $("modal").close();
          });
      }
      setTimeout(update, 4000);
    } catch (e) {
      box.textContent = e.message;
    }
  }
  update();
}
function rankTaste() {
  const score = (d) =>
    (taste.favorites.includes(d.id) ? 5 : 0) +
    (taste.cuisines.includes(
      feed.restaurants.find((r) => r.id === d.restaurant_id)?.cuisine,
    )
      ? 2
      : 0) +
    (taste.spice === d.spice_level ? 1 : 0) +
    (taste.frequent.includes(d.restaurant_id) ? 1 : 0);
  recommendations.sort((a, b) => score(b) - score(a));
  filterPicks(filterIndex);
}
let hintIndex = 0;
if (!matchMedia("(prefers-reduced-motion:reduce)").matches)
  setInterval(() => {
    if (
      document.hidden ||
      document.querySelector(".desk.active") ||
      document.activeElement === $("input") ||
      innerWidth < 651
    )
      return;
    $("input").placeholder = [
      "Show me dinner options under ₹400",
      "Find a spicy vegetarian meal in 30 minutes",
      "Compare the cheapest and fastest options",
      "Plan dinner for two within ₹500",
    ][hintIndex++ % 4];
  }, 6500);
