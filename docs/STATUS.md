# Status

Dated **27 November 2026**. Every number here was printed by `ledger build`, `ledger check` or `ledger stats` on that day. Run them to see the numbers of today.

## What works

| Part | State | How it was checked |
|---|---|---|
| `ledger build` | Works | Downloads four FAA airport cycles and three grant years, writes `runway-ledger.rl`. 44 seconds with downloads, 29 seconds without. |
| `ledger check` | Works | Six rules, 655 findings, each linked `ABOUT`, `BREAKS` and `BECAUSE_OF`. Can run again without doubling findings. |
| `ledger why <airport> <runway>` | Works | Tried on LRU 08/26, K68 01/19, 4U6 12/30, 48X 07/25. Accepts an ICAO code and one runway end. |
| `ledger ask [n]` | Machinery works | Tested with four invented questions in `tests/fixtures`. With the real, empty questions file it prints "No questions yet" and exits with 0. |
| `ledger picture` | Works | Writes a static SVG. Two are in `docs/pictures`. |
| `ledger stats`, `ledger flagged` | Work | |
| Agent mode | Works with a scripted client | `ledger agent-check` against `relate serve --mcp stdio --database ./runway-ledger.rl --read-only`, Relate tool 1.3.0: the read answered 375, the write was refused. |
| Tests | 67 pass | `python -m pytest`, about 3 seconds. |
| Clean-machine run | Passed | A fresh clone in a temporary folder, a fresh virtual environment, the README steps as written: install, first result, tests, `ledger build`, `ledger check`, `ledger why`, tests again. Done with Python 3.9.6, and install, tests, `why` and `check` again with Python 3.12.13. macOS 26.5 on Apple silicon. |

## The numbers

Store: `runway-ledger.rl`, 27.0 MB, 171,579 nodes, 555,995 links. Built with `relate-db` 1.3.0.

**Data cycles loaded**

| Cycle | Airports | Runways |
|---|---|---|
| 2024-10-31 | 20,132 | 24,002 |
| 2025-11-27 | 19,745 | 23,603 |
| 2026-10-29 | 19,434 | 23,195 |
| 2026-11-26 (latest) | 19,451 | 23,215 |

Across the four cycles: 20,841 airports, 24,923 runways, 94,015 condition readings.

**The check on the real data.** Three numbers were measured straight from the FAA CSV files of the 26 Nov 2026 cycle before the graph existed. The graph gives the same three. There is no difference to explain.

| Fact, cycle of 26 Nov 2026 | Measured from the CSV files | From the graph |
|---|---|---|
| Runways listed | 23,215 | 23,215 |
| At public-use facilities | 7,480 | 7,480 |
| Of those, last reported POOR or FAILED | 375 | 375 |

Of the 7,480, 6,883 carry a grade. Of the 375, 232 are paved runways; the rest are 139 unpaved runways, 3 helipads and 1 water lane. A test (`tests/test_real_data.py`) holds the three numbers.

**Grants**

| Fiscal year | Grants | Joined to an airport | Total |
|---|---|---|---|
| 2024 | 2,736 | 2,568 | $6,789,007,482 |
| 2025 | 3,707 | 3,321 | $9,044,165,010 |
| 2026 | 3,717 | 3,361 | $8,521,658,894 |
| All | 10,160 | 9,250 (91.0%) | |

- 11 grants joined through an airport code that has since changed. The airport key (`SITE_NO` plus `SITE_TYPE_CODE`) stays the same when the code changes.
- 910 grants are not joined: 898 carry a state-wide or state block grant code, 8 are for new airports not yet in the airport file, 4 are area-wide planning grants. These cannot be joined to one airport by any code, so they stay as grants with no airport.
- 15,401 work items. 14,980 (97.3%) start with a known verb. 26 work types, 179 asset types.

**Money to runways**

