// Runway Ledger: the page. It draws what the Relate engine in the worker answers.
// It holds no Cypher and no data of its own: both come from data.json, through the worker.

const worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
const waiting = new Map();
let lastId = 0;

worker.onmessage = (event) => {
  if (event.data.progress) {
    $("status").textContent = event.data.progress;
    return;
  }
  const { id, ok, result, error } = event.data;
  const entry = waiting.get(id);
  waiting.delete(id);
  if (ok) entry.resolve(result);
  else entry.reject(new Error(error));
};
worker.onerror = (event) => fail(event.message || "the worker did not start");

function ask(op, payload) {
  return new Promise((resolve, reject) => {
    lastId += 1;
    waiting.set(lastId, { resolve, reject });
    worker.postMessage(Object.assign({ id: lastId, op }, payload || {}));
  });
}

const query = (name, params) => ask("query", { name, params });

const $ = (id) => document.getElementById(id);
const number = (value) => Number(value).toLocaleString("en-US");
const millis = (value) => (value < 10 ? value.toFixed(1) : Math.round(value).toString()) + " ms";
const seconds = (value) => (value / 1000).toFixed(1) + " s";
const words = (slug) => slug.replace(/-/g, " ");

// Make an element. Text always goes in as text, never as HTML.
function el(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "class") node.className = value;
    else if (name === "onclick") node.addEventListener("click", value);
    else node.setAttribute(name, value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return node;
}

function fail(message) {
  const box = $("failed");
  box.hidden = false;
  box.textContent =
    "The Relate engine did not start in this browser (" + message + "). " +
    "The same answers are in the repository: the pictures in docs/pictures and the command `ledger why FLO 01/19`.";
  $("status").textContent = "Not running.";
}

const state = {
  meta: null,
  numbers: null,
  counts: [],
  rule: null,
  current: null,
  grants: [],
  removed: [], // sentences taken out of the graph in this tab, each with what puts it back
  drawing: 0,
  busy: false,
};

// ------------------------------------------------------------------------------------------------
// The top of the page: status, the headline numbers, the rule counts.

function showStatus(started, size) {
  const store = state.numbers.store;
  $("status").replaceChildren(
    el("b", {}, "Relate " + started.engine + " in your browser"),
    " (WebAssembly, in memory) · ",
    el("span", { id: "size" }, number(size.nodes) + " nodes · " + number(size.links) + " links"),
    " · loaded in " + seconds(started.load_ms) + ", " + started.derived.steps.length + " rules derived in " +
      seconds(started.derive_ms),
    el("br"),
    "exported from " + store.file + " · " + number(state.numbers.slice.findings_derived) + " findings, the same as the file",
  );
}

function showHeadline() {
  const head = state.numbers.headline;
  $("headline").replaceChildren(
    el("b", {}, number(head.work_items_for_runway_work)),
    " federal grant lines pay for runway work. Named by the FAA grant file: ",
    el("b", { class: "zero" }, number(head.named_by_the_faa_grant_file)),
    ". Named by the Treasury record: ",
    el("b", { class: "share" }, number(head.named_by_the_treasury_record) + " (" + head.share_named_by_the_treasury_record + ")"),
    ".",
  );
  const store = state.numbers.store;
  $("foot").textContent =
    "This page holds a slice: the " + number(state.numbers.slice.airports) + " airports that a finding touches. " +
    "The full graph (" + number(store.nodes) + " nodes, " + number(store.links) + " links) is the file " + store.file +
    " in the repository. The numbers in the top line were counted on the full graph. Condition grades are last reported " +
    "values of FAA cycle " + store.latest_cycle + ". A finding is a reason to look, not a verdict. United States only.";
}

async function showCounts(previous) {
  state.counts = (await query("counts")).rows;
  const before = new Map((previous || []).map((row) => [row.rule, row.findings]));
  const moved = [];
  $("rules").replaceChildren(
    ...state.counts.filter((row) => row.about === "Runway").map((row) => {
      const changed = before.has(row.rule) && before.get(row.rule) !== row.findings;
      if (changed) moved.push(row.rule + " " + before.get(row.rule) + " to " + row.findings);
      return el(
        "button",
        { type: "button", "data-rule": row.rule, "aria-pressed": String(state.rule === row.rule), class: changed ? "moved" : null,
          title: row.title, onclick: () => pickRule(row.rule) },
        el("b", {}, number(row.findings)),
        el("span", {}, row.rule + " " + words(row.slug)),
      );
    }),
  );
  return moved;
}

