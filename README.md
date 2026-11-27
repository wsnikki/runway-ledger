# Runway Ledger

Ask why a US runway is flagged, and get the path: its last reported condition over time, its owner, the federal grants, the work they paid for, and the rule that fired.

An entry for the Relate by Neo4j Hackathon. Author: Sangnan Wu.

![The evidence path of runway LRU 08/26](docs/pictures/LRU-08-26.svg)

## Use case

The US Federal Aviation Administration (FAA) publishes two separate things.

- A register of every airport and runway, with a condition grade for each runway. It comes out again every 28 days.
- A list of the federal grants paid to airports each year, with one line of text on the work.

A person who plans airport spending wants to join them. Which runways are in poor condition? Which got money? Which got nothing? That person can be a state aviation office, an airport owner, an auditor or a reporter.

The join is harder than it looks. **A grant never names the runway.** It names the airport and says "Rehabilitate Runway". In the three fiscal years loaded here, 3,074 work items name a runway asset, and none gives a runway number.

So the honest model has two kinds of link from money to a runway.

| Link | When | What it means |
|---|---|---|
| `FUNDS` | The airport has exactly one runway | Certain. The work can only be on that runway. |
| `MAY_FUND` | The airport has several runways | A candidate. One link to each runway. The grant does not say which. |

A table hides this difference. A graph keeps it, and a rule can walk it. That is the point of this project.

The relationships that matter:

- runway to its condition readings, one per data cycle, each linked to the next
- airport to its owner on the FAA record
- grant to its work items, and each runway work item to a runway by `FUNDS` or `MAY_FUND`
- finding to the rule it breaks, the runway it is about, and the readings and grants it rests on

The numbers, for the FAA data cycle of 26 November 2026 and the grants of fiscal years 2024 to 2026:

| Fact | Count |
|---|---|
| Runways listed (the FAA file also counts helipads and water lanes) | 23,215 |
| At public-use facilities | 7,480 |
| Of those, last reported POOR or FAILED | 375 |
| Of those, paved runways | 232 |
| Paved, poor or failed, and no runway surface work funded at the airport (rule R1) | 203 |
| Paved, poor or failed, and the money only may have reached it (rule R2) | 21 |
| Paved, poor or failed, and runway surface work funds it for certain | 8 |
| Runway work items with a certain link, `FUNDS` | 1,278 |
| Runway work items with a candidate link, `MAY_FUND` | 1,417 |
| Runway work items with no link, because the grant is not tied to one airport | 379 |

Every number comes from `ledger stats` and `ledger check`. You can run both.

## How it uses Relate

- **Mode: single file.** The whole graph is `runway-ledger.rl`, in this repository.
- **Why this mode:** The data is a register that changes every 28 days, not a stream. One build writes it, then every command only reads it. One file is easy to ship in a repository, easy for a judge to open, and easy to hand to an agent read-only. There is no server, no account and no key. The file is 27 MB.
- **What the graph models:** 171,579 nodes and 555,995 links.

| Node | What it is | Count |
|---|---|---|
| `Airport` | One landing facility. Key: `SITE_NO` plus `SITE_TYPE_CODE` | 20,841 |
| `Runway` | One runway, helipad or water lane of an airport | 24,923 |
| `ConditionReading` | The grade of one runway in one data cycle | 94,015 |
| `DataCycle` | One FAA 28-day cycle | 4 |
| `State` | One US state or territory | 59 |
| `Sponsor` | An owner on the FAA record, or a body that received a grant | 5,298 |
| `Grant` | One federal grant | 10,160 |
| `WorkItem` | One piece of work named in a grant | 15,401 |
| `WorkType` | The verb: Rehabilitate, Reconstruct, Reseal | 26 |
| `AssetType` | The asset: Runway, Runway Lighting, Taxiway | 179 |
| `Class` | One class of the small ontology | 12 |
| `Rule` | One rule, with its own Cypher text | 6 |
| `Finding` | One breach of one rule | 655 |

