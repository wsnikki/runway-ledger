# Status

Dated **27 November 2026**. Every number here was printed by a command on that day, on macOS 26.5 on Apple silicon. Run `ledger stats` and `ledger check` to see the numbers of today. The whole output of `ledger stats` is in [samples/stats.txt](samples/stats.txt).

## What works

| Part | How it was checked |
|---|---|
| `ledger build` | Downloads four FAA airport cycles and three grant years, reads the Treasury records from the committed copy, derives every verdict and finding, writes `runway-ledger.rl`. 51 seconds in a fresh clone, with the downloads; the counts and the findings came out the same. With `--refresh-awards` it fetched every Treasury record again in 164 seconds, and none had changed. It is the only command that writes. |
| `ledger check` | Runs each of the twelve finding rules again and compares with the store, checks six conditions on the verdicts and their evidence, reports on the graph type. About 7 seconds. It ends with "Check passed." |
| `ledger why`, `flagged`, `evidence`, `stats`, `picture` | All read-only. `why`, `flagged`, `stats` and `check` take `--format json`. Four sample outputs are in [samples/](samples/), and a test compares them with what the commands print. |
| The live page, `docs/demo/` | Relate's browser build loads the slice, derives, removes a sentence and puts it back. Tested headless in the Chromium, WebKit and Firefox builds of Playwright, with no console error or warning. The page was ready in 1.8 seconds in Chromium and in WebKit, and in 11.3 seconds in Firefox. |
| Parity of the page and the file | "Parity: 12 finding rules (682 findings), 5 verdict rules and 57 page queries on 5 runways give the same rows on runway-ledger.rl (relate-db 1.3.0) and on @relate/relate-wasm 1.3.0 loaded from data.json; one sentence removed and put back gives the same links and findings on both. 76 comparisons, 0 different." Printed by `python -m tests.test_web_parity`, which needs Node. |
| `ledger mcp` | Three read-only tools over MCP. Tested with a scripted client and a host that starts it as a process. One session with a model-driven agent is published in [agent/session/](agent/session/): one run, five questions, five right. |
| The Relate tool's MCP server | `ledger agent-check` with the Relate tool 1.3.0: the read answered 375, the write was refused. Scripted client only. |
| Tests | 337 pass and 3 are skipped, in about 40 seconds: `python -m pytest`. The 3 need Playwright, which is not a dependency; with it they pass. |
| A fresh clone | A clone into a temporary folder, a new virtual environment, every command of the README as written, once with Python 3.9.6 and once with Python 3.12.13. `git status` stayed clean after every command. `ledger build` is the exception: it writes the store, and `ledger export-web` after it writes the page's data again. |

## The numbers

Store: `runway-ledger.rl`, 15.2 MB, 178,180 nodes, 417,325 links, built with `relate-db` 1.3.0. Latest FAA cycle: 26 November 2026. Grants: fiscal years 2024 to 2026.

| Fact | Count |
|---|---|
| Runways listed in the latest cycle (the FAA file also counts helipads and water lanes) | 23,215 |
| At public-use facilities | 7,480 |
| Of those, last reported POOR or FAILED | 375 |
| Of those, paved runways | 232 |
| Grants loaded | 10,160, of which 9,250 joined to one airport |
| Grant lines that pay for runway work | 3,074, in 2,206 grants |
| Of those, the FAA grant file names the runway | 0 |
| Of those, a sentence of the Treasury record names a runway | 2,721 (88.5%) |
| At airports with several runways: resolved by the text | 1,345 of 1,417 (94.9%) |
| At airports with one runway: the text names that runway, where both sources speak | 1,229 of 1,254 (98.0%) |
| Links from a work item to a runway | `MAY_FUND` 4,597, `FUNDS` 2,906, `RULED_OUT` 1,546 |
| Findings | 682, about 628 different runways, airports and owners |

The 232 split with no overlap: R1 7, R2 17, R3 6, R4 45, R5 102, R6 33, and 22 left out (7 at a closed airport, 3 military, 12 closed by an FAA remark). Every rule with its count is in [rules.md](rules.md).

The live page holds a slice: 560 airports, 9,845 nodes and 24,120 links loaded, 10,657 nodes and 28,618 links after deriving.

## Checked against something outside the graph

- Three numbers were measured straight from the FAA CSV files of the 26 November 2026 cycle before the graph existed: 23,215 runways, 7,480 at public-use facilities, 375 of those last reported POOR or FAILED. The graph gives the same three, and a test holds them.
- The FAA reports that 97.7 percent of runways at airports in the national plan were rated excellent, good or fair in fiscal year 2023. The graph gives 97.3 percent for the latest cycle: 4,188 of 4,306 graded paved runways.
- Read by hand: all 7 findings of rule R1 with their sentences; 30 resolved work items picked at random, 30 right; 30 `SAME_AS` owner pairs picked at random, 30 the same body.

## What is not tested

- Linux and Windows. Only macOS on Apple silicon was used. The workflow in `.github/workflows/tests.yml` runs the README's first commands and the tests on Linux and macOS; it has not run yet.
- The live page in a retail Safari, Firefox, Chrome or Edge, on a phone, or served from GitHub Pages.
- Any agent harness but Claude Code, any model but `claude-haiku-5-5`, more than one run, and the Relate tool's MCP server with a model-driven agent.
- No comparison of an agent with the graph against an agent without it is published. A pilot showed a strong agent answers such questions correctly from the raw files.
- A newer `relate-db` than 1.3.0. The pin stays.
- The switch to the FAA's full archive inside `ledger build`, and a build while a source site is down. No download failed.
- The match of a work item to its sentence, beyond the hand checks above. No full audit of the 2,857 `FUNDS` links by text was done.

## The author's own part

The twelve competency questions and the one-line definition of each class are the author's to write, by hand. Today `questions/questions.yaml` holds 0 questions and `ontology/classes.yaml` 0 of 17 definitions. `ledger ask` says "No questions yet", and `ledger check` lists the classes with no definition.

## Limits

See [limits.md](limits.md). In short: condition is last reported, never checked; POOR is a grade, and the FAA itself says such a runway is still safe for flight operations; United States only; three fiscal years of grants; a `FUNDS` link is not a finished repair; a finding is a reason to look, not a verdict.