async function pickRule(rule) {
  state.rule = rule;
  $("search").value = "";
  for (const button of $("rules").children) button.setAttribute("aria-pressed", String(button.dataset.rule === rule));
  const row = state.counts.find((one) => one.rule === rule);
  const found = (await query("flagged", { rule })).rows;
  showList(row.rule + ". " + row.title + ": " + found.length, found, null);
}

function showList(title, rows, none) {
  $("list-title").textContent = title;
  const seen = new Set();
  const items = [];
  for (const row of rows) {
    if (seen.has(row.runway)) continue;
    seen.add(row.runway);
    items.push(
      el("li", {},
        el("button", { type: "button", onclick: () => select({ airport: row.airport, runway: row.runway }) },
          el("b", {}, row.code + " " + row.rwy_id), row.rules && row.rules.length ? "  " + row.rules.join(" ") : "",
          el("small", {}, row.name + ", " + row.city + " " + (row.state || "")),
        ),
      ),
    );
  }
  if (!items.length && none) items.push(el("li", { class: "none" }, none));
  $("list").replaceChildren(...items);
}

let searchTimer = 0;
function onSearch() {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(async () => {
    // The full-text index rejects quotes, brackets and the like, so only letters and digits are kept.
    const typed = $("search").value.replace(/[^A-Za-z0-9]+/g, " ").trim().toLowerCase();
    if (!typed) return state.rule ? pickRule(state.rule) : null;
    const found = (await query("search", { text: typed + "*" })).rows;
    showList("Search: " + typed, found, "No airport in this slice matches. The full graph in the repository holds every airport.");
  }, 180);
}

// ------------------------------------------------------------------------------------------------
// One runway.

async function select(ref) {
  const turn = ++state.drawing;
  const params = { airport: ref.airport, runway: ref.runway };
  const ran = [];
  const run = async (name, more) => {
    const done = await query(name, Object.assign({}, params, more || {}));
    ran.push({ label: name, ms: done.ms, cypher: done.cypher });
    return done.rows;
  };
  const found = {
    case: (await run("case"))[0],
    owners: await run("owners"),
    readings: await run("readings"),
    grants: await run("grants"),
  };
  if (turn !== state.drawing || !found.case) return;
  if (!state.current || state.current.runway !== ref.runway) {
    // The note about a change belongs to the runway it was made on.
    state.change = state.removed.length
      ? number(state.removed.length) + " sentence(s) are still removed from the graph in this tab, at " +
        [...new Set(state.removed.map((entry) => entry.at))].join(", ") + ". Open that runway to put them back."
      : null;
    for (const button of $("rules").children) button.classList.remove("moved");
  }
  state.current = ref;
  state.grants = found.grants;
  state.found = found;
  await drawMoney(ran, turn);
}

// The part that changes when a sentence is removed: the links, the sentences, the findings.
async function drawMoney(ran, turn) {
  const found = state.found;
  const params = {
    airport: state.current.airport,
    runway: state.current.runway,
    grants: state.grants.map((row) => row.grant),
    subjects: [state.current.runway],
  };
  const log = ran || [];
  for (const name of ["runways", "items", "links", "quotes", "findings"]) {
    const done = await query(name, params);
    log.push({ label: name, ms: done.ms, cypher: done.cypher });
    found[name] = done.rows;
  }
  if (turn && turn !== state.drawing) return;
  drawVerdict(found);
  drawColumns(found);
  drawWires();
  if (ran) {
    const total = log.reduce((sum, step) => sum + step.ms, 0);
    showRan(log.length + " queries drew this runway, " + millis(total) + " in the engine. Pick one to read its Cypher.",
            log, log.findIndex((step) => step.label === "links"));
  }
  document.body.dataset.ready = "1";
}

function drawVerdict(found) {
  const one = found.case;
  const money = found.findings.find((row) => /^R[1-6]$/.test(row.rule)) || found.findings[0];
  const latest = found.readings[found.readings.length - 1];
  const box = $("verdict");
  box.dataset.rules = found.findings.map((row) => row.rule).join(" ");
  box.replaceChildren(
    el("h2", {}, one.code + " " + one.rwy_id + " · " + one.airport_name + ", " + one.city + " " + (one.state || "")),
    el("p", { id: "verdict-text" }, money ? money.detail
      : "No rule flags this runway. Last reported " + (latest && latest.grade ? latest.grade : "with no grade") + "."),
    el("div", { class: "chips" },
      found.findings.length ? "Findings:" : null,
      found.findings.map((row) => el("span", { class: "chip", title: row.title }, row.rule + " " + words(row.slug))),
    ),
    el("div", { id: "change", hidden: state.change ? null : "" }, state.change || ""),
  );
}