```
(Sponsor)-[:OWNS]->(Airport)-[:IN_STATE]->(State)
(Airport)-[:HAS_RUNWAY]->(Runway)-[:HAS_READING]->(ConditionReading)-[:IN_CYCLE]->(DataCycle)
(ConditionReading)-[:NEXT]->(ConditionReading)        (DataCycle)-[:NEXT]->(DataCycle)
(Sponsor)-[:RECEIVED]->(Grant)-[:FOR_AIRPORT]->(Airport)
(Grant)-[:HAS_ITEM]->(WorkItem)-[:OF_TYPE]->(WorkType)
(WorkItem)-[:ON_ASSET]->(AssetType)
(WorkItem)-[:FUNDS]->(Runway)                          (WorkItem)-[:MAY_FUND]->(Runway)
(Finding)-[:BREAKS]->(Rule)   (Finding)-[:ABOUT]->(Runway or Sponsor)   (Finding)-[:BECAUSE_OF]->(evidence)
(any node)-[:IS_A]->(Class)   (Class)-[:CAN_LINK {type}]->(Class)        (Rule)-[:APPLIES_TO]->(Class)
```

The ontology lives in the same graph as the data. Each `Class` node holds a definition. `CAN_LINK` lists the links the data may hold, and `ledger check` reports any link that is not listed. Each `Rule` node holds the full Cypher of its rule.

**Relate capabilities used**

- The embedded engine, through the Python package `relate-db` 1.3.0. No server.
- A single-file store (`.rl`), opened read-only by every command except `build` and `check`.
- Cypher: uniqueness constraints on every key, range indexes, a full-text index (used when you mistype an airport code), batch loads with `UNWIND`, `FOREACH`, `EXISTS`, `COUNT` and `COLLECT` subqueries, quantified path patterns, date and duration arithmetic.
- Paths returned as values. `ledger why` prints them as plain lines.
- A checkpoint after each batch of the load, so the write-ahead log is recycled and the file stays small.
- The MCP server of the Relate command-line tool, for agent mode (below).

## Setup and run

**Prerequisites**

- Python 3.9 or newer.
- macOS on Apple silicon, Linux, or Windows on x64. These are the platforms `relate-db` ships for. This project was tested on macOS 26.5 on Apple silicon, with Python 3.9.6 and Python 3.12.
- An internet connection for `ledger build` only. It downloads about 36 MB from faa.gov.
- No key. No account. No Docker. There is no `.env` file because nothing needs one.

**Install**

```bash
git clone <this repository>
cd runway-ledger
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.lock
pip install -e . --no-deps
```

**First result.** The store ships in the repository, so this works at once:

```bash
ledger why LRU 08/26
```

It prints the runway, its grade in each cycle, every grant for its airport with the link each work item has to this runway, the findings, and the path. A short cut of the output:

```
Runway 08/26 at LAS CRUCES INTL (LRU), LAS CRUCES NM
  Owner on the FAA record: CITY OF LAS CRUCES
  Runways of this airport today: 3 (04/22, 08/26, 12/30)

Last reported condition. This is the grade in the FAA file of each cycle, never a checked truth.
  2024-10-31  GOOD
  2025-11-27  FAIR         fell
  2026-10-29  POOR         fell
  2026-11-26  POOR         latest cycle

  FY2026  3-35-0024-045-2026  awarded 2026-09-21  $150,000  to CITY OF LAS CRUCES
        1. Reconstruct Runway      MAY_FUND this runway: the airport has 3 runways and the grant names none

  R2 poor-maybe-funded, at 2026-11-26

Path. Every line is a walk in the graph that you can run again.
  (Sponsor CITY OF LAS CRUCES)-[OWNS]->(Airport LAS CRUCES INTL (LRU))-[HAS_RUNWAY]->(Runway LRU 08/26)
  (Runway LRU 08/26)-[HAS_READING]->(ConditionReading GOOD 2024-10-31)-[NEXT]->(ConditionReading FAIR 2025-11-27)-[NEXT]->(ConditionReading POOR 2026-10-29)-[NEXT]->(ConditionReading POOR 2026-11-26)
  (Sponsor CITY OF LAS CRUCES)-[RECEIVED]->(Grant 3-35-0024-045-2026)-[HAS_ITEM]->(WorkItem 3-35-0024-045-2026#1 Reconstruct Runway)-[MAY_FUND]->(Runway LRU 08/26)
  (Rule R2 poor-maybe-funded)<-[BREAKS]-(Finding R2 LRU 08/26 at 2026-11-26)-[ABOUT]->(Runway LRU 08/26)
```

Compare it with a runway where the link is certain. The airport has one runway, so the same kind of work item gets `FUNDS`:

```bash
ledger why K68 01/19
```

![The evidence path of runway K68 01/19](docs/pictures/K68-01-19.svg)

**Build it yourself from the FAA files**

