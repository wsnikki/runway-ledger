// Runway Ledger: the page. It draws what the Relate engine in the worker answers.
// It holds no Cypher and no data of its own: both come from data.json, through the worker.

import { repositoryAddress } from "./repo.js";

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
  for (const child of children.flat(3)) {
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
  current: null, // { airport, runway } or { owner }
  grants: [],
  removed: [], // sentences taken out of the graph in this tab, each with what puts it back
  drawing: 0,
  busy: false,
};

// What the phase sentences of an award record say the grant pays for, when it is not the pavement.
const PAYS_FOR_NOTE = {
  "land acquisition": "By the record this grant pays for land acquisition, not for work on the pavement.",
  design: "By the record this grant pays for design only.",
  "environmental study": "By the record this grant pays for an environmental study only, not for work on the pavement.",
};

// ------------------------------------------------------------------------------------------------
// The top of the page: status, the headline numbers, the rule counts.

function showStatus(started, size) {
  const store = state.numbers.store;
  $("status").replaceChildren(
    el("b", {}, "Relate " + started.engine + " in your browser"),
    " · ",
    el("span", { id: "size" }, number(size.nodes) + " nodes · " + number(size.links) + " links"),
    el("span", { class: "long" },
      " (WebAssembly, in memory) · loaded in " + seconds(started.load_ms) + ", " + started.derived.steps.length +
        " rules derived in " + seconds(started.derive_ms),
      el("br"),
      "a slice of " + store.file + " · " + number(state.numbers.slice.findings_derived) + " findings, the same as the file"),
  );
}

function showHeadline() {
  const head = state.numbers.headline;
  $("headline").replaceChildren(
    el("b", {}, number(head.work_items_for_runway_work)),
    " federal grant lines pay for runway work. Named by the FAA grant file: ",
    el("b", { class: "zero" }, number(head.named_by_the_faa_grant_file)),
    ". Named by the award record on USAspending.gov: ",
    el("b", { class: "share" }, number(head.named_by_the_award_record) + " (" + head.share_named_by_the_award_record + ")"),
    ".",
  );
}

function showFoot() {
  const store = state.numbers.store;
  const parts = state.numbers.parts;
  const slice = state.numbers.slice;
  const address = repositoryAddress(window.location);
  if (address) $("repo").setAttribute("href", address);
  $("foot").replaceChildren(
    el("p", {},
      "This page holds a slice: the " + number(slice.airports) + " airports that a finding touches, " +
      number(slice.nodes_after_derive) + " nodes after the rules ran. It gives every one of the " +
      number(slice.findings_derived) + " findings of the full graph. The numbers in the top line were counted on the full graph."),
    el("p", {},
      "The full graph is the file " + store.file + " in the repository: " + number(store.nodes) + " nodes and " +
      number(store.links) + " links. The whole FAA register is loaded, so most of it is private-use airfields: " +
      number(parts.private_use_nodes) + " nodes are " + number(parts.private_use.airports) + " private-use airfields with their " +
      number(parts.private_use.runways) + " runways, helipads and water lanes and " + number(parts.private_use.readings) +
      " readings. They are kept so the register is whole, and no rule reads them. The working set is the public-use part: " +
      number(parts.working_set_nodes) + " nodes."),
    el("p", {},
      "An award record is the record of a grant on USAspending.gov; the FAA files its text. Condition grades are last reported " +
      "values of FAA cycle " + store.latest_cycle + ". A finding is a reason to look, not a verdict. United States only."),
    el("p", {},
      "The code, the rules and the full graph are in the repository this page is published from. Its README is at the top of it",
      address ? [": ", el("a", { href: address }, address), "."] : "; this page is its folder docs/demo."),
  );
}

