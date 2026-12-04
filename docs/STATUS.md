# Status

Dated **27 November 2026**. Every number here was printed by a command on that day, on macOS 26.5 on Apple silicon with Python 3.9.6. Run `ledger stats` and `ledger check` to see the numbers of today. The whole output of `ledger stats --full` is in [samples/stats-full.txt](samples/stats-full.txt).

## What works

| Part | How it was checked |
|---|---|
| `ledger build` | Reads four FAA airport cycles and three grant years, reads the award records from the committed copy, derives every verdict and finding, writes `runway-ledger.rl`. 36 seconds with the FAA files already on disk. It is the only command that writes. |
| The match in the graph | Rule V1 decides which sentence belongs to which work item. Before the change Python made that match; the rule made the same 3,245 links and the same 2,906 `FUNDS` links on the full data. |
| `ledger check` | Runs each of the twelve finding rules again and compares with the store, checks seven conditions on the verdicts and their evidence, reports on the graph type. About 7 seconds. It ends with "Check passed." |
| `ledger why`, `flagged`, `brief`, `evidence`, `stats`, `ask`, `picture` | All read-only. Eight sample outputs are in [samples/](samples/), and a test compares them with what the commands print. |
| The live page, `docs/demo/` | Relate's browser build loads the slice, derives, removes a sentence and puts it back, and draws the path of one owner. Tested headless in the Chromium, WebKit and Firefox builds of Playwright at 1280 by 720, with no console error or warning; in Chromium and WebKit also at 1366 by 768 and 390 by 844, where the quoted sentence and its button are on the first screen and nothing scrolls sideways. Ready in 2.4 seconds in Chromium, 2.1 in WebKit, 12.0 in Firefox. |
| Parity of the page and the file | "Parity: 12 finding rules (679 findings), 6 verdict rules and 85 page queries on 5 runways and 1 owner give the same rows on runway-ledger.rl (relate-db 1.3.0) and on @relate/relate-wasm 1.3.0 loaded from data.json; one sentence removed and put back gives the same links and findings on both. 105 comparisons, 0 different." Printed by `python -m tests.test_web_parity`, which needs Node. |
| `ledger mcp` | Three read-only tools over MCP. Tested with a scripted client and a host that starts it as a process. One session with a model-driven agent, made before the rules were renumbered, is in [agent/session/](agent/session/): one run, five questions, five right. |
| Agent measure | [agent/measure/](agent/measure/), 28 Nov: Claude Code with `claude-haiku-5-5`, seven questions, key from the raw files committed first. Three runs with only the raw files: 20 of 21 right, 1 unsupported claim, 96 tool calls, 226 seconds. Three runs with only `ledger mcp`: 21 of 21 right, 2 unsupported claims, 31 tool calls, 76 seconds. Too small a gap to claim better accuracy; the clear gain is calls, time and tokens. |
| Agent measure 2 | [agent/measure-2/](agent/measure-2/), 2 Dec: the same harness and model, ten harder questions (joins across files, four cycles, money per runway, ruled-out links), key committed first. Raw files: 23 of 30 right, 6 unsupported claims, 100 tool calls, 403 seconds; one run stopped after three questions, and the raw-files runs were right on all 23 they answered. `ledger mcp`: 30 of 30 right, 5 unsupported claims, 42 tool calls, 160 seconds. No clear accuracy gap; the clear gain is again calls, time and tokens. |
| Tests | 395 pass and 13 are skipped: `python -m pytest`. The 13 need Playwright, which is not a dependency; with it they pass. |

## The numbers

Store: `runway-ledger.rl`, 16.7 MB, 178,178 nodes, 417,294 links, built with `relate-db` 1.3.0. Latest FAA cycle: 26 November 2026. Grants: fiscal years 2024 to 2026. 97,016 of the nodes are private-use airfields with their runways and readings, which no rule reads; the working set is 81,162 nodes.

