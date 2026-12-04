# Runway Ledger

The US government rates every runway and publishes every airport grant, but the grant file never names the runway. Runway Ledger joins them in one Relate graph, keeps "certain", "candidate" and "ruled out" apart, and shows the sentence that proves each link.

- **3,074** federal grant lines pay for runway work (fiscal years 2024 to 2026).
- Named by the FAA grant file: **0**. Named by the award record of the same grant on USAspending.gov: **2,721 (88.5%)**.
- **6** runways last reported POOR where that record shows the airport's runway money went to another runway.

![The live page, on Florence runway 01/19](docs/pictures/live-page-1-first-screen.png)

- Live page, with Relate running in your browser: https://wsnikki.github.io/runway-ledger/demo/
- Video, under two minutes: https://youtu.be/O0HaiIEuhhc

An entry for the Relate by Neo4j Hackathon. Author: Sangnan Wu.

## For judges

| Criterion | Where to look |
|---|---|
| Relate and connected context (30) | [What is decided where](#what-is-decided-where), with the Cypher of the rule; [docs/relate.md](docs/relate.md) gives the file and line of each capability; `ledger check` |
| Functionality and completeness (25) | `ledger why FLO 01/19`; `python -m pytest` (395 pass); [docs/STATUS.md](docs/STATUS.md) |
| Usefulness (20) | [Who it is for](#who-it-is-for); `ledger brief MT`, [one state on one page](docs/samples/brief-MT.md) |
| Documentation and reproducibility (15) | [Try it in 60 seconds](#try-it-in-60-seconds); [Rebuild from the sources](#rebuild-from-the-sources); [sample outputs](docs/samples/) |
| Creativity (10) | [Remove the sentence, the verdict changes](#remove-the-sentence-the-verdict-changes) |

## Try it in 60 seconds

Python 3.9 or newer. No key, no account, no Docker. The graph is in the repository.

```bash
git clone https://github.com/wsnikki/runway-ledger.git
cd runway-ledger
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.lock -e .
ledger why FLO 01/19
```

The first line is the verdict ([the whole output](docs/samples/why-FLO-01-19.txt)):

```
FLO 01/19: POOR on 2026-11-26. FLO got runway surface money: 3 work item(s) in 3 grant(s). The award record names runway 09/27, not 01/19. This runway is not the main runway.
```

With the [Relate tool](https://relatedb.ai/docs/get-started/install/), installed apart:

```bash
relate --read-only --database runway-ledger.rl -c "MATCH (w:Runway {name: 'FLO 01/19'})<-[:RULED_OUT]-(i:WorkItem)-[:EVIDENCED_BY]->(m:Mention) RETURN i.key AS work_item, m.quote AS sentence"
```

## Use case

The FAA grant list says "Rehabilitate Runway" and names the airport, never the runway. The award record of the same grant on USAspending.gov, whose text the FAA files, says: "THIS PROJECT REHABILITATES 6,502 FEET OF EXISTING PAVED RUNWAY 09/27". Each such sentence becomes a node. Rules inside the graph decide what it proves.

### The three states of a link

| Work item to runway | Written by | Meaning | Links |
|---|---|---|---|
| `MAY_FUND` | the load | A candidate: one per runway the airport has. Never edited. | 4,597 |
| `FUNDS` | a rule | Certain, by `item sentence` (2,787), `grant text` (70) or `only runway` (49, an inference) | 2,906 |
| `RULED_OUT` | a rule | The item's own sentence names another runway | 1,542 |

What the grant pays for there (design, environmental study, construction, land acquisition) is read from the record's phase sentences. Land is not pavement, and the findings say so.

### What is decided where

| Step | Done by | Result in the graph |
|---|---|---|
| Read each sentence into words: runway numbers as written, verb words, kind of runway asset, feet, phase | Python, [ledger/mentions.py](ledger/mentions.py) | a `Mention` node per sentence |
| Look a number up at the grant's airport: "8/26" is runway 08/26 | Python, the load | `NAMES`, and `MAY_FUND` to every runway of the airport |
| Decide which sentence belongs to which work item | rule V1, Cypher on a `Rule` node | `EVIDENCED_BY` with its basis: 3,245 links |
| Decide which runway a work item pays for | rules V2, V3, V4 | `FUNDS` |
| Decide what a sentence rules out | rule V5 | `RULED_OUT` |
| Decide which owner spellings are one owner | rule V6 | `SAME_AS`, `MAY_BE_SAME` |
| Flag | rules R1 to R12 | 679 `Finding` nodes, each linked to its evidence |

Rule V1 as the graph holds it ([ontology/rules.yaml](ontology/rules.yaml)). The verb stems and asset kinds it compares are data too, on `WorkType` and `AssetType` nodes:

```cypher
MATCH (g:Grant)-[:HAS_ITEM]->(i:WorkItem)-[:ON_ASSET]->(t:AssetType {on_runway: true})
MATCH (g)-[:DESCRIBED_BY]->(:AwardRecord)-[:HAS_MENTION]->(m:Mention)
WHERE size(m.kinds) > 0
WITH g, i, m,
     any(kind IN m.kinds WHERE kind IN t.kinds) AS same_asset,
     any(word IN m.verbs WHERE EXISTS {
       MATCH (i)-[:OF_TYPE]->(v:WorkType) WHERE any(stem IN v.stems WHERE word STARTS WITH stem) }) AS same_verb
WITH g, i, m, CASE WHEN same_asset AND same_verb THEN 1 WHEN same_asset THEN 2 ELSE 3 END AS rank
WITH g, i, min(rank) AS best, collect({mention: m, rank: rank}) AS found
UNWIND [f IN found WHERE f.rank = best] AS f
WITH g, i, best, f.mention AS m
CREATE (i)-[:EVIDENCED_BY {basis: CASE WHEN best = 1 AND NOT g.block_grant THEN 'item sentence' ELSE 'grant text' END,
                           rule: $rule}]->(m)
```

### Remove the sentence, the verdict changes

Delete one `Mention` node and derive again: V1 no longer ties that sentence to its work item, V2 makes no `FUNDS` link, V5 rules nothing out, and finding R1 becomes R3. On the live page that is a button. Here it is a test, [tests/test_rules.py:91](tests/test_rules.py).

### A case that needs a path: one owner, two airports

![The path of one owner: a runway with nothing funded, and runway money at four other airports](docs/pictures/live-page-4-one-owner-two-airports.png)

The State of Vermont owns Caledonia County airport (CDA). Its only runway is last reported POOR in all four cycles, and no grant for CDA is in the three fiscal years. The same owner received runway money at four other airports. Rule R12 reads what rule R4 derived and walks on:

```cypher
MATCH (w1:Runway {name: 'CDA 02/20'})<-[:ABOUT]-(:Finding)-[:FROM_RULE]->(:Rule {slug: 'eligible-nothing-funded'})
MATCH p = (w1)<-[:HAS_RUNWAY]-(a1:Airport)<-[:OWNS]-(o:Sponsor)-[:OWNS]->(a2:Airport)-[:HAS_RUNWAY]->(w2:Runway)
          <-[:FUNDS]-(i:WorkItem)<-[:HAS_ITEM]-(g:Grant)<-[:RECEIVED]-(r:Sponsor)
WHERE a2 <> a1 AND EXISTS { (i)-[:ON_ASSET]->(:AssetType {runway_surface: true}) }
  AND (r = o OR EXISTS { (o)-[:SAME_AS]->(:Owner)<-[:SAME_AS|MAY_BE_SAME]-(r) })
RETURN w2.name AS runway_money_there, g.key AS grant, i.name AS work, length(p) AS links_walked
```

It returns 12 walks of 7 links, to FSO 18/36, MVL 01/19, RUT 01/19, RUT 13/31 and VSF 05/23. `ledger why CDA 02/20 --full` prints each walk with its Cypher ([the output](docs/samples/why-CDA-02-20-full.txt)). The rule flags 5 owners. The owner's choice may be right: a finding is a reason to look.

### Who it is for

An oversight analyst: a state auditor, a federal audit office. Federal auditors asked which runways get the money in [1982](https://www.gao.gov/products/ced-82-104), and again:

- July 1998, US General Accounting Office: "FAA does not have an accurate, consistent source of information about detailed runway conditions at all airports in the national system to consider during this process."
- 10 February 2021, Transportation Inspector General, on state block grants: "Thus, FAA may be funding airport projects that do not meet national priorities."

The analyst takes away one page for one state: `ledger brief MT` lists Montana's 8 such runways in six groups, each with the inspector's remark and the quoted sentence or the reason ([the brief](docs/samples/brief-MT.md)).

## How it uses Relate

- **Mode: single file.** The whole graph is [`runway-ledger.rl`](runway-ledger.rl), 16.7 MB.
- **Why this mode:** The register is reissued every 28 days, so the graph is a dated snapshot. One build writes the file; every other command opens it read-only, with no server and no key. The live page adds memory mode, as a what-if engine.
- **What the graph models:** 178,178 nodes and 417,294 links from three public sources. The whole FAA register is loaded, so most of it is private-use airfields: 97,016 nodes are 15,656 private-use airfields with their runways and readings, kept so the register is whole. No rule reads them. The working set is the public-use part, 81,162 nodes.

```
(Sponsor)-[:OWNS]->(Airport)-[:HAS_RUNWAY]->(Runway)-[:HAS_READING]->(ConditionReading)-[:NEXT]->(ConditionReading)
(Sponsor)-[:RECEIVED]->(Grant)-[:HAS_ITEM]->(WorkItem)-[:MAY_FUND | FUNDS | RULED_OUT]->(Runway)
(Grant)-[:DESCRIBED_BY]->(AwardRecord)-[:HAS_MENTION]->(Mention)-[:NAMES]->(Runway)
(WorkItem)-[:EVIDENCED_BY]->(Mention)        (Sponsor)-[:SAME_AS | MAY_BE_SAME]->(Owner)
(Finding)-[:FROM_RULE]->(Rule)   (Finding)-[:ABOUT]->(Runway)   (Finding)-[:BECAUSE_OF]->(evidence)
```

| Relate capability | Where it does work here |
|---|---|
| Embedded engine, `relate-db` 1.3.0; a single-file store opened read-only | every command but `ledger build` |
| A graph type the engine enforces, and uniqueness constraints | a money link that does not start at a work item is refused |
| Cypher stored in the graph and run from it | the 18 rules, on `Rule` nodes |
| Quantified paths, `SHORTEST 2 GROUPS`, `ALL SHORTEST` | the reading history; the ownership path against the money path |
| Full-text `SEARCH` in one statement with a graph walk | a mistyped airport code |
| The browser build, in memory | the live page runs the same 18 rules |
| The Relate tool's MCP server | free Cypher for an agent, read-only |

[docs/relate.md](docs/relate.md) gives the file and line of each. Not used, on purpose: a vector index, a point index, the preview `db.ontology` procedures. Rules R1 to R6 alone are joins; the graph earns its place where a verdict is taken back when its evidence goes, and where one rule reads what another derived.

### The rules

"Poor" is a paved public-use runway last reported POOR or FAILED; there are 232.

| Rule | What it finds | Count |
|---|---|---|
| R1 | Poor; the award record shows the money went to another runway | 6 |
| R2 | Poor; the award record names this runway (5 of them design only, 1 land only) | 17 |
| R3 | Poor; runway money at the airport, still unknown which runway | 7 |
| R4 | Poor; eligible, and no runway work funded | 45 |
| R5 | Poor; outside the national plan, so no federal grant is possible | 102 |
| R6 | Poor; any money is hidden inside a state block grant | 33 |
| R7 to R12 | Funded and improved, grade fell, register changed, one owner two airports, and two more | 469 |

R1 to R6 share no runway; 22 of the 232 are left out, closed or military. 679 findings in all. Every rule: [docs/rules.md](docs/rules.md).

## Setup and run

Tested on macOS with Python 3.9.6; the [workflow](.github/workflows/tests.yml) passes on Ubuntu and macOS. Windows is not tested. After the install above:

```bash
ledger why FLO 01/19               # add --full for every walk with its Cypher, or --format json
ledger flagged R1                  # what a rule flags; R12 lists owners
ledger brief MT                    # one state on one page
ledger evidence FLO 01/19 --json   # the three link states, for a program
ledger check                       # read-only; ends "Check passed."
ledger stats                       # the numbers on one screen; --full for all of them
ledger ask                         # runs the twelve competency questions
python -m pytest                   # 395 pass, under a minute
```

### The live page

[docs/demo/](docs/demo/) is a static page. It starts Relate 1.3.0 in your browser and runs the Cypher of the 18 `Rule` nodes there. It opens on Florence 01/19, with the quoted sentence and the button "Remove this sentence" on the first screen of a laptop or a phone.

```bash
python -m http.server -d docs/demo 8000      # then open http://localhost:8000
```

Relate's browser build cannot open a `.rl` file, so the page loads rows exported from it: the 558 airports a finding touches, 10,619 nodes after deriving, which give all 679 findings. A test runs the 18 rules and 85 page queries on both engines: "105 comparisons, 0 different."

### Agents

[AGENTS.md](AGENTS.md) is for an agent that has only this repository. `ledger mcp` serves three read-only tools: `which_runway`, `why_flagged`, `ruled_out`.

```json
{ "mcpServers": { "runway-ledger": { "command": ".venv/bin/ledger", "args": ["mcp"] } } }
```

Agent runs: [docs/agent/session/](docs/agent/session/); raw files against these tools: [measure/](docs/agent/measure/) 20/21 against 21/21, [measure-2/](docs/agent/measure-2/) 23/30 against 30/30. No clear accuracy gap.

### Rebuild from the sources

```bash
ledger build        # the only command that writes: about 35 MB from faa.gov, about one minute
ledger check
ledger export-web   # the data files of the live page
```

## Where the data lives

- **The store:** [`runway-ledger.rl`](runway-ledger.rl), at the top of this repository.
- **The award records:** [`data/usaspending-awards.jsonl`](data/usaspending-awards.jsonl), committed.
- **The raw FAA files:** `data/raw/`, made by `ledger build`, not committed.

Three US federal publications, United States only: the FAA's 28-day airport data, the FAA's airport grant histories, and 2,758 award records from USAspending.gov, the Treasury's spending site, where the FAA files the text. Addresses: [docs/sources.md](docs/sources.md). The pages state no licence for the data, and this project claims none.

## Limits

- **Condition is "last reported".** One of five words chosen by an inspector. It can be old.
- **POOR is a grade.** The FAA: "even a runway in 'poor' condition is still safe for flight operations" ([NPIAS 2025-2029](https://www.faa.gov/sites/faa.gov/files/airports/planning_capacity/npias/current/ARP-NPIAS-2025-2029-Narrative.pdf)).
- **A `FUNDS` link is not a finished repair.** A grant can pay for design, for land or for one phase.
- **Reading a sentence is Python, deciding is Cypher.** Of 30 random resolutions read by hand, 28 rest on the work item's own sentence and name the right runway; 2 rest on the weaker `grant text`.

The long list: [docs/limits.md](docs/limits.md).

## Tools and AI use

- **Tools:** `relate-db` 1.3.0 and its browser build, unchanged, in `docs/demo/vendor`; Python 3, `openpyxl`, `PyYAML`, `pytest`, pinned in [requirements.lock](requirements.lock).
- **AI tools:** An AI coding assistant (Claude, by Anthropic, in Claude Code) wrote the code, the tests and the first drafts of the documents, under the author's direction. The agent session used `claude-haiku-5-5`.
- **Questions and definitions:** [questions/questions.yaml](questions/questions.yaml) holds 12 questions, each with a checked expected answer; [ontology/classes.yaml](ontology/classes.yaml) holds 17 of 17 definitions. Questions 1 and 2 were written by the author in her own words. Questions 3 to 12 and all 17 class definitions were drafted by an AI assistant in her voice, then reviewed and approved by the author.
- **Earlier code:** none. Every file was started on or after 27 November 2026.

## Licence

[MIT](LICENSE) for the code. Relate's browser build keeps its Apache-2.0 licence.