function gradeClass(grade) {
  if (grade === "POOR" || grade === "FAILED") return "bad";
  if (grade === "FAIR") return "fair";
  if (grade === "GOOD" || grade === "EXCELLENT") return "good";
  return "none";
}

// The designators a sentence names, marked inside its text: "09/27" also matches "9/27".
function marked(quote, names) {
  const parts = [];
  const patterns = (names || []).map((name) =>
    name.split("/").map((end) => "0?" + end.replace(/^0+/, "").replace(/[^A-Za-z0-9]/g, "")).join("\\s*[/-]\\s*"));
  if (!patterns.length) return [quote];
  const finder = new RegExp("(?:RUNWAYS?\\s+)?\\b(?:" + patterns.join("|") + ")\\b", "gi");
  let at = 0;
  for (const match of quote.matchAll(finder)) {
    parts.push(quote.slice(at, match.index), el("mark", {}, match[0]));
    at = match.index + match[0].length;
  }
  parts.push(quote.slice(at));
  return parts;
}

function sentenceBox(quote, grant) {
  return el("div", { class: "sentence", "data-mention": quote.mention },
    el("q", {}, marked(quote.quote, quote.names)),
    el("div", { class: "row" },
      grant.record_url ? el("a", { href: grant.record_url, target: "_blank", rel: "noopener" }, "Treasury record of this grant") : null,
      el("button", { type: "button", class: "remove", disabled: state.busy ? "" : null, onclick: () => remove(quote, grant) },
        "Remove this sentence"),
    ),
  );
}

function removedBox(entry) {
  return el("div", { class: "sentence removed", "data-mention": entry.mention },
    el("q", {}, entry.quote.quote),
    el("div", { class: "row" },
      "Removed from the graph in this tab.",
      el("button", { type: "button", class: "restore", disabled: state.busy ? "" : null, onclick: () => restore(entry) }, "Put it back"),
    ),
  );
}

function drawColumns(found) {
  const one = found.case;
  const thisRunway = found.runways.find((row) => row.key === one.runway);
  const others = found.runways.filter((row) => row.key !== one.runway);
  const latest = found.readings[found.readings.length - 1];

  const readings = [];
  found.readings.forEach((row, index) => {
    if (index) readings.push(el("span", { class: "arrow", title: "NEXT" }, "→"));
    readings.push(el("span", { class: "grade " + gradeClass(row.grade) }, row.grade || "no grade", el("br"), el("small", {}, row.cycle)));
  });

  const owners = el("div", {}, el("h3", {}, "Owner"),
    found.owners.map((row) => el("div", { class: "node", "data-owner": "" },
      el("b", {}, row.name),
      row.spellings.map((other) => el("small", {}, other.link + ": " + other.name)),
    )),
    found.owners.length ? null : el("p", { class: "more" }, "No owner on the FAA record."),
  );

  const airport = el("div", {}, el("h3", {}, "Airport"),
    el("div", { class: "node", "data-airport": "" },
      el("b", {}, one.code),
      el("small", {}, one.airport_name),
      el("small", {}, one.city + ", " + (one.state_name || "")),
      el("small", {}, one.npias ? "in the national plan" : "outside the national plan"),
    ),
  );

  const runwayNode = (row, isThis) => el("div", { class: "node " + (isThis ? "this" : "other"), "data-runway": row.key },
    el("b", {}, "Runway " + row.rwy_id),
    el("small", {}, [row.length_ft ? number(row.length_ft) + " ft" : null, row.surface, row.role].filter(Boolean).join(", ")),
    isThis
      ? [el("div", { class: "readings", title: "Last reported grade in each FAA cycle loaded" }, readings),
         latest && latest.remark ? el("div", { class: "remark" }, "Inspector: \u201c" + latest.remark + "\u201d") : null]
      : el("div", { class: "readings" }, el("span", { class: "grade " + gradeClass(row.grade) }, row.grade || "no grade")),
  );
  const runways = el("div", {}, el("h3", {}, "Runway and last reported grade"),
    thisRunway ? runwayNode(thisRunway, true) : null, others.map((row) => runwayNode(row, false)));

  // Only grants with runway work are drawn. A removed sentence stays on screen with a way back.
  const itemsOf = new Map();
  for (const item of found.items) {
    if (!itemsOf.has(item.grant)) itemsOf.set(item.grant, []);
    itemsOf.get(item.grant).push(item);
  }
  const quotesOf = new Map();
  for (const quote of found.quotes) {
    if (!quotesOf.has(quote.item)) quotesOf.set(quote.item, []);
    quotesOf.get(quote.item).push(quote);
  }
  let otherWork = 0;
  const grants = [];
  for (const grant of found.grants) {
    const all = itemsOf.get(grant.grant) || [];
    const onRunway = all.filter((item) => item.on_runway);
    otherWork += all.length - onRunway.length;
    if (!onRunway.length) continue;
    grants.push(el("div", { class: "grant" },
      el("small", {}, ["FY" + grant.year, grant.grant, "awarded " + grant.awarded, "$" + number(grant.usd),
                       grant.block_grant ? "state block grant" : null].filter(Boolean).join(" · ")),
      onRunway.map((item) => {
        const quotes = quotesOf.get(item.key) || [];
        const gone = state.removed.filter((entry) => entry.items.includes(item.key));
        return el("div", { class: "item", "data-item": item.key },
          el("b", {}, item.text),
          quotes.map((quote) => sentenceBox(quote, grant)),
          gone.map((entry) => removedBox(entry)),
          quotes.length || gone.length ? null
            : el("p", { class: "silent" }, grant.record ? "No sentence of the Treasury record names a runway for this item."
                                                        : "No Treasury record was found for this grant."),
        );
      }),
    ));
  }
  const money = el("div", {}, el("h3", {}, "Grants and work items, with the sentence of the Treasury record"),
    grants,
    grants.length ? null : el("p", { class: "more" }, "No runway work is in the grants loaded for this airport."),
    otherWork ? el("p", { class: "more" }, number(otherWork) + " other work item(s) at this airport are not runway work.") : null,
  );

  $("columns").replaceChildren(owners, airport, runways, el("div", {}, el("h3", {}, "Money link")), money);
}

