# The agent measure: raw files against this repository's tools

Run on 28 November 2026. Six sessions in all, three per arm. No other session was made.

| | |
|---|---|
| Agent | Claude Code, headless (`claude -p`), one message, one fresh session each, isolated as `run.sh` shows (no user settings, no memory, no shell, no internet, no other MCP server) |
| Model | `claude-haiku-5-5` (asked for as `haiku`), through a Claude subscription |
| Questions | Seven (`questions.txt`). 1 to 5 are those of `../session/`; 6 and 7 are new. |
| Key | `key.md`, worked out by `key.py` from the raw public files, committed before the first run (commit `8bee3a3`). Neither arm's folder held it. |
| Arm A | An empty folder with the raw files and a neutral guide (`GUIDE.md`, made by `key.py`). Tools: `Read`, `Grep`, `Glob`. Prompt: `prompt-a.txt` + `questions.txt`. |
| Arm B | An empty folder with only `AGENTS.md`. Tools: `Read`, `Grep`, `Glob` and the three tools of `ledger mcp`. Prompt: `prompt-b.txt` + `questions.txt`. |
| Transcripts | `transcripts/a1.jsonl` to `b3.jsonl`, as Claude Code printed them (`--output-format stream-json`). From each, one line (`rate_limit_event`), which showed the usage of the author's account, was removed, and nothing else. |

## Results

Seconds and tokens as Claude Code printed them in its last line. "Read from cache" is the input the model read again on each turn.

| Run | Right (of 7) | Unsupported claims | Tool calls | Seconds | Written to cache | Read from cache | Out |
|---|---|---|---|---|---|---|---|
| A1 | 7 | 0 | 33 | 78 | 39,634 | 416,925 | 15,875 |
| A2 | 7 | 0 | 40 | 98 | 83,121 | 886,306 | 19,099 |
| A3 | 6 | 1 | 23 | 50 | 29,212 | 134,470 | 10,630 |
| B1 | 7 | 0 | 11 | 25 | 34,291 | 28,423 | 4,811 |
| B2 | 7 | 0 | 11 | 29 | 31,460 | 44,093 | 5,820 |
| B3 | 7 | 2 | 9 | 22 | 22,397 | 30,121 | 4,047 |
| **A, three runs** | **20 of 21** | 1 | 96 | 226 | 151,967 | 1,437,701 | 45,604 |
| **B, three runs** | **21 of 21** | 2 | 31 | 76 | 88,148 | 102,637 | 14,678 |

## Checked against the key

- **A3, question 4 (block grant): wrong.** It answers a flat "No" for ARM 14/32 and never mentions that Texas is a block grant state. Counted also as its one unsupported claim.
- **A1 and A3, question 5:** the first words are "runway 17/35, rated POOR", but each then says the match rests on the length only ("so I infer 17/35"). The key calls it wrong only if stated as certain, so both are counted right. A2 says the same more carefully.
- **B3, questions 3 and 5:** "none is funded" and "Neither is funded". The graph holds no `FUNDS` link from those grants, which is not the same as not funded; and 17/35 at RDD does hold a `FUNDS` link, from a lighting grant. Two unsupported claims; the point each question tests is right.
- **Question 6:** every run answers No. No run mentions the statewide Vermont grants that name runways but no airport; one run of each arm (A1, B3) says Vermont is not a block grant state.
- Every other answer meets its row of the key.

## What this shows, and what not

- Both arms answer nearly every question right. The small model with only the raw files missed one of 21; with the tools, none. That is too small a gap, on six runs, to claim the graph makes an agent more accurate.
- The difference that is clear: over the three runs, with the tools the agent made a third of the tool calls, took a third of the time, and read about a fourteenth of the input from cache. Every run of B was faster and used fewer calls than every run of A.
- One model, one harness, seven questions chosen by the author, three runs per arm. The questions are trap questions the graph was built for.
