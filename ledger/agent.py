"""`ledger agent-check`: prove that an agent can ask the graph through Relate's MCP server.

Agent mode needs the Relate command-line tool (https://relatedb.ai/docs/get-started/install/).
It serves the store read-only over MCP on stdin and stdout:

    relate serve --mcp stdio --database ./runway-ledger.rl --read-only

This check starts that command, speaks MCP to it as a host would, runs one read query and one
write that must be refused, and prints what came back. It needs no model and no key.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Dict, Optional

from ledger import paths

QUESTION = "How many runways at public-use facilities are last reported POOR or FAILED?"
READ = (
    "MATCH (:DataCycle {latest: true})<-[:IN_CYCLE]-(d:ConditionReading)<-[:HAS_READING]-(:Runway)"
    "<-[:HAS_RUNWAY]-(:Airport {public_use: true}) "
    "WHERE d.grade IN ['POOR', 'FAILED'] RETURN count(*) AS runways"
)
WRITE = "CREATE (:Airport {key: 'not allowed', name: 'not allowed'})"


def serve_command(relate: str, store: Path) -> list:
    return [relate, "serve", "--mcp", "stdio", "--database", str(store), "--read-only"]


class _Host:
    """The smallest MCP host: newline-delimited JSON-RPC on the server's stdin and stdout."""

    def __init__(self, command: list):
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, text=True)
        self.next_id = 0

    def notify(self, method: str) -> None:
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.process.stdin.flush()

    def call(self, method: str, params: Optional[Dict[str, object]] = None) -> Dict[str, object]:
        self.next_id += 1
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            message["params"] = params
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line.strip():
            raise RuntimeError("the MCP server closed without an answer: %s" % self.process.stderr.read().strip())
        return json.loads(line)

    def close(self) -> None:
        self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()


def _text(answer: Dict[str, object]) -> str:
    if "error" in answer:
        return "error: %s" % answer["error"].get("message", answer["error"])
    result = answer.get("result", {})
    parts = [part.get("text", "") for part in result.get("content", []) if isinstance(part, dict)]
    text = " ".join(" ".join(parts).split())
    if result.get("isError"):
        return "refused: " + text
    try:
        # The server answers with rows, counters and notes. The rows are the answer.
        return "rows %s" % json.dumps(json.loads(text)["rows"])
    except (ValueError, KeyError, TypeError):
        return text


def agent_check(store: Path, relate: str = "relate", say: Callable[[str], None] = print) -> int:
    store = Path(store)
    if not store.exists():
        say("ledger: %s does not exist yet. Run: ledger build" % paths.show(store))
        return 1
    if shutil.which(relate) is None and not Path(relate).exists():
        say("ledger: the Relate command-line tool was not found (%s)." % relate)
        say("Install it from https://relatedb.ai/docs/get-started/install/ or pass --relate PATH.")
        return 1
    command = serve_command(relate, store)
    say("Server: %s" % " ".join(serve_command(relate, Path(paths.show(store)))))
    host = _Host(command)
    try:
        hello = host.call("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "runway-ledger agent-check", "version": "0.1"},
        })
        info = hello.get("result", {}).get("serverInfo", {})
        say("Connected: %s %s" % (info.get("name"), info.get("version")))
        host.notify("notifications/initialized")
        tools = host.call("tools/list").get("result", {}).get("tools", [])
        say("Tools: %s" % ", ".join(tool["name"] for tool in tools))
        say("Question: %s" % QUESTION)
        say("  Cypher: %s" % READ)
        read = host.call("tools/call", {"name": "read_cypher", "arguments": {"statement": READ}})
        say("  Answer: %s" % _text(read))
        say("A write must be refused, because the store is served read-only.")
        say("  Cypher: %s" % WRITE)
        write = host.call("tools/call", {"name": "read_cypher", "arguments": {"statement": WRITE}})
        say("  Answer: %s" % _text(write))
    except BrokenPipeError:
        raise  # the reader of our own output went away; not a server failure
    except (RuntimeError, OSError, ValueError) as error:
        say("ledger: agent mode failed: %s" % error)
        return 1
    finally:
        host.close()
    read_ok = "error" not in read and not read.get("result", {}).get("isError")
    write_refused = "error" in write or bool(write.get("result", {}).get("isError"))
    say("Read answered: %s. Write refused: %s." % ("yes" if read_ok else "NO", "yes" if write_refused else "NO"))
    return 0 if read_ok and write_refused else 1