async function showCounts(previous) {
  state.counts = (await query("counts")).rows;
  const before = new Map((previous || []).map((row) => [row.rule, row.findings]));
  const moved = [];
  $("rules").replaceChildren(
    ...state.counts.map((row) => {
      const changed = before.has(row.rule) && before.get(row.rule) !== row.findings;
      if (changed) moved.push(row.rule + " " + before.get(row.rule) + " to " + row.findings);
      return el(
        "button",
        { type: "button", "data-rule": row.rule, "data-about": row.about, "aria-pressed": String(state.rule === row.rule),
          class: changed ? "moved" : null, title: row.rule + ". " + row.title, onclick: () => pickRule(row.rule) },
        el("b", {}, number(row.findings)),
        el("i", {}, row.rule),
        el("span", {}, words(row.slug)),
      );
    }),
  );
  return moved;
}

// A rule flags runways, or airports (R11), or owners (R12). Each has its own list query.
const LIST_OF = { Runway: "flagged", Airport: "flagged_airports", Sponsor: "flagged_owners" };

async function pickRule(rule) {
  state.rule = rule;
  $("search").value = "";
  for (const button of $("rules").children) button.setAttribute("aria-pressed", String(button.dataset.rule === rule));
  const row = state.counts.find((one) => one.rule === rule);
  const found = (await query(LIST_OF[row.about] || "flagged", { rule })).rows;
  showList(row.rule + ". " + row.title + ": " + found.length, found, null);
}