// The one state a work item has towards a runway: FUNDS wins, then RULED_OUT, then MAY_FUND.
function linkStates(found) {
  const byPair = new Map();
  for (const link of found.links) {
    const name = link.item + "\n" + link.runway;
    const held = byPair.get(name) || { item: link.item, runway: link.runway, types: new Set(), basis: null };
    held.types.add(link.type);
    if (link.type === "FUNDS") held.basis = link.basis;
    byPair.set(name, held);
  }
  return [...byPair.values()].map((held) => Object.assign(held, {
    state: held.types.has("FUNDS") ? "FUNDS" : held.types.has("RULED_OUT") ? "RULED_OUT" : "MAY_FUND",
  }));
}

const SVG = "http://www.w3.org/2000/svg";
function svg(tag, props) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(props)) node.setAttribute(name, value);
  return node;
}

const STYLE = {
  FUNDS: { stroke: "#17794a", width: 3, dash: null, text: "#17794a" },
  MAY_FUND: { stroke: "#b86200", width: 2.5, dash: "7 5", text: "#b86200" },
  RULED_OUT: { stroke: "#7b8491", width: 1.5, dash: null, text: "#5b6470" },
  PLAIN: { stroke: "#1b1f24", width: 1.5, dash: null, text: "#5b6470" },
};