| Fact | Count |
|---|---|
| Runways listed in the latest cycle (the FAA file also counts helipads and water lanes) | 23,215 |
| At public-use facilities | 7,480 |
| Of those, last reported POOR or FAILED | 375 |
| Of those, paved runways | 232 |
| Grants loaded | 10,160, of which 9,250 joined to one airport |
| Grant lines that pay for runway work | 3,074, in 2,206 grants |
| Of those, the FAA grant file names the runway | 0 |
| Of those, a sentence of the award record names a runway | 2,721 (88.5%) |
| At airports with several runways: resolved by the text | 1,345 of 1,417 (94.9%) |
| At airports with one runway: the text names that runway, where both sources speak | 1,229 of 1,254 (98.0%) |
| Links from a work item to its sentence, made by rule V1 | 3,245: 3,160 `item sentence`, 85 `grant text` |
| Links from a work item to a runway | `MAY_FUND` 4,597, `FUNDS` 2,906, `RULED_OUT` 1,542 |
| Findings | 679, about 626 different runways, airports and owners |

The 232 split with no overlap: R1 6, R2 17, R3 7, R4 45, R5 102, R6 33, and 22 left out (7 at a closed airport, 3 military, 12 closed by an FAA remark). Every rule with its count is in [rules.md](rules.md).

The live page holds a slice: 558 airports, 9,811 nodes and 23,571 links loaded, 10,619 nodes and 28,488 links after deriving.

## Checked against something outside the graph

- Three numbers were measured straight from the FAA CSV files of the 26 November 2026 cycle before the graph existed: 23,215 runways, 7,480 at public-use facilities, 375 of those last reported POOR or FAILED. The graph gives the same three, and a test holds them.
- The FAA reports that 97.7 percent of runways at airports in the national plan were rated excellent, good or fair in fiscal year 2023. The graph gives 97.3 percent for the latest cycle: 4,188 of 4,306 graded paved runways.
- Read by hand: all 6 findings of rule R1 with their sentences; 30 resolved work items drawn at random, of which 28 rest on the item's own sentence and name the right runway and 2 rest on `grant text` ([rules.md](rules.md) lists the reading).
- The example runway P10 04/22 was read in the raw FAA files (one runway, 4,200 feet, POOR; two grants "Reconstruct Runway"), and its two award records were fetched again from USAspending.gov: the same text as the committed copy, which names runway 4/22 and construction. Four of the six records looked up for the Vermont and Florence examples came back with the same text; the other two (the runway extensions at FSO and MVL) have no record there, as in the committed copy.

## What is not tested

- Windows. On 28 November 2026 the workflow in `.github/workflows/tests.yml` passed on GitHub's runners: Ubuntu with Python 3.10 and 3.12, macOS with Python 3.9 and 3.12 (install as the README says, `ledger why`, `ledger check`, the tests, and no file of the repository changed). Ubuntu's current image has no Python 3.9, so 3.9 is tested on macOS only.
- The live page in a retail Safari, Firefox, Chrome or Edge, on a real phone, or served from GitHub Pages. Why Firefox takes five times as long to load and derive was not found out.
- The agent measures with any other model or harness, or with more than three runs per arm. The questions of the first measure were chosen by the author; those of the second were drafted by an AI assistant and not reviewed by her.
- `ledger build` with the downloads, `--refresh-awards`, and `ledger agent-check`, after the changes of this day.
- A newer `relate-db` than 1.3.0 is not supported; the pin stays. Checked on 2 December 2026 from a fresh clone: with `relate-db` 1.5.0 and the Relate tool 1.5.0, `ledger check` passes, the README's query and `ledger agent-check` work on the committed store, and 387 of the 388 tests pass; the one difference is the order of two runway numbers in the text of one finding (LWT 03/21).
- No full audit of the 2,857 `FUNDS` links by text was done.

## The author's own part

Questions 1 and 2 were written by the author in her own words. Questions 3 to 12 and all 17 class definitions were drafted by an AI assistant in her voice, then reviewed and approved by the author. `ledger ask` runs all 12, and all 12 have an expected answer that matches: questions 6, 9, 10 and 11 checked against the committed sample outputs; questions 1 to 5, 7, 8 and 12 checked by the author against the raw FAA files and award texts on 4 Dec 2026 (for 3 and 5 a recount from the raw files leaves out the state block grants, so it differs; the expected answer is the ledger's). A test holds the 12. `ledger check` shows 17 of 17 definitions.

## Limits

See [limits.md](limits.md). In short: condition is last reported, never checked; POOR is a grade, and the FAA itself says such a runway is still safe for flight operations; United States only; three fiscal years of grants; a `FUNDS` link is not a finished repair; a finding is a reason to look, not a verdict.
