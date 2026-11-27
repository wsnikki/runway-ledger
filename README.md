# Runway Ledger

Ask why a US runway is flagged, and get the path: its last reported condition over time, its owner, the federal grants, the work they paid for, the sentence that names the runway, and the rule that fired.

An entry for the Relate by Neo4j Hackathon. Author: Sangnan Wu.

![The evidence path of runway APV 08/26](docs/pictures/APV-08-26.svg)

## Use case

The US Federal Aviation Administration (FAA) publishes two separate things.

- A register of every airport and runway, with a condition grade for each runway. It comes out again every 28 days.
- A list of the federal grants paid to airports each year, with one line of text on the work.

A person who checks airport spending wants to join them. Which runways are last reported in poor condition? Which could get federal money? Which got it, and what is the evidence? That person can be a state auditor, a state aviation office, an airport owner or a reporter.

The join is harder than it looks. **The FAA grant file never names the runway.** It names the airport and says "Rehabilitate Runway". In the three fiscal years loaded here, 3,074 grant lines pay for runway work, and none gives a runway number.

A second public source does. The US Treasury's spending site, USAspending.gov, holds one record for the same grant, and its text is written in sentences: "THIS PROJECT REHABILITATES 6,500 FEET OF EXISTING PAVED RUNWAY 18/36". Runway Ledger loads that sentence into the graph as a node, and lets the graph decide what it proves.

So the model has three kinds of link from money to a runway. They are never mixed.

| Link | Who writes it | What it means |
|---|---|---|
| `MAY_FUND` | The load, straight from the FAA files | A candidate. One link to each runway the airport has. It is never edited. |
| `FUNDS` | A rule, inside the graph | Certain, with a `basis`. `item sentence`: the record has a sentence for this work and it names this runway. `grant text`: the record names it elsewhere, a weaker basis. `only runway`: the airport has one runway, which is an inference from the register and not a statement of the grant. |
| `RULED_OUT` | A rule, inside the graph | The sentence for this work names another runway of the airport, not this one. |

A table hides this difference. A graph keeps it, and a rule can walk it. The verdict also stays tied to its evidence: delete the quoted sentence, derive again, and the runway it ruled out is a candidate again ([tests/test_rules.py:87](tests/test_rules.py)).

The relationships that matter:

- runway to its condition readings, one per data cycle, each linked to the next, each with the inspector's own remark
- airport to its owner on the FAA record, and two spellings of one owner to one `Owner` node
- grant to its work items, grant to its Treasury record, record to each sentence that names a runway (`Mention`), and the sentence to the runway it names
- work item to a runway by `MAY_FUND`, `FUNDS` or `RULED_OUT`
- finding to its rule, the runway it is about, and the readings, grants, work items and sentences it rests on

The numbers, for the FAA data cycle of 26 November 2026 and the grants of fiscal years 2024 to 2026:

| Fact | Count |
|---|---|
| Runways listed (the FAA file also counts helipads and water lanes) | 23,215 |
| At public-use facilities | 7,480 |
| Of those, last reported POOR or FAILED | 375 |
| Of those, paved runways | 232 |
| Grant lines that pay for runway work | 3,074 |
| Of those, the FAA grant file names the runway | 0 |
| Of those, a sentence of the Treasury record names a runway | 2,721 (88.5%) |
| At airports with several runways: grant lines resolved by the text | 1,345 of 1,417 (94.9%) |
| At airports with one runway: the text names that same runway, where both sources speak | 1,229 of 1,254 (98.0%) |

The 232 paved public-use runways last reported POOR or FAILED, each counted once:

| Where the runway stands | Rule | Count |
|---|---|---|
| The airport got runway money, and the Treasury record shows it went to another runway | R1 | 7 |
| The Treasury record names this runway | R2 | 17 |
| Runway money at the airport, still unknown which runway | R3 | 6 |
| Eligible, paid directly by the FAA, and no runway work funded | R4 | 45 (17 of them the main or only runway) |
| The airport is outside the national plan, so no federal airport grant is possible | R5 | 102 |
| Any federal money is hidden inside a state block grant | R6 | 33 |
| Left out of these rules: closed airport, military, or runway closed by an FAA remark | | 22 |

Every number comes from `ledger stats` and `ledger check`. You can run both.

## How it uses Relate

