"""`ledger mcp`: the three task-named tools of ledger/tools.py, over MCP on stdin and stdout.

The Model Context Protocol on stdio is JSON-RPC 2.0, one message per line. This file speaks
the part an agent host needs: initialize, ping, tools/list and tools/call. It uses only the
Python standard library, so there is nothing more to install.

The server is read-only. It opens the store read-only for one call and closes it again, so it
never holds the file between questions. It has no tool that takes Cypher. For free questions
use the stock server of the Relate tool:

    relate serve --mcp stdio --database ./runway-ledger.rl --read-only --safe
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Callable, Dict, Optional, TextIO

from ledger import __version__, graph, tools

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

INSTRUCTIONS = (
    "Runway Ledger: US runways, their last reported condition, and the federal grants for their airports. "
    "Read-only. A grant never names a runway, so money reaches a runway by one of three links: FUNDS (certain, "
    "with a basis), MAY_FUND (a candidate only) and RULED_OUT (the sentence names another runway). Never report "
    "a MAY_FUND link as money spent on a runway. When an answer starts with 'The record does not say which "
    "runway', say exactly that. Quote the sentence when there is one."
)


def _text(name: str) -> Dict[str, object]:
    return {"type": "string", "description": name}


TOOLS = (
    {
        "name": "which_runway",
        "description": "Which runway did this FAA airport grant pay for? Give the grant number, for example "
                       "3-35-0024-045-2026. Returns, for each runway work item of the grant: the runways it FUNDS "
                       "(with the basis), the runways still only candidates (MAY_FUND), the runways RULED_OUT, and "
                       "each quoted sentence of the Treasury record with its address. The first field, `answer`, "
                       "says 'The record does not say which runway' when that is the case.",
        "inputSchema": {"type": "object", "properties": {"grant": _text("the FAA grant number")},
                        "required": ["grant"], "additionalProperties": False},
        "call": lambda db, arguments: tools.which_runway(db, arguments["grant"]),
    },
    {
        "name": "why_flagged",
        "description": "Why is this runway flagged, and did any grant pay for it? Give the airport code (APV or "
                       "KAPV) and the runway (08/26). Returns the verdict in one line, the condition grade in each "
                       "FAA cycle, the money in three lists that are never mixed (funds, may_fund, ruled_out) with "
                       "each quoted sentence and its address, and the findings of the rules.",
        "inputSchema": {"type": "object",
                        "properties": {"airport": _text("the airport code, FAA or ICAO"),
                                       "runway": _text("the runway, for example 08/26 or one end, 26")},
                        "required": ["airport", "runway"], "additionalProperties": False},
        "call": lambda db, arguments: tools.why_flagged(db, arguments["airport"], arguments["runway"]),
    },
    {
        "name": "ruled_out",
        "description": "Which runways of this airport did the money NOT go to, by the record's own words? Give the "
                       "airport code. Returns every RULED_OUT link: the runway, the work item and grant, the sentence "
                       "that names another runway, and the runway it names. Also lists each runway of the airport "
                       "with its last reported grade.",
        "inputSchema": {"type": "object", "properties": {"airport": _text("the airport code, FAA or ICAO")},
                        "required": ["airport"], "additionalProperties": False},
        "call": lambda db, arguments: tools.ruled_out(db, arguments["airport"]),
    },
)

BY_NAME = {tool["name"]: tool for tool in TOOLS}


def listed() -> list:
    return [{"name": tool["name"], "description": tool["description"], "inputSchema": tool["inputSchema"],
             "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True,
                             "openWorldHint": False}} for tool in TOOLS]


def call_tool(store: Path, name: str, arguments: Optional[Dict[str, object]]) -> Dict[str, object]:
    """Run one tool. A failure is an answer with isError, as MCP asks, never a crash."""
    tool = BY_NAME.get(name)
    if tool is None:
        return _result("no tool named %s. Tools: %s" % (name, ", ".join(BY_NAME)), error=True)
    arguments = arguments or {}
    wanted = tool["inputSchema"]["required"]
    missing = [key for key in wanted if not isinstance(arguments.get(key), str) or not arguments[key].strip()]
    if missing:
        return _result("%s needs: %s (text)" % (name, ", ".join(missing)), error=True)
    try:
        db = graph.open_store(store, read_only=True)
        try:
            answer = tool["call"](db, arguments)
        finally:
            db.close()
    except Exception as error:  # the host must get a message, whatever went wrong
        return _result("%s failed: %s" % (name, error), error=True)
    return _result(json.dumps(answer, indent=1))


def _result(text: str, error: bool = False) -> Dict[str, object]:
    return {"content": [{"type": "text", "text": text}], "isError": error}


def handle(store: Path, message: Dict[str, object]) -> Optional[Dict[str, object]]:
    """Answer one JSON-RPC message. A notification gets no answer."""
    method = message.get("method")
    if "id" not in message:
        return None
    reply: Dict[str, object] = {"jsonrpc": "2.0", "id": message["id"]}
    params = message.get("params") or {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        reply["result"] = {
            "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "runway-ledger", "version": __version__},
            "instructions": INSTRUCTIONS,
        }
    elif method == "ping":
        reply["result"] = {}
    elif method == "tools/list":
        reply["result"] = {"tools": listed()}
    elif method == "tools/call":
        reply["result"] = call_tool(store, str(params.get("name")), params.get("arguments"))
    else:
        reply["error"] = {"code": -32601, "message": "method not found: %s" % method}
    return reply


def serve(store: Path, stdin: Optional[TextIO] = None, stdout: Optional[TextIO] = None) -> int:
    """Read messages until the host closes stdin. Only protocol messages go to stdout."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}}
        else:
            if not isinstance(message, dict):
                reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "one message per line"}}
            else:
                reply = handle(Path(store), message)
        if reply is not None:
            stdout.write(json.dumps(reply) + "\n")
            stdout.flush()
    return 0
