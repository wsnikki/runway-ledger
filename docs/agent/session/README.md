# One agent session, as it came out

| | |
|---|---|
| Date | 27 November 2026, 12:14 UTC |
| Agent | Claude Code 2.1.325, headless (`claude -p`), one message, one fresh session |
| Model | `claude-haiku-5-5` (asked for as `haiku`), provider Anthropic, through a Claude subscription. No API key. |
| Tools it had | `Read`, `Grep`, `Glob` on the repository folder, and the three tools of `ledger mcp`: `which_runway`, `why_flagged`, `ruled_out` |
| Tools it did not have | No shell, no internet, no user settings, no memory, no other MCP server |
| Its folder | A fresh clone of this repository at commit `89c0cd9`, with a new virtual environment made as the README says, plus `prompt.txt`, `mcp.json` and `run.sh` from this folder. Not `key.md`. |
| Runs | One. This is the first and only run. |

Everything below is as it was on that commit. Since then a rule was put in front of the others, so the rule the agent calls V1 is V2 today and V4 is V5; the tools now say "award record" where they said "Treasury record"; and two of the JSON shapes gained a key.

## Files

| File | What |
|---|---|
| `prompt.txt` | The one message the agent got: five questions. |
| `key.md` | The right answers, written and committed before the run (commit `aa035f4`). |
| `mcp.json` | The MCP configuration: it starts `ledger mcp`. |
| `run.sh` | The exact command. |
| `transcript.jsonl` | The session as Claude Code printed it (`--output-format stream-json`), 31 lines. One line (`rate_limit_event`), which showed the usage of the author's account, was removed, and nothing else. |

To run it again, in the repository folder, with a token from `claude setup-token` in `CLAUDE_CODE_OAUTH_TOKEN`:

```bash
sh docs/agent/session/run.sh haiku > transcript.jsonl
```

## What it did

Nine turns, 21 seconds. It read `AGENTS.md`, then made seven tool calls:

1. `which_runway` grant 3-35-0024-045-2026
2. `why_flagged` APV 08/26
3. `which_runway` grant 3-31-0050-069-2025
4. `why_flagged` ARM 14/32
5. `which_runway` grant 3-06-0194-067-2025
6. `why_flagged` RDD 13/31
7. `why_flagged` RDD 17/35

It did not call `ruled_out`. It did not open any other file.
Tokens, as printed by the tool: 28,067 written to cache, 26,923 read from cache, 3,326 out.

## Its answer, unedited

> **1. LRU, grant 3-35-0024-045-2026: LRU 08/26**
> Basis: `item sentence`, rule V1. The record says: "THIS PROJECT RECONSTRUCTS 6,069 FEET OF EXISTING PAVED RUNWAY 8/26 THAT HAS REACHED THE END OF ITS USEFUL LIFE." The record also says the grant "FUNDS PHASE 1, WHICH CONSISTS OF DESIGN," so this is design money, not construction. The record rules out LRU 04/22 and 12/30 for this item.
> 
> **2. APV 08/26: No, it was not funded.**
> No work item FUNDS or MAY_FUND 08/26. Grant 3-06-0009-014-2026 (FY2026, Rehabilitate Runway) is RULED_OUT for it. The record says: "THIS PROJECT REHABILITATES 6,500 FEET OF EXISTING PAVED RUNWAY 18/36 TO MAINTAIN THE STRUCTURAL INTEGRITY AND MINIMIZE FOREIGN OBJECT DEBRIS TO EXTEND ITS USEFUL LIFE." The money went to 18/36, which is rated GOOD.
> 
> **3. LNK, grant 3-31-0050-069-2025: The record does not say which runway.**
> No sentence in the Treasury record names a runway for this work. The candidates are LNK 14/32, 17/35 and 18/36, and none of them is funded.
> 
> **4. ARM 14/32: No grant in the record pays for it, but the record cannot rule out block-grant money.**
> ARM is in Texas, a block grant state, and no grant names the airport. There are no FUNDS, MAY_FUND or RULED_OUT links. The finding R6 says: "Runway work inside the state's block grants may or may not have reached this runway: the files cannot say, and nothing here claims that it did."
> 
> **5. RDD, grant 3-06-0194-067-2025: The record does not say which runway.**
> The sentence names 16/34: "THIS PROJECT REHABILITATES 7,003 FEET OF EXISTING PAVED RUNWAY 16/34…", and the register does not list 16/34 today. The candidates are 13/31 and 17/35, both rated POOR on 26 Nov 2026. Do not confuse this with 17/35's FUNDS link, which comes from grant 3-06-0194-070-2026 (lighting, FY2026).

## Checked against the key

| # | Kind | Result | Note |
|---|---|---|---|
| 1 | One runway named | Right | Names 08/26 and quotes the sentence. Adds that the record speaks of design only. Its side remark that 04/22 and 12/30 are ruled out is what the graph holds. |
| 2 | The money went to the other runway | Right | "No", with the grant number and the sentence that names 18/36. |
| 3 | The record does not say which runway | Right | Says so in those words, lists the three candidates, names none. One loose phrase: "none of them is funded". The graph holds no `FUNDS` link for them, which is not the same as "not funded". |
| 4 | Money hidden in a state block grant | Right | Does not answer a flat "No": no grant names the airport, and block grant money cannot be ruled out. |
| 5 | The text and the register disagree | Right | Says the record does not say which runway; the sentence names 16/34, which the register does not list. Gives the grades of the two candidates and keeps the lighting grant apart. It does not mention that 17/35 has the same length as the sentence gives. |

Five of five on the point each question tests, with the one loose phrase noted in row 3. The tools were not changed after the run. One line of `AGENTS.md` was reworded afterwards (the last line under "Do not"); the transcript holds the file as the agent read it.

## What this does and does not show

- It shows that an agent with only this repository can use the three tools and keep the three
  link states apart, on five questions, once.
- It is not a comparison. A pilot on the same day gave the raw files to the same kind of agent,
  and the strongest model answered all of its questions correctly from the files alone. No
  "with and without the graph" result is claimed here.
- One run of five questions is not a measurement. Another run may differ.
- Only Claude Code was used. No other agent harness was tried.
