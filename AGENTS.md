# Runway Ledger: notes for an agent

You have this repository and nothing else. This file is enough to answer from the graph.

## What the graph is

`runway-ledger.rl` is one Relate graph file. It is already built. Open it read-only.

It holds three public US sources, joined:

- The FAA airport and runway register, four 28-day cycles from 2024-10-31 to 2026-11-26.
  Each runway has one condition grade per cycle: EXCELLENT, GOOD, FAIR, POOR or FAILED.
- The FAA airport grants of fiscal years 2024 to 2026. A grant names an airport and a list
  of work, for example "Rehabilitate Runway". It never names the runway.
- The award record of the same grants on USAspending.gov, whose text the FAA files. It often
  has a sentence such as "THIS PROJECT REHABILITATES 6,500 FEET OF EXISTING PAVED RUNWAY 18/36".

The load reads and looks up. Each sentence that names a runway is a `Mention` node, quoted as
written, with the words read out of it. Then rules stored in the graph itself (`Rule` nodes,
written in `ontology/rules.yaml`) decide:

- Verdicts: `EVIDENCED_BY` (which sentence belongs to which work item), and the links
  `FUNDS` and `RULED_OUT` from a work item to a runway.
- Findings: one `Finding` node per runway, airport or owner that a rule flags.

Three things to hold on to:

- A grade is the last reported value. It is not a checked truth. POOR does not mean closed.
- A finding is a reason to look. It is not a verdict on anyone.
- A dollar amount belongs to the whole grant, not to one work item or one runway.

The data is United States only. Grants before fiscal year 2024 are not loaded.

## The three links from money to a runway

Every one starts at a `WorkItem` and ends at a `Runway`. They are never mixed.

| Link | What it is | What you may claim from it |
|---|---|---|
| `FUNDS` | Certain. It carries `basis`: `item sentence` (the record has a sentence for this work and it names this runway), `grant text` (another sentence of the record names it), or `only runway` (the airport has one runway). | "This work item pays for this runway." Say the basis. For `item sentence` and `grant text`, quote the sentence. `only runway` is an inference from the register: say so. Say what the record says the grant pays for: design, an environmental study and land acquisition are not work on the pavement. A grant is not a finished repair. |
| `MAY_FUND` | A candidate. The grant names the airport, and the work item points at every runway the airport has today. | Nothing about this runway. Never count it as money spent on the runway. |
| `RULED_OUT` | The work item's own sentence names another runway of the airport, not this one. | "This work item did not pay for this runway." Quote the sentence and name the runway it does name. |

A runway is still open for a work item when it has `MAY_FUND` and neither `FUNDS` nor `RULED_OUT`.

## When the record does not name a runway

Say this, in these words: **"The record does not say which runway."** Then give the reason
and the candidates. Do not pick the most likely runway. Do not say the runway was funded.
Do not say it was not funded.

The reasons you will meet:

- No award record was found for the grant.
- The record has no sentence that names a runway for this work.
- The sentence names a designator the register does not list for the airport today
  (for example 16/34 at Redding, where the register lists 13/31 and 17/35).
- The airport is in a state block grant state. The money is paid to the state, and most
  of those grants name no airport. "No grant for this airport" is then not "no money".

## Five commands

Run them in the repository folder, with its virtual environment active. All are read-only.

```bash
ledger why APV 08/26                # the verdict first, then the evidence, in plain lines
ledger evidence APV 08/26 --json    # the same for a program: three link states, sentences, readings, findings
ledger flagged R1                   # what one rule flags; pick a runway from it
ledger check                        # run every rule again and compare with the store
ledger mcp                          # serve the three tools below over MCP on stdin and stdout
```

`ledger build` is the only command that writes the store. Do not run it to answer a question.

## Three tools for an agent

`ledger mcp` is a small read-only MCP server. It has three tools and takes no Cypher.

| Tool | Arguments | Answers |
|---|---|---|
| `which_runway` | `grant` | Which runway did this grant pay for? Per work item: `funds`, `may_fund`, `ruled_out`, and each sentence. |
| `why_flagged` | `airport`, `runway` | Why is this runway flagged, and did money reach it? The output of `ledger evidence`. |
| `ruled_out` | `airport` | Which runways did the money not go to, by the record's own words? |

Each answer starts with a field `answer`, one or two plain sentences. Each sentence carries
its address: `mention` (the node), `record` and `record_url` (the award record on USAspending.gov).
The shapes are in `docs/agent/evidence-json.md`. How to connect is in `docs/agent/README.md`.

For free questions in Cypher, use the stock server of the Relate tool instead:

```bash
relate serve --mcp stdio --database ./runway-ledger.rl --read-only --safe
```

## The schema in brief

Every node has a unique `key` and a readable `name`. A runway's `name` is like `APV 08/26`.

