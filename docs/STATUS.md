# Status

Dated **27 November 2026**. Every number here was printed by `ledger build`, `ledger check` or `ledger stats` on that day. Run them to see the numbers of today.

## What works

| Part | State | How it was checked |
|---|---|---|
| `ledger build` | Works | Downloads four FAA airport cycles and three grant years, reads the Treasury records from the committed copy, writes `runway-ledger.rl`. 52 seconds with FAA downloads, 35 seconds without. With `--refresh-awards` it fetches all 2,799 records again from USAspending.gov: 162 seconds, and the records came back the same. It is the only command that writes the store. |
| `ledger check` | Works, read-only | Runs each of the twelve finding rules again and compares the answer with the `Finding` nodes in the store, checks six conditions on the verdicts and their evidence, and reports on the graph type, the links and the class definitions. 6 seconds. The store file has the same checksum before and after. |
| `ledger why <airport> <runway>` | Works | The verdict is the first line. Tried on APV 08/26, K68 01/19, LRU 08/26, F41 16/34, IYK 10/28, RDD 17/35. Accepts an ICAO code and one runway end. `--full` and `--format json` work. With no runway it lists the runways of the airport. A name instead of a code searches airports and owners. |
| `ledger ask [n]` | Machinery works | Tested with four invented questions in `tests/fixtures`. With the real, empty questions file it prints "No questions yet" and exits with 0. |
| `ledger picture` | Works | Writes a static SVG with certain links solid, candidates dashed, ruled-out links grey and crossed, and the quoted sentence. Three are in `docs/pictures`. |
| `ledger stats`, `ledger flagged` | Work | Both read-only, both with `--format json`. |
| Agent mode | Works with a scripted client | `ledger agent-check` against `relate serve --mcp stdio --database ./runway-ledger.rl --read-only`, Relate tool 1.3.0: the read answered 375, the write was refused. |
| Tests | 270 pass | `python -m pytest`, about 10 seconds. They include the retraction test: delete one quoted sentence, derive again, and a runway goes from ruled out back to candidate. |
| Clean-machine run | Passed | A fresh clone in a temporary folder, a fresh virtual environment, the README steps as written: install, first result, `check`, `why`, `flagged`, `stats`, tests, `ledger build`, `ledger build --refresh-awards`. `git status` was clean after every command except `build`. Done with Python 3.9.6; install, tests, `check`, `why` and `build` again with Python 3.12.13. macOS 26.5 on Apple silicon. |

## The numbers

Store: `runway-ledger.rl`, 15.2 MB, 178,180 nodes, 417,325 links. Built with `relate-db` 1.3.0.

The store was 27.0 MB with 555,995 links before. 171,567 of those links were one `IS_A` link per node, which repeated the node's label; they are gone. The file is small because of two settings in `ledger/graph.py`: write batches of 2,000 rows and snapshot shards of 1 MiB. The same graph written with the engine's defaults is 28.6 MB. A copy made with the Relate tool (`relate clone`) is 14.2 MB, so the committed file is within 7 percent of the smallest the engine can make, and no tool is needed to make it.

**Data cycles loaded**

| Cycle | Airports | Runways |
|---|---|---|
| 2024-10-31 | 20,132 | 24,002 |
| 2025-11-27 | 19,745 | 23,603 |
| 2026-10-29 | 19,434 | 23,195 |
| 2026-11-26 (latest) | 19,451 | 23,215 |

Across the four cycles: 20,841 airports, 24,923 runways, 94,015 condition readings.

**The check on the real data.** Three numbers were measured straight from the FAA CSV files of the 26 Nov 2026 cycle before the graph existed. The graph gives the same three. A test (`tests/test_real_data.py`) holds them.

| Fact, cycle of 26 Nov 2026 | Measured from the CSV files | From the graph |
|---|---|---|
| Runways listed | 23,215 | 23,215 |
| At public-use facilities | 7,480 | 7,480 |
| Of those, last reported POOR or FAILED | 375 | 375 |

Of the 7,480, 6,883 carry a grade. Of the 375, 232 are paved runways (8 of them paved in part only); 202 of the 232 carry the inspector's remark.

A second check, against the FAA's own figure. The FAA reports that 97.7 percent of runways at airports in the national plan were rated excellent, good or fair in fiscal year 2023. The graph gives 97.3 percent for the cycle of 26 Nov 2026: 4,188 of 4,306 graded paved runways at national-plan airports. At public-use airports outside the plan the share is 85.5 percent (671 of 785). 3,289 of 5,156 public-use facilities are in the plan.

**Grants**

| Fiscal year | Grants | Joined to an airport | Total |
|---|---|---|---|
| 2024 | 2,736 | 2,568 | $6,789,007,482 |
| 2025 | 3,707 | 3,321 | $9,044,165,010 |
| 2026 | 3,717 | 3,361 | $8,521,658,894 |
| All | 10,160 | 9,250 (91.0%) | |

