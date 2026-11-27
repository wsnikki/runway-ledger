# How Runway Ledger uses Relate, in full

The short version is in the [README](../README.md#how-it-uses-relate). This page gives the whole model and one file and line for every capability. A test ([tests/test_docs.py](../tests/test_docs.py)) fails when a line cited here moves.

Every count was printed by `ledger stats` on 27 November 2026. The same output is in [samples/stats.txt](samples/stats.txt).

## The model

178,180 nodes and 417,325 links. 18 node labels, 29 link types.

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
| `Class` | One class of the small ontology. It holds the author's definition | 17 |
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

## What the load writes, and what the graph derives

The load writes only what the sources say: airports, runways, readings, grants, work items, records, and each sentence that names a runway (`Mention`) with a `NAMES` link to that runway. It also writes `MAY_FUND`, one link from a runway work item to each runway its airport has. That link is never edited.

Every judgement is made afterwards, inside the graph, by Cypher that the graph itself holds on its `Rule` nodes: the `FUNDS` and `RULED_OUT` links, the `Owner` nodes, and every `Finding`. One function deletes all of them and derives them again on any open connection ([ledger/derive.py:53](../ledger/derive.py)). The same function runs on the file, on a memory engine in Python, and, as the same Cypher, in the browser build.

So a verdict stays tied to its evidence. Delete one quoted sentence, derive again, and the runway it ruled out is a candidate again ([tests/test_rules.py:87](../tests/test_rules.py)).

The ontology lives in the same graph as the data. Each `Class` node holds a definition. The links the data may hold are listed in [ontology/classes.yaml](../ontology/classes.yaml), and the build turns that list into a Relate graph type, so the engine itself refuses a link between the wrong kinds of node.

## Capabilities used, each with its file and line

- The embedded engine, through the Python package `relate-db` 1.3.0. No server. [ledger/graph.py:54](../ledger/graph.py)
- A single-file store (`.rl`). Every command except `build` opens it read-only and leaves the file as it was. Test: [tests/test_commands.py:319](../tests/test_commands.py)
- A graph type that the engine enforces, added with `ALTER CURRENT GRAPH TYPE ADD`. [ledger/graph.py:137](../ledger/graph.py). A wrong link is refused: [tests/test_graph.py:68](../tests/test_graph.py). Relate 1.3.0 keeps one pair of ends per link type, so 26 link types are checked at both ends and 3 (`ABOUT`, `BECAUSE_OF`, `FROM_FILE`) at the end their pairs share; `ledger check` verifies the other end.
- Uniqueness constraints on every key, and range indexes. [ledger/graph.py:89](../ledger/graph.py), [ledger/graph.py:91](../ledger/graph.py)
- Two full-text indexes, on airports and on owners ([ledger/graph.py:94](../ledger/graph.py), [ledger/graph.py:97](../ledger/graph.py)), read with the `SEARCH` clause in the same statement as a graph walk when you mistype an airport code ([ledger/why.py:30](../ledger/why.py), [ledger/why.py:37](../ledger/why.py)). Typed text is cleaned of the characters the analyzer rejects ([ledger/why.py:189](../ledger/why.py)).
- A quantified path with an upper bound, for the reading history of a runway as one walk. [ledger/why.py:63](../ledger/why.py)
- `SHORTEST 2 GROUPS`, which separates the ownership path from the money path of a runway in one statement, and `ALL SHORTEST` for the certain money paths. Neither can pass through a candidate. [ledger/why.py:121](../ledger/why.py), [ledger/why.py:127](../ledger/why.py)
- Cypher stored in the graph and run from it: `MERGE` with `ON CREATE`, `FOREACH`, `EXISTS` and `CALL` subqueries, pattern comprehensions, `reduce`, date and duration arithmetic. [ontology/rules.yaml:116](../ontology/rules.yaml), [ontology/rules.yaml:265](../ontology/rules.yaml), [ontology/rules.yaml:346](../ontology/rules.yaml), [ontology/rules.yaml:450](../ontology/rules.yaml)
- Batch loads with `UNWIND`, a checkpoint after each batch, and 1 MiB snapshot shards (`RELATE_SHARD_TARGET_BYTES`), which keep the file at 15 MB where the default shard size gave 28 MB. [ledger/graph.py:74](../ledger/graph.py), [ledger/graph.py:52](../ledger/graph.py)
- Paths returned as values. `ledger why --full` prints them as plain lines. [ledger/why.py:174](../ledger/why.py)
- Memory mode in Python: `ledger export-web` loads the page's slice into a memory engine, derives, and compares every finding with the file before it writes anything. [ledger/export_web.py:447](../ledger/export_web.py)
- The browser build, `@relate/relate-wasm` 1.3.0, in a worker, in memory. It loads the slice, runs the 17 rules, and derives again when a sentence is removed. [docs/demo/worker.js:92](demo/worker.js)
- The MCP server of the Relate command-line tool, read-only, for free Cypher from an agent. [ledger/agent.py:32](../ledger/agent.py)

Not used, on purpose: a vector index (the work text is a few hundred fixed phrases), a point index, and the preview `db.ontology` procedures.

## Which queries need a graph, and which do not

Do not: the counts, the search, the list of flagged runways, and rules R1 to R6 taken alone, which are joins and anti-joins. The reading history is three hops over four cycles.

Do:

- The verdict as a link derived from evidence nodes, and taken back when the evidence goes.
- The walk from a finding to its proof: `BECAUSE_OF` to readings, grants, work items and sentences, then on to the record and the source file. The number of pieces and the depth differ from finding to finding.
- Rules that read what other rules derived. R12 starts at a finding of R4, walks to the owner, across `SAME_AS` or `MAY_BE_SAME` to one `Owner` node, and on to a `FUNDS` link at another airport.
- The ownership path against the money path from one owner to one runway, in one statement.
- A graph type that refuses a money link from the wrong kind of node.

## What was found out about Relate 1.3.0

- A graph type keeps one pair of ends per link type: a second pair for the same type is refused ("duplicate identifying label"). A link type can be declared with one end open, which is how `ABOUT`, `BECAUSE_OF` and `FROM_FILE` are enforced at one end.
- `ALTER CURRENT GRAPH TYPE ADD` keeps the uniqueness constraints. The graph type is applied before the load, so the load itself is checked.
- The graph type checks the two ends of a link, not its evidence. On a writable copy a `FUNDS` link with no sentence is accepted; `ledger check` reports it and the next derivation removes it. The store that ships is opened read-only. See [agent/README.md](agent/README.md).
- A `.rl` file never shrinks. Its size is set by the largest write batch and by the snapshot shard size (`RELATE_SHARD_TARGET_BYTES`, default 256 MiB). The same graph written with the default shard size is 28.3 MB; a copy made with `relate clone` is 14.2 MB.
- One writer shuts out every reader ("storage locked"), and a read-only MCP server shuts out a writer. The commands say so in plain words.
- Full-text search rejects quotes, brackets and the like, so typed text is cleaned first.
- The browser build cannot open a `.rl` file. The page loads rows exported from the file.
- The store is not byte for byte the same after two builds from the same sources. The counts and the findings are.