- **Mode: single file.** The whole graph is `runway-ledger.rl`, in this repository.
- **Why this mode:** The data is a register that changes every 28 days, not a stream. One build writes it, then every command only reads it. One file is easy to ship in a repository, easy for a judge to open, and easy to hand to an agent read-only. There is no server, no account and no key. The file is 15 MB.
- **What the graph models:** 178,180 nodes and 417,325 links.

| Node | What it is | Count |
|---|---|---|
| `Airport` | One landing facility. Key: `SITE_NO` plus `SITE_TYPE_CODE` | 20,841 |
| `Runway` | One runway, helipad or water lane of an airport | 24,923 |
| `ConditionReading` | The grade of one runway in one data cycle, with the inspector's remark | 94,015 |
| `DataCycle` | One FAA 28-day cycle | 4 |
| `State` | One US state or territory. Ten are state block grant states | 59 |
| `Sponsor` | One spelling of an owner on the FAA record, or of a body that received a grant | 5,298 |
| `Owner` | One owner that two or more spellings point at | 1,002 |
| `Grant` | One federal grant | 10,160 |
| `FiscalYear` | One fiscal year of grants | 3 |
| `WorkItem` | One piece of work named in a grant | 15,401 |
| `WorkType` | The verb: Rehabilitate, Reconstruct, Reseal | 26 |
| `AssetType` | The asset: Runway, Runway Lighting, Taxiway | 179 |
| `AwardRecord` | The USAspending record of one grant, with its public address | 2,758 |
| `Mention` | One sentence of a record that names a runway by number, quoted as written | 2,787 |
| `SourceFile` | One file the build read, with its address, checksum and fetch time | 8 |
| `Class` | One class of the small ontology, with the author's definition | 17 |
| `Rule` | One rule, with its own Cypher text | 17 |
| `Finding` | One thing a rule flags | 682 |

```
(Sponsor)-[:OWNS]->(Airport)-[:IN_STATE]->(State)
(Airport)-[:HAS_RUNWAY]->(Runway)-[:HAS_READING]->(ConditionReading)-[:IN_CYCLE]->(DataCycle)
(ConditionReading)-[:NEXT]->(ConditionReading)        (DataCycle)-[:NEXT_CYCLE]->(DataCycle)
(Sponsor)-[:RECEIVED]->(Grant)-[:FOR_AIRPORT]->(Airport)        (Grant)-[:IN_YEAR]->(FiscalYear)
(Grant)-[:FOR_STATE]->(State)                          a state block grant: its only link to a place
(Grant)-[:HAS_ITEM]->(WorkItem)-[:OF_TYPE]->(WorkType)          (WorkItem)-[:ON_ASSET]->(AssetType)
(Grant)-[:DESCRIBED_BY]->(AwardRecord)-[:HAS_MENTION]->(Mention)-[:NAMES]->(Runway)
(AwardRecord)-[:NAMES_AIRPORT]->(Airport)              a block grant record that names its airport
(WorkItem)-[:EVIDENCED_BY {basis}]->(Mention)
(WorkItem)-[:MAY_FUND]->(Runway)    (WorkItem)-[:FUNDS {basis}]->(Runway)    (WorkItem)-[:RULED_OUT]->(Runway)
(Sponsor)-[:SAME_AS]->(Owner)       (Sponsor)-[:MAY_BE_SAME]->(Owner)
(DataCycle)-[:FROM_FILE]->(SourceFile)   (FiscalYear)-[:FROM_FILE]->(SourceFile)   (AwardRecord)-[:FROM_FILE]->(SourceFile)
(Finding)-[:FROM_RULE]->(Rule)   (Finding)-[:ABOUT]->(Runway, Airport or Sponsor)   (Finding)-[:BECAUSE_OF]->(evidence)
(Rule)-[:APPLIES_TO]->(Class)
```

The load writes only what the sources say. Every judgement is made afterwards, inside the graph, by Cypher that the graph itself holds on its `Rule` nodes: the `FUNDS` and `RULED_OUT` links, the `Owner` nodes, and every `Finding`. One function deletes all of them and derives them again on any open connection ([ledger/derive.py:53](ledger/derive.py)).

The ontology lives in the same graph as the data. Each `Class` node holds a definition. The links the data may hold are listed in [ontology/classes.yaml](ontology/classes.yaml), and the build turns that list into a Relate graph type, so the engine itself refuses a link between the wrong kinds of node.

**Relate capabilities used.** Each one is in the code at the line given.