- 11 grants joined through an airport code that has since changed.
- 910 grants are not joined to one airport: 898 carry a state-wide or state block grant code, 8 are for new airports not yet in the airport file, 4 are area-wide planning grants.
- 825 of the 898 are state block grants, all in the ten block grant states. Each is linked to its state and to nothing else.
- 15,401 work items. 14,980 (97.3%) start with a known verb. 26 work types, 179 asset types.

**Treasury records (USAspending.gov)**

- Asked for 2,799 grants: the 2,206 with a runway work item, and every state block grant. 2,758 have a record; 41 do not.
- 2,787 sentences name a runway by number. 39 of them name a designator the register never listed in the cycles loaded; 32 name a runway that was listed only in an earlier cycle.
- 820 of the 825 state block grants have a record. 96 of those records name one airport by its code, and 53 name the airport and a runway. Per state: Georgia 13 of 40, Illinois 20 of 139, Michigan 6 of 142, Missouri 22 of 71, New Hampshire 2 of 15, North Carolina 2 of 28, Pennsylvania 2 of 79, Tennessee 2 of 37, Texas 15 of 139, Wisconsin 12 of 135.

**Which runway did the money pay for**

| Fact | Count |
|---|---|
| Grant lines (work items) that pay for runway work | 3,074, in 2,206 grants |
| Of those, on the runway surface | 1,766 |
| Of those 3,074, the FAA grant file names the runway | 0 |
| Of those 3,074, a sentence of the Treasury record names a runway | 2,721 (88.5%) |
| Of those 3,074, the sentence names a runway on today's register, so the item `FUNDS` it | 2,629 (85.5%) |
| At airports with several runways | 1,417 work items |
| Resolved by the text | 1,345 (94.9%): 1,338 by the item's own sentence, 7 by the grant text |
| Still open | 72: 26 with no record, 42 where the sentence names a designator the register does not list, 4 where the record gives no number |
| At airports with one runway | 1,278 work items |
| The text names that runway | 1,229 |
| The text names another designator | 25 |
| The text is silent or missing | 24 |
| Agreement where both sources speak | 1,229 of 1,254 (98.0%) |
| In state block grants | 349 work items, 55 where the record names the airport and the runway |
| No link: no single airport, or the airport lists no runway today | 30 |

Links from a work item to a runway: `MAY_FUND` 4,597, `FUNDS` 2,906 (2,787 item sentence, 70 grant text, 49 only runway), `RULED_OUT` 1,546.

**Read by hand**

- 30 work items at airports with several runways, picked at random from the 1,345 resolved ones (seed 27): the runway the graph says the item funds is the runway the sentence names in 30 of 30.
- All 7 findings of rule R1 and the sentences behind them. The first run gave 8. One, Inyokern 10/28, rested on a sentence that gives 13,500 feet of work on a runway that is 7,100 feet long. The verdict rule now rules nothing out on such a sentence, and that runway is filed as "still unknown".
- 30 `SAME_AS` owner pairs, picked at random from 476: the same body in 30 of 30.
- Apple Valley 08/26, the example at the top of the README, against the public record page.

**Rules**

| Verdict rule | Links |
|---|---|
| V1 funds-by-item-sentence | 2,787 |
| V2 funds-by-grant-text | 70 |
| V3 funds-only-runway | 49 |
| V4 ruled-out-by-item-sentence | 1,546 |
| V5 one-owner-two-spellings | 2,028 (1,002 `Owner` nodes; 465 `SAME_AS` by matching words, 545 `MAY_BE_SAME`, 1,018 anchors) |

| Finding rule | Findings |
|---|---|
| R1 money-went-to-another-runway | 7: APV 08/26, FLO 01/19, GRN 11/29, LHX 12/30, LWT 03/21, OQU 05/23, SJT 09/27 |
| R2 named-by-the-record | 17 |
| R3 money-still-unknown | 6 |
| R4 eligible-nothing-funded | 45 (17 of them the main or only runway) |
| R5 outside-the-system | 102 |
| R6 hidden-in-state-block-grant | 33 |
| R7 funded-not-yet-better | 2 |
| R8 funded-and-improved | 23 |
| R9 grade-fell | 314 |
| R10 register-changed | 93 |
| R11 text-and-register-disagree | 35 |
| R12 one-owner-two-airports | 5 |
| All | 682, about 628 different runways, airports and owners |

The 232 paved public-use runways last reported POOR or FAILED split with no overlap: R1 7, R2 17, R3 6, R4 45, R5 102, R6 33, and 22 left out of these rules (7 at a closed airport, 3 military, 12 closed by an FAA remark on the runway).