```bash
ledger build      # downloads the FAA files, writes runway-ledger.rl. About one minute.
ledger check      # runs the six rules, stores each breach as a Finding
ledger stats      # prints every number in this README
```

**Other commands**

```bash
ledger flagged R2             # lists runways that break a rule, ready to paste into `ledger why`
ledger picture LRU 08/26      # writes docs/pictures/LRU-08-26.svg, the picture at the top of this page
ledger ask                    # runs the questions in questions/questions.yaml
ledger ask 3                  # runs one question
python -m pytest              # the tests
```

Every command also runs as `python -m ledger ...`.

**The rules.** Each rule is a Cypher pattern in [ontology/rules.yaml](ontology/rules.yaml). Each breach becomes a `Finding` node, linked `BREAKS` to its rule, `ABOUT` its runway or owner, and `BECAUSE_OF` each reading, grant and work item it rests on.

| Rule | What it finds | Findings |
|---|---|---|
| R1 poor-no-surface-work | Paved public-use runway, last reported POOR or FAILED, and no runway surface work in the grants loaded for its airport | 203 |
| R2 poor-maybe-funded | Same runway, but runway surface work was funded at an airport with several runways: the link is only `MAY_FUND` | 21 |
| R3 funded-still-poor | A `FUNDS` link awarded at least a year before the latest cycle, and the runway is still POOR or FAILED | 3 |
| R4 grade-fell | The reported grade fell between two cycles | 323 |
| R5 runway-vanished | Listed in one cycle, gone in the next, airport still listed. The finding says when a runway of the same length appears under a new number | 93 |
| R6 owner-two-or-more | One owner with two or more runways that break R1. This rule walks the findings of R1 | 12 |

A finding is a reason to look. It is not a verdict.

**The questions and the class definitions.** `ledger ask` runs fixed questions, each one Cypher query with an expected answer. It prints the answer, the Cypher and the path. It needs no model and no key. The questions in [questions/questions.yaml](questions/questions.yaml) and the one-line definition of each class in [ontology/classes.yaml](ontology/classes.yaml) are the author's own work, written by hand. `ledger ask` and `ledger check` report how many are in place.

**Agent mode (optional).** An agent can ask the same graph, read-only, through the MCP server of the Relate command-line tool. Install the tool from https://relatedb.ai/docs/get-started/install/ and run:

```bash
relate serve --mcp stdio --database ./runway-ledger.rl --read-only
```

To add it to an MCP host, give the host that command. For example:

```json
{
  "mcpServers": {
    "runway-ledger": {
      "command": "relate",
      "args": ["serve", "--mcp", "stdio", "--database", "/full/path/to/runway-ledger.rl", "--read-only"]
    }
  }
}
```

The server offers two tools, `read_cypher` and `get_schema`. The graph describes itself: an agent can read the `Class` nodes and their `CAN_LINK` links to learn the model, and the `Rule` nodes to read each rule. To check agent mode without a model:

```bash
ledger agent-check
```

It starts the server, asks one question over MCP and tries one write. Tested on 27 November 2026 with the Relate tool 1.3.0:

```
Connected: relate-mcp 1.3.0
Tools: read_cypher, get_schema
Question: How many runways at public-use facilities are last reported POOR or FAILED?
  Answer: rows [{"runways": 375}]
A write must be refused, because the store is served read-only.
  Answer: refused: Only MATCH queries are allowed for read-query
Read answered: yes. Write refused: yes.
```

This was tested with a scripted MCP client. It was not tested with a model-driven agent.

## Where the data lives

- **The store:** [`runway-ledger.rl`](runway-ledger.rl), at the top of this repository. One Relate single-file store, 27 MB. Open it with `relate.connect("runway-ledger.rl", read_only=True)` in Python, or with `relate --read-only --database ./runway-ledger.rl` if you have the Relate tool.
- **The raw FAA files:** `data/raw/`, made by `ledger build`. They are not committed.

**Sources.** All data is published by the FAA. It covers the United States and its territories only.

