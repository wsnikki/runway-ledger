# For agents: how to connect, and what was tested

Start with `AGENTS.md` at the top of the repository. This folder holds the rest.

| File | What |
|---|---|
| `evidence-json.md` | The three JSON shapes, key by key. |
| `session/` | One real agent session: the prompt, the key, the command, the transcript as printed (less one line on account usage). |

## What the graph gives an agent

Three things, and no more is claimed:

1. **The three link states in one call.** `FUNDS`, `MAY_FUND` and `RULED_OUT` for a runway or a
   grant, each with the quoted sentence and the address of the record it comes from.
2. **Read-only.** Both servers below open the store read-only. A write is refused.
3. **A certain link needs its sentence.** See "A certain link with no sentence" below for
   exactly what is and is not enforced.

No test of "an agent with the graph against an agent without it" is published. A pilot gave
the raw files to a strong coding agent, and it answered the trap questions correctly from the
files alone. So the graph is not claimed to make an agent more accurate.

## Route 1: three task-named tools (`ledger mcp`)

```bash
ledger mcp
```

A small MCP server on stdin and stdout. It needs nothing beyond this project: it is written
with the Python standard library (`ledger/mcp_server.py`). Tools: `which_runway(grant)`,
`why_flagged(airport, runway)`, `ruled_out(airport)`. It takes no Cypher and has no tool that
writes. It opens the store read-only for one call and closes it again.

A configuration for an MCP host, with the repository folder as the working folder:

```json
{
  "mcpServers": {
    "runway-ledger": { "command": ".venv/bin/ledger", "args": ["mcp"] }
  }
}
```

To use another store file: `ledger --store path/to/file.rl mcp`.

## Route 2: the stock server of the Relate tool

```bash
relate serve --mcp stdio --database ./runway-ledger.rl --read-only --safe
```

This needs the Relate command-line tool (https://relatedb.ai/docs/get-started/install/). It
gives an agent `read_cypher` and `get_schema`, for free questions. The schema and three worked
queries are in `AGENTS.md`. `ledger agent-check` starts this server, asks one question and
checks that a write is refused. Tried with Relate 1.3.0.

While this server runs, `ledger build` cannot write the store: a reader shuts out the writer.

## A certain link with no sentence

The question: can someone write `(WorkItem)-[:FUNDS {basis: 'item sentence'}]->(Runway)` when
no `Mention` stands behind it? What is true, each line held by a test in `tests/test_agent.py`:

| Where | What happens |
|---|---|
| The store opened read-only (every command but `ledger build`, both MCP servers) | The write is refused by the engine. |
| A store opened for writing | The write is **accepted**. The graph type checks that the link goes from a `WorkItem` to a `Runway`. It does not check the evidence. |
| `ledger check` on such a store | It reports the link: "every FUNDS link by text has a quoted sentence that names its runway" counts one that does not. |
| The next derivation (`ledger build`, or `derive` on a copy) | The link is removed. Verdicts are deleted and made again from the `Mention` nodes, and there is none for it. |

So the honest sentence is: the store that ships is read-only to every agent, and an
unevidenced certain link does not survive a derivation. The engine alone does not stop it
on a writable copy.

## What was tested, and what was not

- 27 tests in `tests/test_agent.py`. Most build an invented world: the JSON shapes, each tool,
  the MCP messages, a host that starts `ledger mcp` as a process, and the store file's checksum
  before and after.
- The three Cypher queries of `AGENTS.md` are run on the real store by one of them. Two more
  hold the published session to its notes.
- One agent session with Claude Code and `claude-haiku-5-5`: five questions, five right. See `session/`.
- Not tested: any other agent harness, any other model, the stock Relate server with a
  model-driven agent, and more than one run.
