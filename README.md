# Runway Ledger

The US government rates every runway and publishes every airport grant, but the grant file never names the runway. Runway Ledger joins them in one Relate graph, keeps "certain", "candidate" and "ruled out" apart, and shows the sentence that proves each link.

- **3,074** federal grant lines pay for runway work (fiscal years 2024 to 2026).
- Named by the FAA grant file: **0**. Named by the US Treasury's record of the same grant: **2,721 (88.5%)**.
- **7** runways last reported POOR where that record shows the airport's runway money went to another runway.

![The live page, on Florence runway 01/19](docs/pictures/live-page-1-first-screen.png)

- Live page, with Relate running in your browser: **added when published**
- Video, under two minutes: **added when published**

An entry for the Relate by Neo4j Hackathon. Author: Sangnan Wu.

## For judges

| Criterion | Where to look |
|---|---|
| Relate and connected context (30) | [How it uses Relate](#how-it-uses-relate); each capability with its file and line in [docs/relate.md](docs/relate.md); `ledger check` |
| Functionality and completeness (25) | `ledger why FLO 01/19`; `python -m pytest` (337 pass); [docs/STATUS.md](docs/STATUS.md) |
| Usefulness (20) | [Who it is for](#who-it-is-for), with one case |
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

The first line is the verdict:

```
FLO 01/19: POOR on 2026-11-26. FLO got runway surface money: 3 work item(s) in 3 grant(s). The Treasury record names runway 09/27, not 01/19. This runway is not the main runway.
```

Then each grant with its link, its quoted sentence and the record's address: [the whole output](docs/samples/why-FLO-01-19.txt).

With the Relate tool, read-only, no Python:

```bash
git clone https://github.com/wsnikki/runway-ledger.git
cd runway-ledger
relate --read-only --database runway-ledger.rl -c "MATCH (w:Runway {name: 'FLO 01/19'})<-[:RULED_OUT]-(i:WorkItem)-[:EVIDENCED_BY]->(m:Mention) RETURN i.key AS work_item, m.quote AS sentence"
```

It returns three work items, each with the sentence that names runway 09/27.

## Use case

The FAA publishes a register of every runway with a condition grade, and a list of airport grants with one line on the work: "Rehabilitate Runway". The grant names the airport, never the runway. The Treasury's record of the same grant is written in sentences: "THIS PROJECT REHABILITATES 6,502 FEET OF EXISTING PAVED RUNWAY 09/27". Each such sentence becomes a node. Rules inside the graph decide what it proves.

### The three states of a link

| Work item to runway | Written by | Meaning | Links |
|---|---|---|---|
| `MAY_FUND` | the load | A candidate: one per runway the airport has. Never edited. | 4,597 |
| `FUNDS` | a rule | Certain, by `item sentence` (2,787), `grant text` (70) or `only runway` (49, an inference) | 2,906 |
| `RULED_OUT` | a rule | The item's own sentence names another runway | 1,546 |

### Why a graph and not a table

Most of this is table work: the counts, the search and rules R1 to R6 are joins. The graph earns its place in four things.

- A verdict is a link derived from evidence nodes. It goes when the evidence goes.
- A finding points at its proof by `BECAUSE_OF`, down to the record and its source file.
- Rules read what other rules derived. R12 walks from an R4 finding to its owner, across `SAME_AS`, to a `FUNDS` link at another airport.
- `SHORTEST 2 GROUPS` gives the ownership path and the money path in one statement. A candidate is never walked as money.

### Remove the sentence, the verdict changes

The load writes only what the sources say. `FUNDS`, `RULED_OUT` and every finding are derived afterwards, by 17 rules whose Cypher sits on `Rule` nodes ([ontology/rules.yaml](ontology/rules.yaml)). Delete one `Mention` node, derive again, and the runway it ruled out is a candidate again. On the live page that is a button. Here it is a test, [tests/test_rules.py:87](tests/test_rules.py): `python -m pytest tests/test_rules.py -k retracting`.

### Who it is for

An oversight analyst: a state auditor, a federal audit office, a state transport budget office. Which runways last reported poor could get federal money, which got it, and what is the evidence? Federal auditors asked in [1982](https://www.gao.gov/products/ced-82-104), and again:

- July 1998, US General Accounting Office: "FAA does not have an accurate, consistent source of information about detailed runway conditions at all airports in the national system to consider during this process."
- 10 February 2021, Transportation Inspector General, on state block grants: "Thus, FAA may be funding airport projects that do not meet national priorities."

One case. Florence, South Carolina: runway 01/19 fell from FAIR to POOR in 2026. Three grants say "Rehabilitate Runway". Each record names 09/27, the main runway, last reported GOOD. The analyst now has one precise question for the owner and three records to cite. The choice of runway may be right: a finding is a reason to look, never a verdict.

## How it uses Relate

- **Mode: single file.** The whole graph is [`runway-ledger.rl`](runway-ledger.rl), 15.2 MB.
- **Why this mode:** The register is reissued every 28 days, so the graph is a dated snapshot, not a stream. One build writes the file; every other command opens it read-only. A judge, an analyst and an agent open the same evidence with one line, no server and no key. The live page adds memory mode, as a what-if engine.
- **What the graph models:** 178,180 nodes and 417,325 links from three public sources.

```
(Sponsor)-[:OWNS]->(Airport)-[:HAS_RUNWAY]->(Runway)-[:HAS_READING]->(ConditionReading)-[:NEXT]->(ConditionReading)
(Sponsor)-[:RECEIVED]->(Grant)-[:HAS_ITEM]->(WorkItem)-[:MAY_FUND | FUNDS | RULED_OUT]->(Runway)
(Grant)-[:DESCRIBED_BY]->(AwardRecord)-[:HAS_MENTION]->(Mention)-[:NAMES]->(Runway)
(WorkItem)-[:EVIDENCED_BY]->(Mention)        (Sponsor)-[:SAME_AS | MAY_BE_SAME]->(Owner)
(Finding)-[:FROM_RULE]->(Rule)   (Finding)-[:ABOUT]->(Runway)   (Finding)-[:BECAUSE_OF]->(evidence)
```

Used: the embedded engine (`relate-db` 1.3.0), a read-only single-file store, a graph type the engine enforces, uniqueness constraints, full-text `SEARCH`, quantified paths, `SHORTEST 2 GROUPS`, Cypher stored in the graph and run from it, the browser build, the Relate tool's MCP server. [docs/relate.md](docs/relate.md) gives the file and line of each. Not used, on purpose: a vector index, a point index, the preview `db.ontology` procedures.

### The rules

Five verdict rules derive the links above and the owner matches. Twelve finding rules flag things. "Poor" is a paved public-use runway last reported POOR or FAILED; there are 232.

| Rule | What it finds | Count |
|---|---|---|
| R1 | Poor; the record shows the money went to another runway | 7 |
| R2 | Poor; the record names this runway | 17 |
| R3 | Poor; runway money at the airport, still unknown which runway | 6 |
| R4 | Poor; eligible, and no runway work funded | 45 |
| R5 | Poor; outside the national plan, so no federal grant is possible | 102 |
| R6 | Poor; any money is hidden inside a state block grant | 33 |
| R7 to R12 | Funded and improved, grade fell, register changed, and three more | 472 |

R1 to R6 share no runway; 22 of the 232 are left out, closed or military. 682 findings in all. Every rule with its count: [docs/rules.md](docs/rules.md).

## Setup and run

Python 3.9 or newer, on macOS, Linux or Windows (x64): the platforms `relate-db` ships for. Tested on macOS 26.5 on Apple silicon, with Python 3.9.6 and 3.12.13; Linux and Windows are not yet tested. No key is needed; [.env.example](.env.example) says so. After the install above:

```bash
ledger why FLO 01/19               # add --full, or --format json
ledger flagged R1
ledger evidence FLO 01/19 --json   # the three link states, for a program
ledger check                       # read-only; ends "Check passed."
ledger stats                       # the numbers of the store
ledger picture FLO 01/19
python -m pytest                   # 337 pass, about 40 seconds
```

### The live page

[docs/demo/](docs/demo/) is a static page. It starts Relate 1.3.0 in your browser, in memory, loads a slice of the graph, and runs the Cypher of the 17 `Rule` nodes there. It opens on Florence 01/19. Press "Remove this sentence": one `Mention` node is deleted, the rules run again, the link goes from ruled out to candidate, and finding R1 becomes R3.

```bash
python -m http.server -d docs/demo 8000      # then open http://localhost:8000
```

The page holds a slice; the file holds the graph. Relate's browser build cannot open a `.rl` file, so the page loads rows exported from it: the 560 airports a finding touches, 10,657 nodes after deriving. Its headline numbers were counted on the file. A test runs the 17 rules and 57 page queries on both engines: "76 comparisons, 0 different."

### Agents

[AGENTS.md](AGENTS.md) is for an agent that has only this repository. `ledger mcp` serves three read-only tools named after the task: `which_runway`, `why_flagged`, `ruled_out`.

```json
{ "mcpServers": { "runway-ledger": { "command": ".venv/bin/ledger", "args": ["mcp"] } } }
```

What the graph adds for an agent: the three link states, each with its quoted sentence, in one read-only call. No more is claimed. In a pilot, a strong coding agent answered such questions correctly from the raw files, so no comparison with and without the graph is published. One real session is in [docs/agent/session/](docs/agent/session/): Claude Code with `claude-haiku-5-5`, one run, five questions, five right, one loose phrase noted. The key was committed first.

### Rebuild from the sources

```bash
ledger build        # the only command that writes: about 35 MB from faa.gov, about one minute
ledger check
ledger export-web   # the data files of the live page
```

## Where the data lives

- **The store:** [`runway-ledger.rl`](runway-ledger.rl), at the top of this repository. In Python: `relate.connect("runway-ledger.rl", read_only=True)`.
- **The Treasury records:** [`data/usaspending-awards.jsonl`](data/usaspending-awards.jsonl), committed.
- **The raw FAA files:** `data/raw/`, made by `ledger build`, not committed.

**Sources and data terms.** Three publications of the US federal government, United States only: the FAA's 28-day airport data (four cycles, October 2024 to November 2026), the FAA's airport grant histories (fiscal years 2024 to 2026), and 2,758 Treasury award records from USAspending.gov. Every address is in [docs/sources.md](docs/sources.md). The pages state no licence for the data, and this project claims none beyond federal publication.

## Limits

- **Condition is "last reported".** The rating on the FAA airport record (form 5010) is one of five words chosen by an inspector. It is not a measured pavement index, and it can be old.
- **POOR is a grade.** The FAA: "even a runway in 'poor' condition is still safe for flight operations. It simply requires more frequent inspections and often more intensive pavement maintenance" ([NPIAS 2025-2029](https://www.faa.gov/sites/faa.gov/files/airports/planning_capacity/npias/current/ARP-NPIAS-2025-2029-Narrative.pdf)).
- **Three fiscal years.** A runway repaired with a 2023 grant, or with state or local money, shows as "no runway work funded".
- **State block grants.** 825 grants name a state and no airport. For most, the files cannot say where the money went.
- **A `FUNDS` link is not a finished repair.** A grant can pay for design only.

The long list: [docs/limits.md](docs/limits.md).

## The pattern beyond airports

Asset, condition reading over time, owner, money, rule, evidence. Bridges (the National Bridge Inventory) and dams (the National Inventory of Dams) have the same shape. Neither is built here.

## Tools and AI use

- **Relate** by Neo4j: `relate-db` 1.3.0; its browser build `@relate/relate-wasm` 1.3.0, unchanged, in `docs/demo/vendor`; optionally the Relate command-line tool.
- **Third-party tools:** Python 3, `openpyxl`, `PyYAML`, `pytest`, pinned in [requirements.lock](requirements.lock). Node and Playwright for two optional tests.
- **AI tools:** An AI coding assistant (Claude, by Anthropic, in Claude Code) wrote the code, the tests and the first drafts of the documents, under the author's direction. The agent session used `claude-haiku-5-5`.
- **The author's own part:** twelve competency questions and a one-line definition of each class, to be written by her, by hand. As of 27 November 2026 none is written: [questions/questions.yaml](questions/questions.yaml) holds 0 questions and [ontology/classes.yaml](ontology/classes.yaml) 0 of 17 definitions. No one else wrote them. `ledger ask` and `ledger check` report this state.
- **Earlier code:** none. Every file was started on or after 27 November 2026.

## Licence

[MIT](LICENSE) for the code. Relate's browser build keeps its Apache-2.0 licence.