```
(Sponsor)-[:OWNS]->(Airport)-[:HAS_RUNWAY]->(Runway)-[:HAS_READING]->(ConditionReading)-[:IN_CYCLE]->(DataCycle)
(Airport)-[:IN_STATE]->(State)            (ConditionReading)-[:NEXT]->(ConditionReading)
(Sponsor)-[:RECEIVED]->(Grant)-[:FOR_AIRPORT]->(Airport)      a state block grant has (Grant)-[:FOR_STATE]->(State) instead
(Grant)-[:IN_YEAR]->(FiscalYear)          (Grant)-[:HAS_ITEM]->(WorkItem)-[:ON_ASSET]->(AssetType)
(Grant)-[:DESCRIBED_BY]->(AwardRecord)-[:HAS_MENTION]->(Mention)-[:NAMES]->(Runway)
(WorkItem)-[:EVIDENCED_BY {basis, rule}]->(Mention)           derived by rule V1; basis: 'item sentence' or 'grant text'
(WorkItem)-[:MAY_FUND {candidates}]->(Runway)
(WorkItem)-[:FUNDS {basis, rule}]->(Runway)                   (WorkItem)-[:RULED_OUT {basis, rule}]->(Runway)
(Finding)-[:FROM_RULE]->(Rule)   (Finding)-[:ABOUT]->(Runway | Airport | Sponsor)   (Finding)-[:BECAUSE_OF]->(evidence)
(Sponsor)-[:SAME_AS | MAY_BE_SAME]->(Owner)                   two spellings of one owner
```

Useful properties:

- `Airport`: `arpt_id` (APV), `icao_id` (KAPV), `facility_name`, `public_use`, `npias` (in the national plan), `current`.
- `Runway`: `rwy_id` (08/26), `length_ft`, `paved`, `kind` ('runway'), `current`, `closed`, `role`.
- `ConditionReading`: `grade`, `remark`, `inspected`. `DataCycle`: `key` (the date), `latest`.
- `Grant`: `key` (the grant number), `total_usd`, `award_date`, `summary`, `block_grant`.
- `Mention`: `quote`, `designators` (as written), `unmatched` (designators not on the register), `verbs`, `kinds`, `feet`.
- `AwardRecord`: `url`, `description`, `phases`, `pays_for` (design, environmental study, construction, land acquisition, other).
- `Finding`: `detail`, `at`. `Rule`: `key`, `slug`, `says`, `cypher`.

The full list of classes and allowed links is `ontology/classes.yaml`. The engine refuses a
link between the wrong kinds of node.

## Three worked questions

Each query below was run on the store in this repository. A test runs them again.

**1. Which runway did grant 3-48-0191-050-2025 pay for?** Follow `FUNDS`, and fetch the sentence.

```cypher
MATCH (g:Grant {key: '3-48-0191-050-2025'})-[:HAS_ITEM]->(i:WorkItem)-[f:FUNDS]->(w:Runway)
OPTIONAL MATCH (i)-[:EVIDENCED_BY]->(m:Mention)-[:NAMES]->(w)
RETURN i.key AS work_item, i.name AS work, w.name AS runway, f.basis AS basis, m.quote AS sentence
ORDER BY work_item, runway
```

Answer: SJT 03/21 and SJT 18/36, both on the basis `item sentence`. The sentences are
"THIS PROJECT RESEALS 5,940 FEET OF EXISTING RUNWAY 3/21 PAVEMENT ..." and
"THIS PROJECT RESEALS 8,054 FEET OF EXISTING RUNWAY 18/36 PAVEMENT ...". Not 09/27, the runway last reported POOR.

**2. Runway 08/26 at Apple Valley (APV) is last reported POOR. Did the airport's runway money pay for it?** Follow `RULED_OUT`, then the sentence to the runway it names.

```cypher
MATCH (:Airport {arpt_id: 'APV'})-[:HAS_RUNWAY]->(w:Runway)<-[:RULED_OUT]-(i:WorkItem)
MATCH (i)-[:EVIDENCED_BY {basis: 'item sentence'}]->(m:Mention)-[:NAMES]->(named:Runway)
MATCH (g:Grant)-[:HAS_ITEM]->(i)
RETURN w.name AS ruled_out, named.name AS record_names, g.key AS grant, m.quote AS sentence
```

Answer: No. Grant 3-06-0009-014-2026 is ruled out for 08/26. Its sentence names 18/36:
"THIS PROJECT REHABILITATES 6,500 FEET OF EXISTING PAVED RUNWAY 18/36 ...".

**3. Which runway did grant 3-31-0050-069-2025 at Lincoln (LNK) pay for?** Look for candidates that no verdict has touched.

```cypher
MATCH (g:Grant {key: '3-31-0050-069-2025'})-[:HAS_ITEM]->(i:WorkItem)-[:MAY_FUND]->(w:Runway)
WHERE NOT EXISTS { (i)-[:FUNDS]->(w) } AND NOT EXISTS { (i)-[:RULED_OUT]->(w) }
RETURN i.name AS work, collect(w.name) AS candidates_only,
       COUNT { (i)-[:EVIDENCED_BY]->(:Mention) } AS sentences_that_name_a_runway
```

Answer: The record does not say which runway. The work item "Reconstruct Runway" has three
candidates (LNK 14/32, 17/35, 18/36) and no sentence that names a runway. Stop there.

## Do not

- Do not write to the store. It is served read-only, and a write is refused.
- Do not report a `MAY_FUND` link as money for a runway.
- Do not turn "no grant found" into "no money" for an airport in a state block grant state.
- Do not say a runway is closed, or cannot be used, because its grade is POOR.
