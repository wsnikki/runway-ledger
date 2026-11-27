# How Runway Ledger uses Relate, in full

The short version is in the [README](../README.md#how-it-uses-relate). This page gives the whole model and one file and line for every capability. A test ([tests/test_docs.py](../tests/test_docs.py)) fails when a line cited here moves.

Every count was printed by `ledger stats --full` on 27 November 2026. The same output is in [samples/stats-full.txt](samples/stats-full.txt).

## The model

178,178 nodes and 417,294 links. 18 node labels, 29 link types.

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
| `WorkType` | The verb: Rehabilitate, Reconstruct, Reseal. It holds the verb stems a sentence uses for it | 26 |
| `AssetType` | The asset: Runway, Runway Lighting, Taxiway. It holds the kinds of sentence that describe it | 179 |
| `AwardRecord` | The record of one grant on USAspending.gov, with its public address and what it says the grant pays for | 2,758 |
| `Mention` | One sentence of a record that names a runway by number, quoted as written, with the words read out of it | 2,787 |
| `SourceFile` | One file the build read, with its address, checksum and fetch time | 8 |
| `Class` | One class of the small ontology | 17 |
| `Rule` | One rule, with its own Cypher text | 18 |
| `Finding` | One thing a rule flags | 679 |

```
(Sponsor)-[:OWNS]->(Airport)-[:IN_STATE]->(State)
(Airport)-[:HAS_RUNWAY]->(Runway)-[:HAS_READING]->(ConditionReading)-[:IN_CYCLE]->(DataCycle)
(ConditionReading)-[:NEXT]->(ConditionReading)        (DataCycle)-[:NEXT_CYCLE]->(DataCycle)
(Sponsor)-[:RECEIVED]->(Grant)-[:FOR_AIRPORT]->(Airport)        (Grant)-[:IN_YEAR]->(FiscalYear)
(Grant)-[:FOR_STATE]->(State)                          a state block grant: its only link to a place
(Grant)-[:HAS_ITEM]->(WorkItem)-[:OF_TYPE]->(WorkType)          (WorkItem)-[:ON_ASSET]->(AssetType)
(Grant)-[:DESCRIBED_BY]->(AwardRecord)-[:HAS_MENTION]->(Mention)-[:NAMES]->(Runway)
(AwardRecord)-[:NAMES_AIRPORT]->(Airport)              a block grant record that names its airport
(WorkItem)-[:EVIDENCED_BY {basis, rule}]->(Mention)    derived by rule V1
(WorkItem)-[:MAY_FUND]->(Runway)    (WorkItem)-[:FUNDS {basis}]->(Runway)    (WorkItem)-[:RULED_OUT]->(Runway)
(Sponsor)-[:SAME_AS]->(Owner)       (Sponsor)-[:MAY_BE_SAME]->(Owner)
(DataCycle)-[:FROM_FILE]->(SourceFile)   (FiscalYear)-[:FROM_FILE]->(SourceFile)   (AwardRecord)-[:FROM_FILE]->(SourceFile)
(Finding)-[:FROM_RULE]->(Rule)   (Finding)-[:ABOUT]->(Runway, Airport or Sponsor)   (Finding)-[:BECAUSE_OF]->(evidence)
(Rule)-[:APPLIES_TO]->(Class)
```

### How much of it the rules read

The whole FAA register is loaded, so most of the graph is private-use airfields.

| Part | Nodes |
|---|---|
| Private-use: 15,656 airfields, their 17,314 runways, helipads and water lanes, 64,046 readings. Kept so the register is whole. No rule reads them | 97,016 (54.4%) |
| The working set: 5,185 public-use airports with 7,609 runways and 29,969 readings, and all the grants, records, sentences, owners, rules and findings | 81,162 |
| The slice of the live page: the 558 airports a finding touches, after the rules ran. It gives all 679 findings | 10,619 |

52,715 of the 94,015 readings carry no grade; 50,308 of those are at private-use airfields.

## What the load writes, and what the graph derives

The load is Python. It reads and looks up; it does not decide.

- It reads the FAA files into airports, runways, readings, grants and work items.
- It reads each sentence of an award record into words ([ledger/mentions.py:253](../ledger/mentions.py)): the runway numbers as written, the verb words as written, the kind of runway asset its words point to (surface, lighting, guidance, signage, marking, closure, safety area), the surface words CONCRETE and ASPHALT, the feet, and what the phase sentences say the grant pays for. Each sentence that names a runway becomes a `Mention` node. This reading is keyword lists in code, not Cypher.
- It looks each runway number up among the runways of the grant's airport and writes `NAMES`: "8/26" is runway 08/26. It writes `MAY_FUND` from a runway work item to each runway its airport has. Neither link is edited afterwards.
- It writes the two word lists the match needs onto nodes: the verb stems on `WorkType`, the asset kinds on `AssetType` ([ledger/graph.py:277](../ledger/graph.py)).

Every judgement is made afterwards, inside the graph, by Cypher that the graph itself holds on its `Rule` nodes:

- **V1** decides which sentence belongs to which work item, by comparing the words on the `Mention` with the stems and kinds on the work item's `WorkType` and `AssetType`, and writes `EVIDENCED_BY` with its basis ([ontology/rules.yaml:76](../ontology/rules.yaml)). On the full graph it makes 3,245 links: 3,160 `item sentence`, 85 `grant text`. A test runs this rule alone on a tiny graph ([tests/test_match_rule.py:56](../tests/test_match_rule.py)).
- **V2, V3, V4** write `FUNDS`; **V5** writes `RULED_OUT`; **V6** writes the `Owner` nodes and their links; **R1 to R12** write every `Finding`.

One function deletes all of these and derives them again on any open connection ([ledger/derive.py:54](../ledger/derive.py)). The same function runs on the file, on a memory engine in Python, and, as the same Cypher, in the browser build.

So a verdict stays tied to its evidence. Delete one quoted sentence, derive again, and the runway it ruled out is a candidate again ([tests/test_rules.py:91](../tests/test_rules.py)).

The ontology lives in the same graph as the data. Each class is a `Class` node; it holds the author's definition once she has written it, and today none of the 17 is written. The links the data may hold are listed in [ontology/classes.yaml](../ontology/classes.yaml), and the build turns that list into a Relate graph type, so the engine itself refuses a link between the wrong kinds of node.

## Capabilities used, each with its file and line

- The embedded engine, through the Python package `relate-db` 1.3.0. No server. [ledger/graph.py:60](../ledger/graph.py)
- A single-file store (`.rl`). Every command except `build` opens it read-only and leaves the file as it was. Test: [tests/test_commands.py:413](../tests/test_commands.py)
- A graph type that the engine enforces, added with `ALTER CURRENT GRAPH TYPE ADD`. [ledger/graph.py:143](../ledger/graph.py). A wrong link is refused: [tests/test_graph.py:68](../tests/test_graph.py). Relate 1.3.0 keeps one pair of ends per link type, so 26 link types are checked at both ends and 3 (`ABOUT`, `BECAUSE_OF`, `FROM_FILE`) at the end their pairs share; `ledger check` verifies the other end.
- Uniqueness constraints on every key, and range indexes. [ledger/graph.py:95](../ledger/graph.py), [ledger/graph.py:97](../ledger/graph.py)
- Two full-text indexes, on airports and on owners ([ledger/graph.py:100](../ledger/graph.py), [ledger/graph.py:103](../ledger/graph.py)), read with the `SEARCH` clause in the same statement as a graph walk when you mistype an airport code ([ledger/why.py:30](../ledger/why.py), [ledger/why.py:37](../ledger/why.py)). Typed text is cleaned of the characters the analyzer rejects ([ledger/why.py:210](../ledger/why.py)).
- A quantified path with an upper bound, for the reading history of a runway as one walk. [ledger/why.py:63](../ledger/why.py)
- `SHORTEST 2 GROUPS`, which separates the ownership path from the money path of a runway in one statement, and `ALL SHORTEST` for the certain money paths. Neither can pass through a candidate. [ledger/why.py:121](../ledger/why.py), [ledger/why.py:127](../ledger/why.py)
- A seven-link path pattern for rule R12, from a runway with nothing funded to its owner and on to runway money at another airport. [ledger/why.py:148](../ledger/why.py), and for the live page [ledger/export_web.py:213](../ledger/export_web.py)
- Cypher stored in the graph and run from it: list predicates with `STARTS WITH`, `CASE` inside `CREATE`, `MERGE` with `ON CREATE`, `FOREACH`, `EXISTS` and `CALL` subqueries, pattern comprehensions, `reduce`, date and duration arithmetic. [ontology/rules.yaml:71](../ontology/rules.yaml), [ontology/rules.yaml:166](../ontology/rules.yaml), [ontology/rules.yaml:331](../ontology/rules.yaml), [ontology/rules.yaml:413](../ontology/rules.yaml), [ontology/rules.yaml:520](../ontology/rules.yaml)
- Batch loads with `UNWIND`, a checkpoint after each batch, and 1 MiB snapshot shards (`RELATE_SHARD_TARGET_BYTES`), which keep the file small. [ledger/graph.py:80](../ledger/graph.py), [ledger/graph.py:58](../ledger/graph.py)
- Paths returned as values. `ledger why --full` prints each walk as a plain line, and under each group the Cypher that returned it. [ledger/why.py:195](../ledger/why.py)
- Memory mode in Python: `ledger export-web` loads the page's slice into a memory engine, derives, and compares every finding with the file before it writes anything. [ledger/export_web.py:546](../ledger/export_web.py)
- The browser build, `@relate/relate-wasm` 1.3.0, in a worker, in memory. It loads the slice, runs the 18 rules, and derives again when a sentence is removed. [docs/demo/worker.js:93](demo/worker.js)
- The MCP server of the Relate command-line tool, read-only, for free Cypher from an agent. [ledger/agent.py:32](../ledger/agent.py)

Not used, on purpose: a vector index (the work text is a few hundred fixed phrases), a point index, and the preview `db.ontology` procedures.

## Which queries need a graph, and which do not

Do not: the counts, the search, the list of flagged runways, and rules R1 to R6 taken alone, which are joins and anti-joins. The reading history is three hops over four cycles.

Do:

- The verdict as a link derived from evidence nodes, and taken back when the evidence goes. The chain is four rules long: V1 ties the sentence to the work item, V2 funds, V5 rules out, R1 flags.
- The walk from a finding to its proof: `BECAUSE_OF` to readings, grants, work items and sentences, then on to the record and the source file. The number of pieces and the depth differ from finding to finding.
- Rules that read what other rules derived. R12 starts at a finding of R4, walks to the owner, across `SAME_AS` or `MAY_BE_SAME` to one `Owner` node, and on to a `FUNDS` link at another airport.
- The ownership path against the money path from one owner to one runway, in one statement.
- A graph type that refuses a money link from the wrong kind of node.

## What was found out about Relate 1.3.0

- A graph type keeps one pair of ends per link type: a second pair for the same type is refused ("duplicate identifying label"). A link type can be declared with one end open, which is how `ABOUT`, `BECAUSE_OF` and `FROM_FILE` are enforced at one end.
- `ALTER CURRENT GRAPH TYPE ADD` keeps the uniqueness constraints. The graph type is applied before the load, so the load itself is checked.
- The graph type checks the two ends of a link, not its evidence. On a writable copy a `FUNDS` link with no sentence is accepted; `ledger check` reports it and the next derivation removes it. The store that ships is opened read-only. See [agent/README.md](agent/README.md).
- A `.rl` file never shrinks. Its size is set by the largest write batch and by the snapshot shard size (`RELATE_SHARD_TARGET_BYTES`, default 256 MiB). This graph is 16.7 MB with 1 MiB shards and 28.4 MB with the default shard size; a copy made with `relate clone` is 14.3 MB.
- One writer shuts out every reader ("storage locked"), and a read-only MCP server shuts out a writer. The commands say so in plain words.
- Full-text search rejects quotes, brackets and the like, so typed text is cleaned first.
- The browser build cannot open a `.rl` file. The page loads rows exported from the file.
- A list property can be empty, and `any(x IN [] WHERE ...)` is false on both engines: rule V1 relies on it for a sentence with no verb word.
- The store is not byte for byte the same after two builds from the same sources. The counts and the findings are.