| Source | What is read | Link |
|---|---|---|
| FAA NASR 28-day subscription, airport CSV set | `APT_BASE.csv`, `APT_RWY.csv`, `APT_CON.csv` (owner rows) | Index: https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/ |
| Cycle of 26 Nov 2026 (the latest) | | https://nfdc.faa.gov/webContent/28DaySub/extra/26_Nov_2026_APT_CSV.zip |
| Cycle of 29 Oct 2026 | | https://nfdc.faa.gov/webContent/28DaySub/extra/29_Oct_2026_APT_CSV.zip |
| Cycle of 27 Nov 2025 | | https://nfdc.faa.gov/webContent/28DaySub/extra/27_Nov_2025_APT_CSV.zip |
| Cycle of 31 Oct 2024 (the oldest archive on the index) | | https://nfdc.faa.gov/webContent/28DaySub/extra/31_Oct_2024_APT_CSV.zip |
| FAA Airport Improvement Program grant histories | One Excel file per fiscal year | Index: https://www.faa.gov/airports/aip/grant_histories |
| Fiscal year 2026 | | https://www.faa.gov/sites/faa.gov/files/2026-11/FY2026-AIP-grants.xlsx |
| Fiscal year 2025 | | https://www.faa.gov/sites/faa.gov/files/2025-11/FY_2025_AIP_Grants.xlsx |
| Fiscal year 2024 | | https://www.faa.gov/sites/faa.gov/files/2024-10/FY2024-AIP-grants.xlsx |

The FAA index also lists a full archive of each cycle back to October 2024, about 250 MB each. Each one holds the same airport CSV files inside `CSV_Data/<date>_CSV.zip`. If the small airport file of a cycle cannot be downloaded, `ledger build` reads the three CSV files it needs out of the full archive by range requests. If a file still cannot be fetched, the build says so and goes on with what loaded.

**Licence of the data.** The FAA pages above state no licence for these files, and this project claims none for them. The store in this repository is derived from them. Please check the FAA pages yourself before you reuse the data.

## Limits

- **Condition is "last reported".** The grade is what the FAA file carries in each cycle. It is not an inspection result checked here, and it can be old. `ledger why` prints the date the FAA record gives for the last airport inspection.
- **United States only.** The model would fit another country's register, but only FAA data is loaded.
- **Four cycles, not all.** The cycles are 31 Oct 2024, 27 Nov 2025, 29 Oct 2026 and 26 Nov 2026. The gaps are uneven. "Fell between two cycles" means between two cycles loaded here.
- **Three fiscal years of grants.** A runway repaired with a 2023 grant, or with state or local money, shows as "no runway surface work".
- **`FUNDS` is certain only as far as the data goes.** It means the airport has exactly one runway in the latest cycle. Helipads, water lanes and balloon sites are not counted as runways.
- **`MAY_FUND` is not a share.** A grant amount is for the whole grant. Nothing is split between work items or runways.
- **Only the word "runway" counts.** A work item is runway work when the FAA text says "Runway". "Construct/Extend Safety Area" is not linked.
- **910 of 10,160 grants are not tied to one airport.** 898 are state block grants and state-wide grants, 8 are for new airports not yet in the airport file, 4 are area-wide planning grants. They are kept as `Grant` nodes with no airport.
- **Sponsor names are matched by spelling.** "County of Clark" in the grant file and "CLARK COUNTY" in the airport file are two `Sponsor` nodes. They meet at the airport: one `OWNS` it, the other `RECEIVED` a grant for it.
- **Owners of privately owned airports are not loaded.** Many are private persons.
- **A renumbered runway loses its history.** When 12/30 becomes 13/31, the file lists a new runway. Rule R5 flags the old one and names the likely new one.
- **A finding is a reason to look, not a verdict.**

## Tools used

- **Relate** by Neo4j: `relate-db` 1.3.0 (Python package, Apache-2.0). Optional: the Relate command-line tool 1.3.0, for agent mode only.
- **Third-party tools:** Python 3, `openpyxl` (reads the FAA Excel files), `PyYAML` (reads the questions, classes and rules), `pytest` (tests). Exact versions are in [requirements.lock](requirements.lock).
- **AI tools:** This project was built with an AI coding assistant (Claude, by Anthropic), directed and reviewed by the author. The assistant wrote the code, the tests and the first drafts of the documents. The competency questions and the class definitions are written by the author herself, by hand.
- **Earlier code:** none. Every file in this repository was started on or after 27 November 2026.

## What is in this repository

```
runway-ledger.rl          the graph: one Relate store file
ledger/                   the Python package and the `ledger` command
ontology/classes.yaml     the classes, their definitions, and the links allowed
ontology/rules.yaml       the six rules, as Cypher
questions/questions.yaml  the competency questions
tests/                    the tests and their small invented fixtures
docs/STATUS.md            what works, what does not, and the numbers
docs/pictures/            pictures written by `ledger picture`
data/raw/                 FAA downloads (made by `ledger build`, not committed)
```
