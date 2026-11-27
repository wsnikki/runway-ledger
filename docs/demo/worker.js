// Runway Ledger: the Relate engine of the page. It runs in a worker, in memory.
//
// This file holds no Cypher. Every statement it runs comes from data.json, which
// `ledger export-web` writes from the store: the statements that load the rows, the statements
// that derive the verdicts and findings (read from the Rule nodes in the graph), and the
// queries that draw one runway.
//
// The functions are exported so that the parity test can run them under Node on the same
// data.json (tests/web_parity.mjs). In a browser the last lines start the worker.

import init, { RelateDb } from "./vendor/relate.js";

export { RelateDb };

// Run one statement. Returns the rows and the time the engine itself reports.
export function run(db, cypher, params) {
  const answer = JSON.parse(db.execute(cypher, params ? JSON.stringify(params) : null));
  if (answer.error) {
    throw new Error(answer.error.split("\n")[0]);
  }
  return { rows: answer.rows, ms: answer.elapsed_ms };
}

// Load the exported rows into an empty engine.
export function load(db, data) {
  for (const statement of data.schema) run(db, statement);
  for (const step of data.nodes) run(db, step.cypher, { rows: step.rows });
  for (const step of data.links) run(db, step.cypher, { rows: step.rows });
  for (const statement of data.after) run(db, statement);
}

// Delete every verdict and finding, then make them again from what is left, by running the
// Cypher that each Rule node holds, in its stored order. This is ledger/derive.py.
export function derive(db, data) {
  const steps = [];
  let total = 0;
  for (const statement of data.derive.clear) total += run(db, statement).ms;
  for (const rule of run(db, data.derive.rules).rows) {
    const done = run(db, rule.cypher, { rule: rule.key });
    total += done.ms;
    steps.push({ key: rule.key, slug: rule.slug, kind: rule.kind, title: rule.title, cypher: rule.cypher, ms: done.ms });
  }
  return { steps, ms: total };
}

// A finding rule as a plain query: what it would find, writing nothing. This is `ledger check`.
export function readRule(db, data, key) {
  const rule = run(db, data.queries.rules).rows.find((row) => row.key === key);
  if (!rule) throw new Error("no rule " + key);
  const cypher = rule.kind === "finding" ? rule.match + data.derive.read_tail : rule.match;
  if (rule.kind !== "finding") return { key, kind: rule.kind, cypher, rows: null, ms: null };
  const done = run(db, cypher, { rule: key });
  return { key, kind: rule.kind, cypher, rows: done.rows, ms: done.ms };
}

// Remove one quoted sentence (a Mention node) and derive again. Returns what is needed to
// put it back: its properties and the two links the load wrote, as rows for the load statements
// of data.json. Its link to a work item is not saved: rule V1 derives that link.
export function removeSentence(db, data, mention) {
  const saved = run(db, data.queries.sentence, { mention }).rows[0];
  if (!saved) throw new Error("no sentence " + mention);
  const removed = run(db, data.queries.remove_sentence, { mention });
  const derived = derive(db, data);
  return { saved, derived, cypher: data.queries.remove_sentence, ms: removed.ms };
}

// Put a removed sentence back with the same load statements that created it, and derive again.
// Nothing ties it to a work item here. Rule V1 does that when the rules run.
export function restoreSentence(db, data, saved) {
  const nodeStep = data.nodes.find((step) => step.label === "Mention");
  const linkStep = (type) => data.links.find((step) => step.type === type);
  let ms = run(db, nodeStep.cypher, { rows: [saved.props] }).ms;
  ms += run(db, linkStep("HAS_MENTION").cypher, { rows: [[saved.record, saved.props.key, {}]] }).ms;
  if (saved.names.length) ms += run(db, linkStep("NAMES").cypher, { rows: saved.names }).ms;
  const derived = derive(db, data);
  return { derived, cypher: nodeStep.cypher, ms };
}

// ---------------------------------------------------------------------------------------------
// The worker itself. One message in, one message out, matched by id.

function startWorker() {
  let db = null;
  let data = null;

  const handlers = {
    async start() {
      const t0 = performance.now();
      const [, response] = await Promise.all([init(), fetch("data.json")]);
      if (!response.ok) throw new Error("data.json: HTTP " + response.status);
      data = await response.json();
      const t1 = performance.now();
      db = new RelateDb();
      self.postMessage({ progress: "Loading " + data.meta.nodes + " nodes and " + data.meta.links + " links into the Relate engine in this page." });
      load(db, data);
      self.postMessage({ progress: "Loaded. Running the Cypher of the Rule nodes to derive the verdicts and findings." });
      const t2 = performance.now();
      const derived = derive(db, data);
      const t3 = performance.now();
      return {
        meta: data.meta,
        engine: run(db, data.queries.engine).rows[0].version,
        size: run(db, data.queries.size).rows[0],
        derived,
        fetch_ms: t1 - t0,
        load_ms: t2 - t1,
        derive_ms: t3 - t2,
      };
    },
    query({ name, params }) {
      const cypher = data.queries[name];
      if (!cypher) throw new Error("no query " + name);
      return Object.assign({ cypher }, run(db, cypher, params));
    },
    rule({ key }) {
      return readRule(db, data, key);
    },
    remove({ mention }) {
      const done = removeSentence(db, data, mention);
      done.size = run(db, data.queries.size).rows[0];
      return done;
    },
    restore({ saved }) {
      const done = restoreSentence(db, data, saved);
      done.size = run(db, data.queries.size).rows[0];
      return done;
    },
  };

  self.onmessage = async (event) => {
    const { id, op } = event.data;
    try {
      self.postMessage({ id, ok: true, result: await handlers[op](event.data) });
    } catch (error) {
      self.postMessage({ id, ok: false, error: String(error && error.message ? error.message : error) });
    }
  };
}

if (typeof WorkerGlobalScope !== "undefined" && self instanceof WorkerGlobalScope) {
  startWorker();
}