Grade changes between two cycles loaded, at public-use airports: 323 falls, 314 of them with a new inspection date (rule R9 counts only these); 256 rises, 227 of them with a new inspection date.

Owners: of 9,213 grants at an airport with an owner on the FAA record, the recipient is spelled as the owner in 3,973 (43.1%), is another spelling `SAME_AS` the owner in 2,437 (26.5%), and is `MAY_BE_SAME` in 2,803 (30.4%).

## What was found out about the sources

- The FAA index lists a full archive of each cycle back to 31 October 2024 (`28DaySubscription_Effective_YYYY-MM-DD.zip`, about 250 MB each). Two were opened by range requests (2026-10-29 and 2024-10-31). Each holds `CSV_Data/<date>_CSV.zip`, stored without compression, and inside it the same airport CSV files.
- The small airport file (`extra/<date>_APT_CSV.zip`, about 8.5 MB) also exists for earlier cycles, though the index does not link it. The build uses it first. A plain `HEAD` request to these addresses returns error 503. A normal download works. No download failed on 27 November 2026.
- The assistance listing of the grants changed between fiscal years on USAspending.gov. In the records loaded, every fiscal year 2024 and 2025 grant carries 20.106 (1,731 records), and the fiscal year 2026 grants carry 20.116 (513), 20.117 (508) or 20.118 (6). A search by one listing loses whole years, so records are looked up by ID only.
- Some state block grant records do name the airport and the runway (96 and 53 of 820). So a runway can be funded through a block grant and still be found, as Ennis, Texas (F41) 16/34 is.
- The sentences of a record are not in the order of the FAA work items, and a record can give more feet of work than the runway it names is long (9 of 1,444 surface sentences, by more than 15 percent).

**Found out about Relate 1.3.0**

- A graph type keeps one pair of ends per link type: a second pair for the same type is refused ("duplicate identifying label"). A link type can be declared with one end open, which is how `ABOUT`, `BECAUSE_OF` and `FROM_FILE` are enforced at one end.
- `ALTER CURRENT GRAPH TYPE ADD` keeps the uniqueness constraints. The graph type is applied before the load, so the load itself is checked.
- A `.rl` file never shrinks. Its size is set by the largest write batch and by the snapshot shard size (`RELATE_SHARD_TARGET_BYTES`, default 256 MiB).
- One writer shuts out every reader ("storage locked"), and a read-only MCP server shuts out a writer. The commands say so in plain words.
- Full-text search rejects quotes, brackets and the like, so typed text is cleaned first.

## What is not done, and what was not tested

**The author's own part, not started.** Nothing in the code fills these in.

- The twelve competency questions: 0 written. `questions/questions.yaml` is empty.
- The one-line definition of each class: 0 of 17 written. Five classes are new (Owner, Fiscal Year, Award Record, Mention, Source File). `ledger check` lists all seventeen as "no definition yet".

**Not done**

- No demo video, no public repository, no contest entry yet.
- No licence file for the code.
- No interactive web page. The picture is one static SVG per runway.
- The FAA list of nonprimary airport roles and entitlements (a PDF) is not loaded. So "nonprimary" in rule R6 is approximated by "no Part 139 certificate", and no finding shows an airport's role or five-year need.
- Sub-awards of state block grants are not loaded. For 724 of the 820 block grant records the files cannot say which airport the money went to.
- Only 4 of about 28 downloadable cycles are loaded. Grants before fiscal year 2024 are not loaded.
- A runway that was renumbered is not joined to its new number. A grant sentence that names the old number rules nothing out and gives no `FUNDS` link by text; rule R11 flags it.
- No passenger numbers and no measured pavement index. The data is the FAA airport set, the FAA grants and the Treasury records only.
- The store is not byte-for-byte the same after two builds from the same sources. The counts and the findings are.

**Not tested**

- Agent mode with a model-driven agent. Only a scripted MCP client was used.
- Linux and Windows. Only macOS on Apple silicon was used.
- A newer `relate-db` than 1.3.0. The pin stays.
- The automatic switch to the full archive inside `ledger build`. No real download failure happened to trigger it.
- A build while the FAA site or USAspending.gov is down. The award records would then come from the committed copy.
- The sentence matcher beyond the hand checks above. No full audit of the 2,857 `FUNDS` links by text was done.
- Whether the answers of the future questions match the FAA files. That check by hand is the author's.

## Known limits of the data and the model

See "Limits" in the README. The short list: condition is last reported, never checked; POOR is a grade, and the FAA itself says such a runway is still safe for flight operations; United States only; `FUNDS` on the basis `only runway` is an inference; a `FUNDS` link is not a finished repair; `RULED_OUT` is strict; a finding is a reason to look, not a verdict.