- The embedded engine, through the Python package `relate-db` 1.3.0. No server. [ledger/graph.py:54](ledger/graph.py)
- A single-file store (`.rl`). Every command except `build` opens it read-only and leaves the file as it was. Test: [tests/test_commands.py:319](tests/test_commands.py)
- A graph type that the engine enforces, added with `ALTER CURRENT GRAPH TYPE ADD`. [ledger/graph.py:137](ledger/graph.py). A wrong link is refused: [tests/test_graph.py:68](tests/test_graph.py). Relate 1.3.0 keeps one pair of ends per link type, so 26 link types are checked at both ends and 3 (`ABOUT`, `BECAUSE_OF`, `FROM_FILE`) at the end their pairs share; `ledger check` verifies the other end.
- Uniqueness constraints on every key, and range indexes. [ledger/graph.py:89](ledger/graph.py), [ledger/graph.py:91](ledger/graph.py)
- Two full-text indexes, on airports and on owners ([ledger/graph.py:94](ledger/graph.py), [ledger/graph.py:97](ledger/graph.py)), read with the `SEARCH` clause in the same statement as a graph walk when you mistype an airport code ([ledger/why.py:30](ledger/why.py), [ledger/why.py:37](ledger/why.py)). Typed text is cleaned of the characters the analyzer rejects ([ledger/why.py:189](ledger/why.py)).
- A quantified path with an upper bound, for the reading history of a runway as one walk. [ledger/why.py:63](ledger/why.py)
- `SHORTEST 2 GROUPS`, which separates the ownership path from the money path of a runway in one statement, and `ALL SHORTEST` for the certain money paths. Neither can pass through a candidate. [ledger/why.py:121](ledger/why.py), [ledger/why.py:127](ledger/why.py)
- Cypher stored in the graph and run from it: `MERGE` with `ON CREATE`, `FOREACH`, `EXISTS` and `CALL` subqueries, pattern comprehensions, `reduce`, date and duration arithmetic. [ontology/rules.yaml:116](ontology/rules.yaml), [ontology/rules.yaml:265](ontology/rules.yaml), [ontology/rules.yaml:346](ontology/rules.yaml), [ontology/rules.yaml:450](ontology/rules.yaml)
- Batch loads with `UNWIND`, a checkpoint after each batch, and 1 MiB snapshot shards (`RELATE_SHARD_TARGET_BYTES`), which keep the file at 15 MB where the defaults gave 29 MB. [ledger/graph.py:74](ledger/graph.py), [ledger/graph.py:52](ledger/graph.py)
- Paths returned as values. `ledger why --full` prints them as plain lines. [ledger/why.py:174](ledger/why.py)
- The MCP server of the Relate command-line tool, for agent mode (below). [ledger/agent.py:32](ledger/agent.py)

Not used, on purpose: a vector index (the work text is a few hundred fixed phrases), a point index, and the preview `db.ontology` procedures.

## Setup and run

**Prerequisites**

- Python 3.9 or newer.
- macOS on Apple silicon, Linux, or Windows on x64. These are the platforms `relate-db` ships for. This project was tested on macOS 26.5 on Apple silicon, with Python 3.9.6 and Python 3.12.13.
- An internet connection for `ledger build` only. It downloads about 36 MB from faa.gov. The Treasury records are already in the repository.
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
ledger why APV 08/26
```

The first line is the verdict. Then the runway, its grade in each cycle, the inspector's remark, each runway work item with its link to this runway, the quoted sentence, and the public address of the record:

```
APV 08/26: POOR on 2026-11-26. APV got runway surface money: 1 work item(s) in 1 grant(s). The Treasury record names runway 18/36, not 08/26. This runway is not the main runway.

  Runway 08/26 at APPLE VALLEY (APV), APPLE VALLEY CA. 4,100 ft x 60 ft, ASPH, not the main runway.
  Runways of this airport today: 2 (08/26, 18/36).
  Airport: public-use, in the national plan (NPIAS).
  Owner on the FAA record: COUNTY OF SAN BERNARDINO
  Last reported condition (the grade in each FAA cycle, never a checked truth): POOR 2024-10-31, POOR 2025-11-27, POOR 2026-10-29, POOR 2026-11-26
  Inspector's remark, 2026-11-26: "LRG CRACKS, RAVELING."

  FY2026  3-06-0009-014-2026  awarded 2026-09-01  $5,936,870  to COUNTY OF SAN BERNARDINO
        1. Rehabilitate Runway
           RULED OUT for this runway: the sentence names 18/36
           "THIS PROJECT REHABILITATES 6,500 FEET OF EXISTING PAVED RUNWAY 18/36 TO MAINTAIN THE STRUCTURAL INTEGRITY AND MINIMIZE FOREIGN OBJECT DEBRIS TO EXTEND ITS USEFUL LIFE."
           https://www.usaspending.gov/award/ASST_NON_30600090142026_069

  R1 money-went-to-another-runway, at 2026-11-26