function drawWires() {
  const found = state.found;
  if (!found || !found.links) return;
  const host = $("path");
  const wires = $("wires");
  const base = host.getBoundingClientRect();
  const place = (node) => {
    const box = node.getBoundingClientRect();
    return { left: box.left - base.left + host.scrollLeft, right: box.right - base.left + host.scrollLeft,
             top: box.top - base.top + host.scrollTop, height: box.height };
  };
  wires.setAttribute("width", host.scrollWidth);
  wires.setAttribute("height", host.scrollHeight);
  wires.replaceChildren();

  const defs = svg("defs", {});
  for (const [name, style] of Object.entries(STYLE)) {
    const marker = svg("marker", { id: "head-" + name, viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto" });
    marker.append(svg("path", { d: "M0 0 L10 5 L0 10 z", fill: style.stroke }));
    defs.append(marker);
  }
  wires.append(defs);
  const labels = [];

  const wire = (from, to, kind, label, labelAt, crossed) => {
    const style = STYLE[kind];
    const bend = Math.max(40, Math.abs(to.x - from.x) * 0.45);
    const way = to.x < from.x ? -1 : 1;
    const c1 = { x: from.x + way * bend, y: from.y };
    const c2 = { x: to.x - way * bend, y: to.y };
    const path = svg("path", {
      d: `M${from.x} ${from.y} C${c1.x} ${c1.y} ${c2.x} ${c2.y} ${to.x} ${to.y}`,
      fill: "none", stroke: style.stroke, "stroke-width": style.width, "marker-end": `url(#head-${kind})`,
      "data-link": kind,
    });
    if (style.dash) path.setAttribute("stroke-dasharray", style.dash);
    wires.append(path);
    const point = (t) => {
      const u = 1 - t;
      return {
        x: u * u * u * from.x + 3 * u * u * t * c1.x + 3 * u * t * t * c2.x + t * t * t * to.x,
        y: u * u * u * from.y + 3 * u * u * t * c1.y + 3 * u * t * t * c2.y + t * t * t * to.y,
      };
    };
    if (crossed) {
      const at = point(0.62);
      wires.append(svg("path", { d: `M${at.x - 6} ${at.y - 6} L${at.x + 6} ${at.y + 6} M${at.x + 6} ${at.y - 6} L${at.x - 6} ${at.y + 6}`,
                                 stroke: "#b3261e", "stroke-width": 2.2, fill: "none" }));
    }
    if (label) {
      // A ruled-out link carries its name beside the cross, away from the other labels.
      const at = crossed ? point(0.62) : point(labelAt);
      const text = crossed
        ? svg("text", { x: at.x + 11, y: at.y - 8, "text-anchor": "start", fill: style.text, "text-decoration": "line-through" })
        : svg("text", { x: at.x, y: at.y - 5, "text-anchor": "middle", fill: style.text });
      if (kind === "PLAIN") text.setAttribute("font-size", "9.5");
      text.textContent = label;
      labels.push(text);
    }
  };

  const airport = host.querySelector("[data-airport]");
  const airportBox = place(airport);
  host.querySelectorAll("[data-owner]").forEach((node, index) => {
    const box = place(node);
    wire({ x: box.right, y: box.top + 20 }, { x: airportBox.left, y: airportBox.top + 20 + index * 12 }, "PLAIN", index ? null : "OWNS", 0.5);
  });
  const runwayNodes = new Map();
  host.querySelectorAll("[data-runway]").forEach((node, index) => {
    const box = place(node);
    runwayNodes.set(node.dataset.runway, box);
    wire({ x: airportBox.right, y: airportBox.top + 20 + index * 10 }, { x: box.left, y: box.top + 20 }, "PLAIN", index ? null : "HAS_RUNWAY", 0.5);
  });

  const itemNodes = new Map();
  host.querySelectorAll("[data-item]").forEach((node) => itemNodes.set(node.dataset.item, place(node)));
  const states = linkStates(found).filter((link) => itemNodes.has(link.item) && runwayNodes.has(link.runway));
  const leaving = new Map();
  const arriving = new Map();
  for (const link of states) {
    leaving.set(link.item, (leaving.get(link.item) || 0) + 1);
    arriving.set(link.runway, (arriving.get(link.runway) || 0) + 1);
  }
  const left = new Map();
  const arrived = new Map();
  for (const link of states) {
    const item = itemNodes.get(link.item);
    const runway = runwayNodes.get(link.runway);
    const i = left.get(link.item) || 0;
    const j = arrived.get(link.runway) || 0;
    left.set(link.item, i + 1);
    arrived.set(link.runway, j + 1);
    const spread = Math.min(item.height, 56);
    const from = { x: item.left, y: item.top + 14 + (spread - 20) * (i + 0.5) / leaving.get(link.item) };
    const to = { x: runway.right, y: runway.top + runway.height * (j + 1) / (arriving.get(link.runway) + 1) };
    const label = link.state === "FUNDS" ? "FUNDS · " + link.basis : link.state;
    wire(from, to, link.state, label, 0.36, link.state === "RULED_OUT");
  }
  // Labels go on last, so no line runs over a word.
  wires.append(...labels);
  $("path").dataset.links = states.map((link) => link.state).sort().join(" ");
}

// ------------------------------------------------------------------------------------------------
// What ran, and the button that runs a rule again.

function showRan(line, steps, open) {
  $("ran-line").textContent = line;
  const show = (index) => {
    $("cypher").textContent = steps[index].cypher;
    [...$("steps").children].forEach((button, at) => button.setAttribute("aria-pressed", String(at === index)));
  };
  $("steps").replaceChildren(...steps.map((step, index) =>
    el("button", { type: "button", onclick: () => show(index) }, step.label + (step.ms === null ? "" : "  " + millis(step.ms)))));
  show(Math.max(0, open));
}

async function runRule() {
  const key = $("rule-pick").value;
  $("run").disabled = true;
  try {
    const done = await ask("rule", { key });
    $("run-result").textContent = key + ": " + number(done.rows.length) + " rows in " + millis(done.ms);
    showRan("Rule " + key + " ran again as a plain query, read from its Rule node. It wrote nothing.",
            [{ label: key, ms: done.ms, cypher: done.cypher }], 0);
  } finally {
    $("run").disabled = false;
  }
}

// ------------------------------------------------------------------------------------------------
// Remove one sentence, derive again, and show what changed. And put it back.

function ruleSteps(derived, first) {
  return [first].concat(derived.steps.map((step) => ({
    label: step.key, ms: step.ms,
    cypher: "// " + step.key + " " + step.slug + ", read from its Rule node in the graph\n" + step.cypher,
  })));
}

async function rederived(done, firstStep, sentenceLine) {
  const before = { rules: $("verdict").dataset.rules, counts: state.counts };
  const moved = await showCounts(before.counts);
  state.busy = false;
  await drawMoney(null);
  const after = $("verdict").dataset.rules;
  state.change =
    sentenceLine + " " + done.derived.steps.length + " rules ran again in " + millis(done.derived.ms) + ". " +
    (before.rules === after ? "The findings on this runway did not change."
      : "The findings on this runway changed: " + (before.rules || "none") + " became " + (after || "none") + ".") +
    (moved.length ? " Rule counts: " + moved.join(", ") + "." : "");
  drawVerdict(state.found);
  $("size").textContent = number(done.size.nodes) + " nodes · " + number(done.size.links) + " links";
  const steps = ruleSteps(done.derived, firstStep);
  showRan(sentenceLine + " Then the Cypher of all " + done.derived.steps.length + " Rule nodes ran again, in their stored order: " +
          millis(done.derived.ms) + " in the engine. V4 is the rule that rules a runway out.",
          steps, steps.findIndex((step) => step.label === "V4"));
  if (state.rule && !$("search").value) await pickRule(state.rule);
}

function setBusy() {
  state.busy = true;
  document.querySelectorAll(".remove, .restore").forEach((button) => { button.disabled = true; });
}

async function remove(quote, grant) {
  if (state.busy) return;
  setBusy();
  const done = await ask("remove", { mention: quote.mention });
  state.removed.push({ mention: quote.mention, saved: done.saved, quote, grant: grant.grant,
                       items: done.saved.items.map((row) => row[0]),
                       at: state.found.case.code + " " + state.found.case.rwy_id });
  await rederived(done, { label: "remove", ms: done.ms, cypher: done.cypher }, "One sentence was removed from the graph.");
}

async function restore(entry) {
  if (state.busy) return;
  setBusy();
  const done = await ask("restore", { saved: entry.saved });
  state.removed = state.removed.filter((one) => one !== entry);
  await rederived(done, { label: "put back", ms: done.ms, cypher: done.cypher }, "The sentence was put back.");
}

// ------------------------------------------------------------------------------------------------

async function start() {
  const t0 = performance.now();
  const [started, numbers] = await Promise.all([
    ask("start"),
    fetch("numbers.json").then((response) => {
      if (!response.ok) throw new Error("numbers.json: HTTP " + response.status);
      return response.json();
    }),
  ]);
  state.meta = started.meta;
  state.numbers = numbers;
  showStatus(started, started.size);
  showHeadline();
  await showCounts(null);

  $("examples").replaceChildren(...state.meta.cases.map((one) =>
    el("button", { type: "button", "data-case": one.role, onclick: () => select(one) }, one.label, el("small", {}, one.name))));
  $("rule-pick").replaceChildren(...state.counts.map((row) => el("option", { value: row.rule }, row.rule + " " + words(row.slug))));
  $("run").addEventListener("click", runRule);
  $("search").addEventListener("input", onSearch);
  window.addEventListener("resize", drawWires);

  await select(state.meta.cases[0]);
  const first = state.counts.find((row) => row.about === "Runway");
  if (first) await pickRule(first.rule);
  document.body.dataset.readyMs = String(Math.round(performance.now() - t0));
}

start().catch((error) => fail(error.message));
