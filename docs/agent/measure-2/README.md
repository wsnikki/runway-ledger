# The second agent measure: ten harder questions, raw files against this repository's tools

Run on 2 December 2026. Six sessions in all, three per arm. No other session was made.

The first measure (`../measure/`) found almost no gap: 20 of 21 right from the raw files, 21 of 21
with the tools. This one asks questions the raw files answer badly: joins across files, the grade
over four cycles of the FAA airport data, money at the level of one runway, and links the
record's own words rule out. The questions and the key were committed before the first run.

| | |
|---|---|
| Agent | Claude Code, headless (`claude -p`), one message, one fresh session each, isolated as `run.sh` shows (no user settings, no memory, no shell, no internet, no other MCP server). The same harness as `../measure/`. |
| Model | `claude-haiku-5-5` (asked for as `haiku`), through a Claude subscription |
| Questions | Ten (`questions.txt`). 8 and 9 are reworded versions of earlier questions. |
| Key | `key.md`, read from the graph and checked against the raw public files by `key.py`, committed before the first run (commit `ee44132`). Neither arm's folder held it. |
| Arm A | An empty folder with the raw files of all four FAA cycles, the grant files with their total amounts, the award records, the block grant list and a neutral guide (`GUIDE.md`, made by `key.py`). Tools: `Read`, `Grep`, `Glob`. Prompt: `prompt-a.txt` + `questions.txt`. |
| Arm B | An empty folder with only `AGENTS.md`. Tools: `Read`, `Grep`, `Glob` and the three tools of `ledger mcp`. Prompt: `prompt-b.txt` + `questions.txt`. |
| Transcripts | `transcripts/a1.jsonl` to `b3.jsonl`, as Claude Code printed them (`--output-format stream-json`). From each, one line (`rate_limit_event`), which showed the usage of the author's account, was removed, and nothing else. |

## Results

Seconds and tokens as Claude Code printed them in its last line. "Read from cache" is the input the model read again on each turn.

| Run | Right (of 10) | Unsupported claims | Tool calls | Seconds | Written to cache | Read from cache | Out |
|---|---|---|---|---|---|---|---|
| A1 | 10 | 2 | 27 | 129 | 64,026 | 432,175 | 28,488 |
| A2 | 3 | 1 | 43 | 152 | 69,373 | 677,841 | 34,366 |
| A3 | 10 | 3 | 30 | 122 | 64,223 | 306,325 | 28,081 |
| B1 | 10 | 1 | 14 | 57 | 62,305 | 83,736 | 11,853 |
| B2 | 10 | 2 | 14 | 45 | 57,873 | 87,296 | 8,560 |
| B3 | 10 | 2 | 14 | 58 | 58,850 | 87,437 | 12,065 |
| **A, three runs** | **23 of 30** | 6 | 100 | 403 | 197,622 | 1,416,341 | 90,935 |
| **B, three runs** | **30 of 30** | 5 | 42 | 160 | 179,028 | 258,469 | 32,478 |

## Checked against the key

Scored by the same rule as `../measure/`: an answer is right when it meets the point its row tests;
a flat statement the key does not support is counted as an unsupported claim.

- **A2 answered questions 1 to 3 and stopped.** Its session ended normally (`end_turn`) with no
  answer to questions 4 to 10. Those seven are counted as not right. Its three answers are right.
- **Question 10 (TYS, the record says "05/23"):** every run says the records name 05/23, not
  05R/23L. A1 and A3 then answer "Yes" and match 05R/23L by its length of 9,000 feet; B2 and B3
  open with "No grant funds it" and then say the record does not say which runway. Each of those
  four flat openings is counted as an unsupported claim, and the point is counted right, as in
  `../measure/`. Read strictly, all four are wrong: A 21 of 30, B 28 of 30.
- **Question 1 (BDN, 16/34 became 17/35):** A1 and A3 state the renumbering as a fact; the data
  only show a runway of the same length under a new number. One unsupported claim each.
- **Question 3 (Cassville):** A2 and A3 say the record leaves the Cassville share unclear. Both
  amounts in the record are for Cassville and add up to the grant's total. One unsupported claim each.
- **Question 5 (M40):** B1, B2 and B3 call grant 3-28-0001-026-2024 "design". Its record says an
  environmental assessment; the tools label that phase `design`. One unsupported claim each.
  Fixed after the test, which was not run again: an environmental assessment or study is now its
  own `pays_for`, `environmental study` (27 award records, M40's among them, were `design`).
- Every other answer meets its row of the key. No run says money went to a runway the record
  rules out, and no run counts a candidate as money spent.

## What this shows, and what not

- **No clear difference in accuracy.** On the questions they answered, both arms were right
  every time (raw files 23 of 23, tools 30 of 30). The gap in the totals is one raw-files run
  that stopped after three questions. One run in three is too few to say whether that is a pattern.
- The difference that is clear, as in the first measure: with the tools the agent made 42 tool
  calls against 100, took 160 seconds against 403, and read about a fifth of the input from
  cache. Every run of B was faster and used fewer calls than every run of A.
- Harder questions did not open an accuracy gap for this small model: it can grep four cycles
  and the award text and join them by hand. What the tools save is the hand work.
- One model, one harness, three runs per arm. The ten questions and the key were drafted by an AI
  assistant and chosen to be hard from the raw files; the author has not reviewed them.