```

Add `--full` for every grant, the evidence of each finding and the paths, or `--format json` for a program.

Compare it with a runway where the link is certain. The airport has one runway, and the record's sentence names it too:

```bash
ledger why K68 01/19
```

![The evidence path of runway K68 01/19](docs/pictures/K68-01-19.svg)

A third case, Las Cruces, shows why the quoted sentence matters. `ledger why LRU 08/26` finds two 2026 grants whose record names runway 8/26 and says "THIS GRANT FUNDS PHASE 1, WHICH CONSISTS OF DESIGN", an earlier grant that names 12/30, and the inspector's remark that the rebuild is planned for fiscal year 2027. So the finding says "likely design or one phase", not "repaired".

**Build it yourself from the sources**

```bash
ledger build      # downloads the FAA files, writes runway-ledger.rl. About one minute. The only command that writes.
ledger check      # read-only: runs every rule again and compares with the store
ledger stats      # prints every number in this README
```

`ledger build` reads the Treasury records from `data/usaspending-awards.jsonl`, so it gives the same graph with or without the network. `ledger build --refresh-awards` fetches every record again from USAspending.gov, which takes about three minutes in all.

**Other commands**

```bash
ledger flagged                # lists what rule R1 flags, ready to paste into `ledger why`
ledger flagged R4             # the same for another rule
ledger why LRU                # with no runway: lists the runways of the airport
ledger why "clark county"     # not a code: searches airports and owners by name
ledger picture APV 08/26      # writes docs/pictures/APV-08-26.svg, the picture at the top of this page
ledger ask                    # runs the questions in questions/questions.yaml
ledger ask 3                  # runs one question
python -m pytest              # the tests
```

`why`, `flagged`, `stats` and `check` take `--format json`. Every command also runs as `python -m ledger ...`.

**The rules.** Each rule is a Cypher statement in [ontology/rules.yaml](ontology/rules.yaml), copied onto a `Rule` node and run from there. A verdict rule writes a link. A finding rule writes a `Finding` node, linked `FROM_RULE` to its rule, `ABOUT` its runway, airport or owner, and `BECAUSE_OF` each reading, grant, work item and sentence it rests on.

| Rule | What it derives | Links |
|---|---|---|
| V1 funds-by-item-sentence | `FUNDS`: the record's sentence for this work item names the runway | 2,787 |
| V2 funds-by-grant-text | `FUNDS`, weaker: another sentence of the record names the runway | 70 |
| V3 funds-only-runway | `FUNDS`, an inference: the airport has one runway and no sentence names it | 49 |
| V4 ruled-out-by-item-sentence | `RULED_OUT`: the item's own sentence names another runway | 1,546 |
| V5 one-owner-two-spellings | `SAME_AS` or `MAY_BE_SAME` to one `Owner`, with the shared airports as evidence | 2,028 |

| Rule | What it finds | Findings |
|---|---|---|
| R1 money-went-to-another-runway | Paved runway last reported POOR or FAILED; the airport got runway surface money; the record of every such work item names another runway | 7 |
| R2 named-by-the-record | Same runway, and the record names it. Says "likely design or one phase" when the record speaks only of design or no grant is above $300,000 | 17 |
| R3 money-still-unknown | Same runway, runway money at the airport, and nothing settles which runway it was for | 6 |
| R4 eligible-nothing-funded | Same runway at an airport in the national plan, open, paid directly, with no runway surface work in the grants loaded. Says whether it is the main runway | 45 |
| R5 outside-the-system | Same runway at an airport outside the national plan: no federal airport grant is possible | 102 |
| R6 hidden-in-state-block-grant | Same runway at a nonprimary airport in a block grant state: any money is inside a state grant that names no airport | 33 |
| R7 funded-not-yet-better | A `FUNDS` link awarded two years or more before the latest cycle, and the runway is still POOR or FAILED | 2 |
| R8 funded-and-improved | A `FUNDS` link, and the grade rose afterwards: the loop closes | 23 |
| R9 grade-fell | The reported grade fell between two cycles and the inspection date changed. `ledger stats` prints the rises beside the falls | 314 |
| R10 register-changed | The register changed: a runway is listed in one cycle and not in the next. Says when a runway of the same length appears under a new number | 93 |
| R11 text-and-register-disagree | Check: a record names a runway designator the airport does not have today | 35 |
| R12 one-owner-two-airports | One owner with an R4 runway at one airport and certain runway money at another. Says which owner match it walked | 5 |

R1 to R6 are six groups with no overlap: each of the 210 runways they look at is in exactly one. A finding is a reason to look. It is not a verdict on anyone.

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

The server offers two tools, `read_cypher` and `get_schema`. The graph describes itself: an agent can read the `Class` nodes to learn the model, and the `Rule` nodes to read each rule. To check agent mode without a model:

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

This was tested with a scripted MCP client. It was not tested with a model-driven agent. While a server holds the store, `ledger build` cannot write it, and says so in plain words.

## Where the data lives

- **The store:** [`runway-ledger.rl`](runway-ledger.rl), at the top of this repository. One Relate single-file store, 15 MB. Open it with `relate.connect("runway-ledger.rl", read_only=True)` in Python, or with `relate --read-only --database ./runway-ledger.rl` if you have the Relate tool.
- **The Treasury records:** [`data/usaspending-awards.jsonl`](data/usaspending-awards.jsonl), 2.3 MB, one record per line. It is committed so that the build gives the same graph offline.
- **The raw FAA files:** `data/raw/`, made by `ledger build`. They are not committed.

**Sources.** All data is published by the US federal government. It covers the United States and its territories only.

| Source | What is read | Link |
|---|---|---|
| FAA NASR 28-day subscription, airport CSV set | `APT_BASE.csv`, `APT_RWY.csv`, `APT_CON.csv` (owner rows), `APT_RMK.csv` (the inspector's remarks) | Index: https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/ |
| Cycle of 26 Nov 2026 (the latest) | | https://nfdc.faa.gov/webContent/28DaySub/extra/26_Nov_2026_APT_CSV.zip |
| Cycle of 29 Oct 2026 | | https://nfdc.faa.gov/webContent/28DaySub/extra/29_Oct_2026_APT_CSV.zip |
| Cycle of 27 Nov 2025 | | https://nfdc.faa.gov/webContent/28DaySub/extra/27_Nov_2025_APT_CSV.zip |
| Cycle of 31 Oct 2024 (the oldest archive on the index) | | https://nfdc.faa.gov/webContent/28DaySub/extra/31_Oct_2024_APT_CSV.zip |
| FAA airport grant histories (the Airport Improvement Program and the infrastructure-law programmes in the same file) | One Excel file per fiscal year | Index: https://www.faa.gov/airports/aip/grant_histories |
| Fiscal year 2026 | | https://www.faa.gov/sites/faa.gov/files/2026-11/FY2026-AIP-grants.xlsx |
| Fiscal year 2025 | | https://www.faa.gov/sites/faa.gov/files/2025-11/FY_2025_AIP_Grants.xlsx |
| Fiscal year 2024 | | https://www.faa.gov/sites/faa.gov/files/2024-10/FY2024-AIP-grants.xlsx |
| USAspending.gov award records (US Treasury) | The description of one record per grant, looked up by Award ID: the FAA grant number without hyphens. Asked for 2,799 grants (every grant with runway work, and every state block grant); 2,758 have a record | API: https://api.usaspending.gov/ . One record: https://www.usaspending.gov/award/ASST_NON_30600090142026_069 |
| FAA State Block Grant Program | The list of the ten participating states, kept in `data/state-block-grant-states.yaml` | https://www.faa.gov/airports/aip/state_block |

The FAA index also lists a full archive of each cycle back to October 2024, about 250 MB each. Each one holds the same airport CSV files inside `CSV_Data/<date>_CSV.zip`. If the small airport file of a cycle cannot be downloaded, `ledger build` reads the four CSV files it needs out of the full archive by range requests. If a file still cannot be fetched, the build says so and goes on with what loaded.

**Licence of the data.** The FAA pages above state no licence for these files, and this project claims none for them. USAspending.gov is the US Treasury's public spending site; its pages state no licence for the data beyond US federal publication, and this project claims none. The store and the copy of the records in this repository are derived from these sources. Please check the pages yourself before you reuse the data.

## Limits

- **Condition is "last reported".** The grade is what the FAA file carries in each cycle. It is one of five words chosen by an inspector on a visit, not a measured pavement index, and it can be old. `ledger why` prints the inspection date on the FAA record.
- **POOR is a grade, not a statement that a runway cannot be used.** The FAA writes: "even a runway in 'poor' condition is still safe for flight operations. It simply requires more frequent inspections and often more intensive pavement maintenance" (National Plan of Integrated Airport Systems 2025-2029, under Rehabilitation/Reconstruction, https://www.faa.gov/sites/faa.gov/files/airports/planning_capacity/npias/current/ARP-NPIAS-2025-2029-Narrative.pdf ). No output here says more than the grade and the inspector's remark.
- **United States only.** The model would fit another country's register, but only US data is loaded.
- **Four cycles, not all.** The cycles are 31 Oct 2024, 27 Nov 2025, 29 Oct 2026 and 26 Nov 2026. The gaps are uneven. "Fell between two cycles" means between two cycles loaded here.
- **Three fiscal years of grants.** A runway repaired with a 2023 grant, or with state or local money, shows as "no runway work funded". The same FAA plan says major rehabilitation "may be necessary on a 15- to 25-year cycle".
- **`FUNDS` on the basis `only runway` is an inference.** It means the airport lists one runway in the latest cycle. In 25 of 1,254 such work items the record names another designator. Helipads, water lanes and balloon sites are not counted as runways.
- **A `FUNDS` link is not a finished repair.** A grant can pay for design or one phase. The amount is for the whole grant; nothing is split between work items or runways.
- **The match of a work item to its sentence is a heuristic.** It goes by the kind of asset and the verb. Its basis is on the link. 30 of 30 random resolutions read by hand were right; no full audit was done.
- **`RULED_OUT` is strict.** It needs a sentence of the work item itself, every designator in it on today's register, and no more feet of work than the named runways are long. So 72 work items at airports with several runways stay candidates.
- **"Nonprimary" is approximated.** Rule R6 takes an airport with no Part 139 certificate as nonprimary. The FAA's own list of airport roles is not loaded.
- **State block grants.** 825 grants name a state and no airport. 96 of their Treasury records name one airport, and 53 of those a runway; for the rest the files cannot say where the money went, and nothing here claims they can.
- **Only the word "runway" counts.** A work item is runway work when the FAA text says "Runway". "Construct/Extend Safety Area" is not linked.
- **910 of 10,160 grants are not tied to one airport.** 898 carry a state-wide or state block grant code, 8 are for new airports not yet in the airport file, 4 are area-wide planning grants.
- **Owner spellings.** Two spellings are `SAME_AS` one owner only when all their distinctive words match and they meet at an airport. 30 of 30 such pairs read by hand were the same body. Everything looser is `MAY_BE_SAME`, a candidate.
- **Owners of privately owned airports are not loaded.** Many are private persons.
- **A renumbered runway loses its history.** When 12/30 becomes 13/31, the file lists a new runway. Rule R10 flags the old one and names the likely new one; rule R11 flags grant text that still uses the old number.
- **A closed runway is found by the words of an FAA remark** ("CLSD INDEFLY"), not by a status field. Partial and seasonal closures are not counted as closed.
- **A finding is a reason to look, not a verdict.**

## Tools used

- **Relate** by Neo4j: `relate-db` 1.3.0 (Python package, Apache-2.0). Optional: the Relate command-line tool 1.3.0, for agent mode only.
- **Third-party tools:** Python 3, `openpyxl` (reads the FAA Excel files), `PyYAML` (reads the questions, classes and rules), `pytest` (tests). Exact versions are in [requirements.lock](requirements.lock).
- **AI tools:** This project was built with an AI coding assistant (Claude, by Anthropic), directed and reviewed by the author. The assistant wrote the code, the tests and the first drafts of the documents. The competency questions and the class definitions are written by the author herself, by hand.
- **Earlier code:** none. Every file in this repository was started on or after 27 November 2026.

## What is in this repository

```
runway-ledger.rl                   the graph: one Relate store file
ledger/                            the Python package and the `ledger` command
ontology/classes.yaml              the classes, their definitions, and the links allowed
ontology/rules.yaml                the five verdict rules and twelve finding rules, as Cypher
questions/questions.yaml           the competency questions
data/usaspending-awards.jsonl      the Treasury records the build reads
data/state-block-grant-states.yaml the ten state block grant states, with the FAA page
tests/                             the tests and their small invented fixtures
docs/STATUS.md                     what works, what does not, and the numbers
docs/pictures/                     pictures written by `ledger picture`
data/raw/                          FAA downloads (made by `ledger build`, not committed)
```
