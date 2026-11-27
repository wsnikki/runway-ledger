// Run the page's engine under Node on docs/demo/data.json and print what it answers, as JSON.
// tests/test_web_parity.py runs the same statements on the store file and compares.
//
//   node tests/web_parity.mjs docs/demo [another data.json]
//
// It uses the same worker.js the page uses, and the same vendored engine.

import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const folder = resolve(process.argv[2] || "docs/demo");
const engine = await import(pathToFileURL(join(folder, "vendor", "relate.js")).href);
engine.initSync({ module: readFileSync(join(folder, "vendor", "relate_bg.wasm")) });
const { run, load, derive, readRule, removeSentence, restoreSentence, RelateDb } = await import(
  pathToFileURL(join(folder, "worker.js")).href
);

const data = JSON.parse(readFileSync(process.argv[3] || join(folder, "data.json"), "utf8"));
const db = new RelateDb();

let started = performance.now();
load(db, data);
const loadMs = performance.now() - started;
started = performance.now();
const derived = derive(db, data);
const deriveMs = performance.now() - started;

const rules = {};
for (const step of derived.steps) {
  rules[step.key] = step.kind === "finding" ? readRule(db, data, step.key).rows : null;
}

const stored = run(
  db,
  "MATCH (r:Rule)<-[:FROM_RULE]-(f:Finding)-[:ABOUT]->(s) " +
    "RETURN r.key AS rule, s.key AS subject, f.at AS at, f.detail AS detail, [(f)-[:BECAUSE_OF]->(e) | e.key] AS evidence",
).rows;

const verdicts = {};
for (const [name, cypher] of Object.entries(data.parity.verdicts)) {
  verdicts[name] = run(db, cypher, { airports: data.meta.airports }).rows;
}

// The queries that draw one case of the page: a runway, or for rule R12 the path of one owner.
function draw(one) {
  const answers = {};
  if (one.owner) {
    for (const name of data.parity.owner) answers[name] = run(db, data.queries[name], { owner: one.owner }).rows;
    return answers;
  }
  const params = { airport: one.airport, runway: one.runway };
  answers.grants = run(db, data.queries.grants, params).rows;
  answers.owners = run(db, data.queries.owners, params).rows;
  params.grants = answers.grants.map((row) => row.grant);
  params.subjects = [one.runway, one.airport].concat(answers.owners.map((row) => row.key));
  for (const name of data.parity.runway) {
    if (!(name in answers)) answers[name] = run(db, data.queries[name], params).rows;
  }
  return answers;
}

const cases = {};
for (const one of data.meta.cases) cases[one.name] = draw(one);

// The rule counts, and for each rule the list of runways, airports or owners it flags.
const lists = { counts: run(db, data.queries.counts).rows };
for (const name of data.parity.lists) {
  lists[name] = {};
  for (const row of lists.counts) lists[name][row.rule] = run(db, data.queries[name], { rule: row.rule }).rows;
}

// Remove one sentence of the opening case, derive, look, put it back, derive, look.
const first = data.meta.cases[0];
const sentence = cases[first.name].quotes.find((row) => row.basis === "item sentence");
let retraction = null;
if (sentence) {
  const before = draw(first);
  const removed = removeSentence(db, data, sentence.mention);
  const without = draw(first);
  const back = restoreSentence(db, data, removed.saved);
  const after = draw(first);
  retraction = {
    case: first.name,
    mention: sentence.mention,
    before: { links: before.links, findings: before.findings },
    without: { links: without.links, findings: without.findings },
    after: { links: after.links, findings: after.findings },
    derive_ms: [removed.derived.ms, back.derived.ms],
  };
}

process.stdout.write(
  JSON.stringify({
    engine: run(db, data.queries.engine).rows[0].version,
    size: run(db, data.queries.size).rows[0],
    load_ms: loadMs,
    derive_ms: deriveMs,
    rule_ms: Object.fromEntries(derived.steps.map((step) => [step.key, step.ms])),
    rules,
    stored,
    verdicts,
    cases,
    lists,
    retraction,
  }),
);