function showList(title, rows, none) {
  $("list-title").textContent = title;
  const seen = new Set();
  const items = [];
  for (const row of rows) {
    const key = row.owner || row.runway || row.airport;
    if (seen.has(key)) continue;
    seen.add(key);
    const open = row.owner ? () => selectOwner({ owner: row.owner })
      : row.runway ? () => select({ airport: row.airport, runway: row.runway }) : null;
    items.push(
      el("li", {},
        el("button", { type: "button", "data-open": row.owner ? "owner" : "runway", disabled: open ? null : "", onclick: open },
          row.owner
            ? [el("b", {}, row.name), el("small", {}, "owner on the FAA record, " + (row.state || ""))]
            : [el("b", {}, row.code + (row.rwy_id ? " " + row.rwy_id : "")), row.rules && row.rules.length ? "  " + row.rules.join(" ") : "",
               el("small", {}, row.name + ", " + row.city + " " + (row.state || ""))],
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
  // A case picked from a list further down the page is shown from its top.
  if (state.current) window.scrollTo(0, 0);
  state.current = { airport: ref.airport, runway: ref.runway };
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
    // Findings about the runway, and those about its airport (R11) and its owner (R12).
    subjects: [state.current.runway, state.current.airport].concat(found.owners.map((row) => row.key)),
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
  document.body.dataset.view = "runway";
  document.body.dataset.ready = "1";
}

function drawVerdict(found) {
  const one = found.case;
  const own = found.findings.filter((row) => row.about === "Runway");
  const wider = found.findings.filter((row) => row.about !== "Runway");
  const money = own.find((row) => /^R[1-6]$/.test(row.rule)) || own[0];
  const latest = found.readings[found.readings.length - 1];
  const box = $("verdict");
  box.dataset.rules = own.map((row) => row.rule).join(" ");
  box.replaceChildren(
    el("h2", {}, one.code + " " + one.rwy_id + " · " + one.airport_name + ", " + one.city + " " + (one.state || "")),
    el("p", { id: "verdict-text" }, money ? money.detail
      : "No rule flags this runway. Last reported " + (latest && latest.grade ? latest.grade : "with no grade") + "."),
    el("div", { class: "chips" },
      own.length || wider.length ? "Findings:" : null,
      own.map((row) => el("span", { class: "chip", title: row.title }, row.rule + " " + words(row.slug))),
      wider.map((row) => row.about === "Sponsor"
        ? el("button", { type: "button", class: "chip", title: row.detail, onclick: () => selectOwner({ owner: row.subject_key }) },
            row.rule + " " + words(row.slug) + ": open the owner's path")
        : el("span", { class: "chip", title: row.detail }, row.rule + " " + words(row.slug) + " (about the airport)")),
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

function recordLink(address) {
  return address ? el("a", { href: address, target: "_blank", rel: "noopener" }, "Award record on USAspending.gov") : null;
}

function sentenceBox(quote, grant) {
  return el("div", { class: "sentence", "data-mention": quote.mention },
    el("q", {}, marked(quote.quote, quote.names)),
    el("div", { class: "row" },
      el("button", { type: "button", class: "remove", disabled: state.busy ? "" : null, onclick: () => remove(quote, grant) },
        "Remove this sentence"),
      recordLink(grant.record_url),
    ),
  );
}

function removedBox(entry) {
  return el("div", { class: "sentence removed", "data-mention": entry.mention },
    el("q", {}, entry.quote.quote),
    el("div", { class: "row" },
      el("button", { type: "button", class: "restore", disabled: state.busy ? "" : null, onclick: () => restore(entry) }, "Put it back"),
      "Removed from the graph in this tab.",
    ),
  );
}

// The one state a work item has towards a runway: FUNDS wins, then RULED_OUT, then MAY_FUND.
function linkStates(links) {
  const byPair = new Map();
  for (const link of links) {
    const name = link.item + "\n" + link.runway;
    const held = byPair.get(name) || { item: link.item, runway: link.runway, rwy_id: link.rwy_id, types: new Set(), basis: null };
    held.types.add(link.type);
    if (link.type === "FUNDS") held.basis = link.basis;
    byPair.set(name, held);
  }
  return [...byPair.values()].map((held) => Object.assign(held, {
    state: held.types.has("FUNDS") ? "FUNDS" : held.types.has("RULED_OUT") ? "RULED_OUT" : "MAY_FUND",
  }));
}

// The links of one work item in words. A narrow screen shows these lines in place of the drawn links.
function stateLines(item, states) {
  const mine = states.filter((link) => link.item === item);
  if (!mine.length) return null;
  return el("div", { class: "states" }, mine.map((link) =>
    el("span", { class: link.state },
      link.state === "FUNDS" ? "FUNDS runway " + link.rwy_id + " · " + link.basis
        : link.state === "RULED_OUT" ? "RULED_OUT for runway " + link.rwy_id
        : "MAY_FUND runway " + link.rwy_id + ": a candidate")));
}

function heads() {
  return el("div", { class: "heads" },
    el("h3", {}, "Owner and airport"),
    el("h3", {}, "Runway, last reported"),
    el("h3", {}, "Money link"),
    el("h3", {}, "Grants, work items, and the sentence of the award record"));
}

function airportNode(row, note) {
  return el("div", { class: "node", "data-airport": row.airport },
    el("b", {}, row.code),
    el("small", {}, row.airport_name),
    row.city ? el("small", {}, row.city + (row.state_name ? ", " + row.state_name : "")) : null,
    note ? el("small", {}, note) : null,
  );
}

function grantLine(grant) {
  return el("small", {}, ["FY" + grant.year, grant.grant, "awarded " + grant.awarded, "$" + number(grant.usd),
                          grant.block_grant ? "state block grant" : null].filter(Boolean).join(" · "));
}

function drawColumns(found) {
  const one = found.case;
  const thisRunway = found.runways.find((row) => row.key === one.runway);
  const others = found.runways.filter((row) => row.key !== one.runway);
  const latest = found.readings[found.readings.length - 1];
  const states = linkStates(found.links);

  const readings = [];
  found.readings.forEach((row, index) => {
    if (index) readings.push(el("span", { class: "arrow", title: "NEXT" }, "→"));
    readings.push(el("span", { class: "grade " + gradeClass(row.grade), title: "FAA cycle of " + row.cycle },
      row.grade || "no grade", el("br"), el("small", {}, row.cycle.slice(0, 7))));
  });

  const owners = el("div", { class: "owners" },
    found.owners.map((row) => el("div", { class: "node", "data-owner": row.key },
      el("b", {}, row.name),
      row.spellings.map((other) => el("small", {}, other.link + ": " + other.name)),
    )),
    found.owners.length ? null : el("p", { class: "more" }, "No owner on the FAA record."),
  );

  const runwayNode = (row, isThis) => el("div", { class: "node " + (isThis ? "this" : "other"), "data-runway": row.key, "data-of": one.airport },
    el("b", {}, "Runway " + row.rwy_id),
    el("small", {}, [row.length_ft ? number(row.length_ft) + " ft" : null, row.surface, row.role].filter(Boolean).join(", ")),
    isThis
      ? [el("div", { class: "readings", title: "Last reported grade in each FAA cycle loaded" }, readings),
         latest && latest.remark ? el("div", { class: "remark" }, "Inspector: \u201c" + latest.remark + "\u201d") : null]
      : el("div", { class: "readings" }, el("span", { class: "grade " + gradeClass(row.grade) }, row.grade || "no grade")),
  );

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
      grantLine(grant),
      onRunway.map((item) => {
        const quotes = quotesOf.get(item.key) || [];
        const gone = state.removed.filter((entry) => entry.items.includes(item.key));
        return el("div", { class: "item", "data-item": item.key },
          el("b", {}, item.text),
          stateLines(item.key, states),
          quotes.map((quote) => sentenceBox(quote, grant)),
          gone.map((entry) => removedBox(entry)),
          quotes.length && PAYS_FOR_NOTE[grant.pays_for] ? el("p", { class: "phase" }, PAYS_FOR_NOTE[grant.pays_for]) : null,
          quotes.length || gone.length ? null
            : el("p", { class: "silent" }, grant.record ? "No sentence of the award record names a runway for this item."
                                                        : "No award record was found for this grant."),
        );
      }),
    ));
  }

  const band = el("div", { class: "band" },
    el("div", { class: "a" }, owners, airportNode(
      { airport: one.airport, code: one.code, airport_name: one.airport_name, city: one.city, state_name: one.state_name },
      one.npias ? "in the national plan" : "outside the national plan")),
    el("div", { class: "b" }, thisRunway ? runwayNode(thisRunway, true) : null, others.map((row) => runwayNode(row, false))),
    el("div", { class: "gap" }),
    el("div", { class: "d" },
      grants,
      grants.length ? null : el("p", { class: "more" }, "No runway work is in the grants loaded for this airport."),
      otherWork ? el("p", { class: "more" }, number(otherWork) + " other work item(s) at this airport are not runway work.") : null),
  );
  $("columns").replaceChildren(heads(), band);
  $("path").dataset.wires = JSON.stringify(states.map((link) => [link.item, link.runway, link.state, link.basis]));
}

// ------------------------------------------------------------------------------------------------
// One owner, for rule R12: a runway with nothing funded at one airport, runway money at another.

async function selectOwner(ref) {
  const turn = ++state.drawing;
  const ran = [];
  const run = async (name) => {
    const done = await query(name, { owner: ref.owner });
    ran.push({ label: name.replace("owner_", "").replace("owner", "owner and finding"), ms: done.ms, cypher: done.cypher });
    return done.rows;
  };
  const found = { owner: await run("owner"), here: await run("owner_here"), there: await run("owner_there"), path: await run("owner_path") };
  if (turn !== state.drawing || !found.owner.length) return;
  if (state.current) window.scrollTo(0, 0);
  state.current = { owner: ref.owner };
  state.found = null;
  state.change = null;
  for (const button of $("rules").children) button.classList.remove("moved");
  drawOwner(found);
  drawWires();
  const total = ran.reduce((sum, step) => sum + step.ms, 0);
  showRan(ran.length + " queries drew this owner, " + millis(total) + " in the engine. The last one is the walk itself, as one path pattern.",
          ran, ran.length - 1);
  document.body.dataset.view = "owner";
  document.body.dataset.ready = "1";
}

function drawOwner(found) {
  const owner = found.owner[0];
  const finding = found.owner.find((row) => row.slug === "one-owner-two-airports");
  const box = $("verdict");
  box.dataset.rules = found.owner.filter((row) => row.rule).map((row) => row.rule).join(" ");
  const walks = found.path.length;
  const longest = found.path.reduce((most, row) => Math.max(most, row.links_walked), 0);
  box.replaceChildren(
    el("h2", {}, owner.name + " · one owner, " + number(new Set(found.here.concat(found.there).map((row) => row.airport)).size) + " airports"),
    el("p", { id: "verdict-text" }, finding ? finding.detail : "No rule flags this owner now."),
    el("div", { class: "chips" },
      finding ? ["Finding:", el("span", { class: "chip", title: finding.title }, finding.rule + " " + words(finding.slug))] : null,
      walks ? el("span", {}, "The walk: runway, airport, owner, airport, runway, work item, grant, recipient. " +
        number(walks) + " walk(s) of " + longest + " links.") : null,
    ),
    el("div", { id: "change", hidden: "" }),
  );

  const ownerNode = el("div", { class: "owners" }, el("div", { class: "node", "data-owner": owner.key },
    el("b", {}, owner.name), el("small", {}, "owner on the FAA record" + (owner.state ? ", " + owner.state : ""))));

  const runwayNode = (row, flag) => el("div", { class: "node " + (flag ? "this" : "other"), "data-runway": row.runway, "data-of": row.airport },
    el("b", {}, "Runway " + row.rwy_id),
    el("small", {}, [row.length_ft ? number(row.length_ft) + " ft" : null, row.surface, row.role].filter(Boolean).join(", ")),
    el("div", { class: "readings" }, el("span", { class: "grade " + gradeClass(row.grade) }, row.grade || "no grade")),
    flag ? el("span", { class: "flag" }, flag) : null,
    row.remark ? el("div", { class: "remark" }, "Inspector: \u201c" + row.remark + "\u201d") : null,
  );

  const bands = [];
  // Here: the airports with a runway that rule R4 flags. No money link reaches them.
  const hereAirports = new Map();
  for (const row of found.here) {
    if (!hereAirports.has(row.airport)) hereAirports.set(row.airport, []);
    hereAirports.get(row.airport).push(row);
  }
  for (const rows of hereAirports.values()) {
    bands.push(el("div", { class: "band", "data-side": "here" },
      el("div", { class: "a" }, airportNode(rows[0], "nothing funded here")),
      el("div", { class: "b" }, rows.map((row) => runwayNode(row, row.rule + " " + words(row.slug)))),
      el("div", { class: "gap" }),
      el("div", { class: "d" }, el("p", { class: "more" }, rows[0].detail)),
    ));
  }
  // There: the airports of the same owner where a work item FUNDS a runway.
  const links = [];
  const thereAirports = new Map();
  for (const row of found.there) {
    if (!thereAirports.has(row.airport)) thereAirports.set(row.airport, []);
    thereAirports.get(row.airport).push(row);
    links.push({ item: row.item, runway: row.runway, rwy_id: row.rwy_id, type: "FUNDS", basis: row.basis });
  }
  const states = linkStates(links);
  for (const rows of thereAirports.values()) {
    const runways = new Map(rows.map((row) => [row.runway, row]));
    const grants = new Map();
    for (const row of rows) {
      if (!grants.has(row.grant)) grants.set(row.grant, { grant: row, items: new Map() });
      const held = grants.get(row.grant).items;
      if (!held.has(row.item)) held.set(row.item, { row, quotes: new Set() });
      row.quotes.forEach((quote) => held.get(row.item).quotes.add(quote));
    }
    bands.push(el("div", { class: "band", "data-side": "there" },
      el("div", { class: "a" }, airportNode(rows[0], "runway money here")),
      el("div", { class: "b" }, [...runways.values()].map((row) => runwayNode(row, null))),
      el("div", { class: "gap" }),
      el("div", { class: "d" }, [...grants.values()].map((held) => el("div", { class: "grant" },
        grantLine(held.grant),
        el("small", {}, "received by " + held.grant.recipient + " (" + held.grant.walked + ")"),
        [...held.items.values()].map((item) => el("div", { class: "item", "data-item": item.row.item },
          el("b", {}, item.row.text),
          stateLines(item.row.item, states),
          [...item.quotes].sort().map((quote) => el("div", { class: "sentence" },
            el("q", {}, marked(quote, [...runways.values()].map((row) => row.rwy_id))),
            el("div", { class: "row" }, recordLink(held.grant.record_url)))),
          PAYS_FOR_NOTE[held.grant.pays_for] ? el("p", { class: "phase" }, PAYS_FOR_NOTE[held.grant.pays_for]) : null,
        )),
      ))),
    ));
  }
  if (bands.length) bands[0].querySelector(".a").prepend(ownerNode);
  $("columns").replaceChildren(heads(), ...(bands.length ? bands : [ownerNode]));
  $("path").dataset.wires = JSON.stringify(states.map((link) => [link.item, link.runway, link.state, link.basis]));
}

// ------------------------------------------------------------------------------------------------
// The links, drawn over the boxes.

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
  const host = $("path");
  const wires = $("wires");
  if (!host.dataset.wires) return;
  const states = JSON.parse(host.dataset.wires).map(([item, runway, kind, basis]) => ({ item, runway, state: kind, basis }));
  const base = host.getBoundingClientRect();
  const place = (node) => {
    const box = node.getBoundingClientRect();
    return { left: box.left - base.left + host.scrollLeft, right: box.right - base.left + host.scrollLeft,
             top: box.top - base.top + host.scrollTop, bottom: box.bottom - base.top + host.scrollTop, height: box.height };
  };
  wires.setAttribute("width", host.clientWidth);
  wires.setAttribute("height", host.scrollHeight);
  wires.replaceChildren();

  const defs = svg("defs", {});
  for (const [name, style] of Object.entries(STYLE)) {
    const marker = svg("marker", { id: "head-" + name, viewBox: "0 0 10 10", refX: 9, refY: 5, markerUnits: "userSpaceOnUse",
                                   markerWidth: 10, markerHeight: 10, orient: "auto" });
    marker.append(svg("path", { d: "M0 0 L10 5 L0 10 z", fill: style.stroke }));
    defs.append(marker);
  }
  wires.append(defs);
  const labels = [];

  const wire = (from, to, kind, label, labelAt, crossed) => {
    const style = STYLE[kind];
    const bend = Math.max(30, Math.abs(to.x - from.x) * 0.45);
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
        ? svg("text", { x: at.x + 10, y: at.y - 7, "text-anchor": "start", fill: style.text })
        : svg("text", { x: at.x, y: at.y - 5, "text-anchor": "middle", fill: style.text });
      text.textContent = label;
      labels.push(text);
    }
  };

  // OWNS: from under the owner, down the left edge, into each airport of the column below it.
  const airports = new Map();
  host.querySelectorAll("[data-airport]").forEach((node) => airports.set(node.dataset.airport, place(node)));
  host.querySelectorAll("[data-owner]").forEach((node, index) => {
    const owner = place(node);
    const x = owner.left + 7 + index * 5;
    for (const box of airports.values()) {
      const y = box.top + 18 + index * 6;
      wires.append(svg("path", {
        d: `M${x} ${owner.bottom} V${y - 6} Q${x} ${y} ${x + 6} ${y} H${box.left}`,
        fill: "none", stroke: STYLE.PLAIN.stroke, "stroke-width": STYLE.PLAIN.width, "marker-end": "url(#head-PLAIN)", "data-link": "OWNS",
      }));
    }
  });
  // HAS_RUNWAY: from each airport to its runways.
  const runwayNodes = new Map();
  const leaving = new Map();
  host.querySelectorAll("[data-runway]").forEach((node) => {
    const box = place(node);
    runwayNodes.set(node.dataset.runway, box);
    const airport = airports.get(node.dataset.of);
    if (!airport) return;
    const index = leaving.get(node.dataset.of) || 0;
    leaving.set(node.dataset.of, index + 1);
    wire({ x: airport.right, y: airport.top + 18 + index * 9 }, { x: box.left, y: box.top + 18 }, "PLAIN", null, 0.5);
  });

  // The money links: FUNDS, MAY_FUND, RULED_OUT, from a work item to a runway.
  const itemNodes = new Map();
  host.querySelectorAll("[data-item]").forEach((node) => itemNodes.set(node.dataset.item, place(node)));
  const drawn = states.filter((link) => itemNodes.has(link.item) && runwayNodes.has(link.runway));
  const going = new Map();
  const arriving = new Map();
  for (const link of drawn) {
    going.set(link.item, (going.get(link.item) || 0) + 1);
    arriving.set(link.runway, (arriving.get(link.runway) || 0) + 1);
  }
  const left = new Map();
  const arrived = new Map();
  for (const link of drawn) {
    const item = itemNodes.get(link.item);
    const runway = runwayNodes.get(link.runway);
    const i = left.get(link.item) || 0;
    const j = arrived.get(link.runway) || 0;
    left.set(link.item, i + 1);
    arrived.set(link.runway, j + 1);
    const spread = Math.min(item.height, 56);
    const from = { x: item.left, y: item.top + 14 + (spread - 20) * (i + 0.5) / going.get(link.item) };
    const to = { x: runway.right, y: runway.top + runway.height * (j + 1) / (arriving.get(link.runway) + 1) };
    const label = link.state === "FUNDS" ? "FUNDS · " + link.basis : link.state;
    wire(from, to, link.state, label, 0.42, link.state === "RULED_OUT");
  }
  // Labels go on last, so no line runs over a word.
  wires.append(...labels);
  host.dataset.links = states.map((link) => link.state).sort().join(" ");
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
    if (done.rows === null) {
      // A verdict rule writes links, so it is shown as its Rule node holds it, and not run here.
      $("run-result").textContent = key + ": a verdict rule. It ran when the page loaded, and runs again when a sentence is removed.";
      showRan("Rule " + key + " as its Rule node holds it. It writes links, so this button shows it and does not run it.",
              [{ label: key, ms: null, cypher: done.cypher }], 0);
      return;
    }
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
  const key = (slug) => (done.derived.steps.find((step) => step.slug === slug) || {}).key;
  const match = key("sentence-of-the-work-item");
  const out = key("ruled-out-by-item-sentence");
  showRan(sentenceLine + " Then the Cypher of all " + done.derived.steps.length + " Rule nodes ran again, in their stored order: " +
          millis(done.derived.ms) + " in the engine. " + match + " ties a sentence to its work item, and " + out +
          " is the rule that rules a runway out.",
          steps, steps.findIndex((step) => step.label === out));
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
                       items: done.saved.items,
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
  showFoot();
  await showCounts(null);

  $("examples").replaceChildren(...state.meta.cases.map((one) =>
    el("button", { type: "button", "data-case": one.role, onclick: () => (one.owner ? selectOwner(one) : select(one)) },
      one.label, el("small", {}, one.name))));
  $("rule-pick").replaceChildren(
    ...state.counts.map((row) => el("option", { value: row.rule }, row.rule + " " + words(row.slug))),
    ...started.derived.steps.filter((step) => step.kind === "verdict").map((step) =>
      el("option", { value: step.key }, step.key + " " + words(step.slug) + " (read)")));
  $("run").addEventListener("click", runRule);
  $("search").addEventListener("input", onSearch);
  window.addEventListener("resize", drawWires);

  await select(state.meta.cases[0]);
  const first = state.counts.find((row) => row.about === "Runway");
  if (first) await pickRule(first.rule);
  document.body.dataset.readyMs = String(Math.round(performance.now() - t0));
}

start().catch((error) => fail(error.message));