| Fact | Count |
|---|---|
| Work items that name a runway asset | 3,074 |
| Of those, on the runway surface | 1,766 |
| Of those 3,074, that give a runway number | 0 |
| `FUNDS`: the airport has exactly one runway | 1,278 work items, 1,278 links |
| `MAY_FUND`: the airport has several runways | 1,417 work items, 3,319 links |
| No link: the grant is not joined to an airport | 379 work items |

For fiscal year 2026 alone: 792 grants name runway work; 328 of them hold a `FUNDS` link, 376 a `MAY_FUND` link, 88 are not joined to an airport. An earlier count from the raw files gave 324 at one-runway airports; how it was counted was not recorded. Two counts can be repeated from the graph. Counting every listed surface, helipads and water lanes included, 319 of the grants are at an airport with exactly one. Not counting helipads and water lanes as runways, which is the rule used for `FUNDS`, gives 328.

**Findings**

| Rule | Findings |
|---|---|
| R1 poor-no-surface-work | 203 |
| R2 poor-maybe-funded | 21 |
| R3 funded-still-poor | 3 |
| R4 grade-fell | 323 (149 at 2025-11-27, 168 at 2026-10-29, 6 at 2026-11-26) |
| R5 runway-vanished | 93 (51 of them name a likely new runway number) |
| R6 owner-two-or-more | 12 |
| All | 655 |

The 232 paved public-use runways last reported POOR or FAILED split three ways: 203 with no runway surface work funded (R1), 21 where the money only may have reached them (R2), 8 where runway surface work funds them for certain.

## What was found out about earlier cycles

- The FAA index lists a full archive of each cycle back to 31 October 2024 (`28DaySubscription_Effective_YYYY-MM-DD.zip`, about 250 MB each). Two were opened by range requests (2026-10-29 and 2024-10-31). Each holds `CSV_Data/<date>_CSV.zip`, stored without compression, and inside it the same `APT_BASE.csv`, `APT_RWY.csv` and `APT_CON.csv`. For 2026-10-29 the three files are byte for byte the same as in the small airport file.
- The small airport file (`extra/<date>_APT_CSV.zip`, about 8.5 MB) also exists for earlier cycles, though the index does not link it. It answered for every cycle tried, back to 3 October 2024. The build uses it first.
- A plain `HEAD` request to these addresses returns error 503. A normal download works.
- No download failed on 27 November 2026.

## What is not done, and what was not tested

**The author's own part, not started.** Nothing in the code fills these in.

- The twelve competency questions: 0 written. `questions/questions.yaml` is empty.
- The one-line definition of each class: 0 of 12 written. `ledger check` lists all twelve as "no definition yet".

**Not done**

- No demo video, no public repository, no contest entry yet.
- No licence file for the code.
- Only 4 of about 28 downloadable cycles are loaded. Loading all of them was not tried; the store would grow with each cycle.
- Grants before fiscal year 2024 are not loaded.
- No interactive web page. The picture is one static SVG per runway.
- No passenger numbers and no world-wide airport identifiers. The data is the FAA airport set and the FAA grants only.
- Sponsor names are matched by spelling only. For 3,973 of the 9,250 joined grants the body that received the grant and the owner on the FAA record are the same `Sponsor` node; for the rest they are two nodes that meet at the airport.
- Rule R6 uses "two or more". The first idea was "three or more", and no owner on the FAA record has three such runways.

**Not tested**

- Agent mode with a model-driven agent. Only a scripted MCP client was used.
- Linux and Windows. Only macOS on Apple silicon was used.
- The automatic switch to the full archive inside `ledger build`. The function that reads the full archive was run by hand for one cycle and gave the same files; no real download failure happened to trigger it.
- A build while the FAA site is down.
- Whether the answers of the future questions match the FAA files. That check by hand is the author's.

## Known limits of the data and the model

See "Limits" in the README. The short list: condition is last reported, never checked; United States only; `FUNDS` is certain only as far as "one runway in the latest cycle" goes; a renumbered runway loses its history; a finding is a reason to look, not a verdict.
