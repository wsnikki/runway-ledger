"""The agent side: `ledger evidence`, the three tools, the MCP server, and what happens to a
certain link that has no sentence behind it. All on the invented world of tests/conftest.py."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
import relate

from ledger import check, cli, derive, evidence, graph, mcp_server, tools

ROOT = Path(__file__).resolve().parent.parent
UNEVIDENCED = (
    "MATCH (i:WorkItem {key: '3-99-0015-001-2026#1'}), (w:Runway {name: 'UNK 02/20'}) "
    "CREATE (i)-[:FUNDS {basis: 'item sentence', rule: 'V2'}]->(w)"
)
FUNDS_OF_UNK = "MATCH (:WorkItem {key: '3-99-0015-001-2026#1'})-[l:FUNDS]->() RETURN count(l) AS n"
NO_SENTENCE = [query for says, query in check.INVARIANTS if says.startswith("every FUNDS link by text")][0]


def digest(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# --- a certain link with no sentence --------------------------------------------------------------
# What is true, exactly:
#   1. A store opened read-only refuses the write, at the moment the statement reaches its CREATE.
#      Every command but `ledger build` opens it so, and so do `ledger mcp` and
#      `relate serve --read-only`. (A write whose MATCH finds nothing never reaches the CREATE,
#      so it is not refused; it also writes nothing.)
#   2. A store opened for writing ACCEPTS the write. The graph type checks the kinds of node at
#      the two ends (WorkItem, Runway). It does not check that a Mention stands behind the link.
#   3. `ledger check` then reports the link: one FUNDS link by text has no quoted sentence.
#   4. The next derivation deletes it. Verdicts are made again from the Mentions, and there is none.

def test_a_read_only_store_refuses_a_certain_link_with_no_sentence(db):
    with pytest.raises(relate.Error):
        db.execute(UNEVIDENCED)
    assert graph.one(db, FUNDS_OF_UNK) == 0


def test_a_writable_store_accepts_it_the_check_reports_it_and_the_derivation_removes_it(memory):
    assert graph.one(memory, "MATCH (:WorkItem {key: '3-99-0015-001-2026#1'})-[:EVIDENCED_BY]->(m:Mention) RETURN count(m) AS n") == 0
    assert graph.one(memory, FUNDS_OF_UNK) == 0
    assert graph.one(memory, NO_SENTENCE) == 0

    memory.execute(UNEVIDENCED)  # not refused: the engine checks the ends of the link, not its evidence
    assert graph.one(memory, FUNDS_OF_UNK) == 1
    assert graph.one(memory, NO_SENTENCE) == 1  # this is the count `ledger check` prints as a failure

    derive.derive(memory)
    assert graph.one(memory, FUNDS_OF_UNK) == 0
    assert graph.one(memory, NO_SENTENCE) == 0
    # The candidates are untouched: the runway is still only a candidate.
    assert graph.one(memory, "MATCH (:WorkItem {key: '3-99-0015-001-2026#1'})-[l:MAY_FUND]->() RETURN count(l) AS n") == 2


# --- ledger evidence ------------------------------------------------------------------------------

TOP_KEYS = ["format", "verdict", "airport", "runway", "readings", "money", "counts", "grant_years_loaded",
            "findings", "may_claim", "limits"]
SENTENCE_KEYS = {"quote", "names", "as_written", "not_on_register", "matched_to_item_by", "mention", "record", "record_url"}


def test_evidence_has_the_documented_shape(db):
    out = evidence.lookup(db, "TWO", "09/27")
    assert list(out) == TOP_KEYS
    assert out["format"] == "runway-ledger/evidence/2"
    assert list(out["money"]) == ["funds", "may_fund", "ruled_out"]
    assert json.loads(json.dumps(out)) == out  # plain values only


def test_evidence_of_the_runway_the_money_did_not_go_to(db):
    out = evidence.lookup(db, "TWO", "09/27")
    assert out["money"]["funds"] == []
    assert out["counts"] == {"funds": 0, "may_fund": 1, "ruled_out": 1, "work_items_not_on_a_runway": 0,
                             "grants_for_the_airport": 1}
    # The lighting item has no sentence of its own, so the weaker 'grant text' rules nothing out for it.
    lighting = out["money"]["may_fund"][0]
    assert lighting["work"] == "Install Runway Lighting" and "rules nothing out" in lighting["why_open"]
    entry = out["money"]["ruled_out"][0]
    assert entry["on_runway_surface"] is True
    assert entry["grant"] == "3-99-0002-001-2026" and entry["rule"] == "V5" and entry["funds_instead"] == ["04/22"]
    # What the record says the grant pays for travels with every entry.
    assert entry["record_pays_for"] == "construction" and entry["design_only"] is False
    sentence = entry["sentences"][0]
    assert set(sentence) == SENTENCE_KEYS
    assert "RUNWAY 4/22" in sentence["quote"]
    assert sentence["names"] == ["04/22"] and sentence["as_written"] == ["4/22"]
    assert sentence["mention"].startswith(sentence["record"] + "#")
    assert sentence["record_url"].endswith(sentence["record"])
    assert "R1" in [finding["rule"] for finding in out["findings"]]
    assert out["readings"][-1]["latest"] is True and out["readings"][-1]["grade"] == "POOR"


def test_evidence_of_the_runway_the_money_went_to(db):
    out = evidence.lookup(db, "TWO", "04/22")
    entry = [entry for entry in out["money"]["funds"] if entry["on_runway_surface"]][0]
    assert entry["basis"] == "item sentence" and entry["rule"] == "V2"
    assert entry["sentences"][0]["names"] == ["04/22"]
    assert out["money"]["ruled_out"] == []


def test_evidence_keeps_a_candidate_a_candidate(db):
    out = evidence.lookup(db, "UNK", "02/20")
    assert out["counts"]["funds"] == 0 and out["counts"]["ruled_out"] == 0 and out["counts"]["may_fund"] == 1
    entry = out["money"]["may_fund"][0]
    assert entry["candidates"] == 2 and entry["sentences"] == []
    assert entry["why_open"] == "No award record was found for this grant."
    assert "basis" not in entry


def test_evidence_says_when_certain_is_only_an_inference(db):
    out = evidence.lookup(db, "ONE", "18/36")
    assert sorted(entry["basis"] for entry in out["money"]["funds"]) == ["item sentence", "only runway"]
    inferred = [entry for entry in out["money"]["funds"] if entry["basis"] == "only runway"][0]
    assert inferred["sentences"] == [] and inferred["record"] is None


def test_the_evidence_command_prints_json_and_leaves_the_store_alone(store, capsys):
    before = digest(store)
    assert cli.main(["--store", str(store), "evidence", "TWO", "09/27", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["counts"]["ruled_out"] == 1
    assert cli.main(["--store", str(store), "evidence", "TWO", "99/99"]) == 1
    assert "has no runway" in json.loads(capsys.readouterr().out)["error"]
    assert digest(store) == before


# --- the three tools ------------------------------------------------------------------------------

def test_which_runway_names_the_runway_and_quotes_the_sentence(db):
    out = tools.which_runway(db, " 3-99-0002-001-2026 ")
    assert out["found"] and out["answer"].startswith("FUNDS TWO 04/22.")
    item = [item for item in out["runway_work_items"] if item["on_runway_surface"]][0]
    assert item["funds"] == [{"airport": "TWO", "runway": "04/22", "basis": "item sentence", "rule": "V2", "last_reported": item["funds"][0]["last_reported"]}]
    assert [link["runway"] for link in item["ruled_out"]] == ["09/27"]
    assert item["ruled_out"][0]["last_reported"] == "POOR"
    assert "RUNWAY 4/22" in item["sentences"][0]["quote"]


def test_which_runway_says_when_the_record_does_not_say(db):
    out = tools.which_runway(db, "3-99-0015-001-2026")
    assert out["answer"].startswith("The record does not say which runway.")
    assert "No award record was found" in out["answer"]
    item = out["runway_work_items"][0]
    assert item["funds"] == [] and item["ruled_out"] == []
    assert [link["runway"] for link in item["may_fund"]] == ["02/20", "11/29"]


def test_which_runway_marks_an_inference_as_an_inference(db):
    out = tools.which_runway(db, "3-99-0001-002-2026")
    assert out["answer"].startswith("FUNDS ONE 18/36.") and "An inference" in out["answer"]
    assert out["runway_work_items"][0]["funds"][0]["basis"] == "only runway"


def test_which_runway_on_a_grant_with_no_runway_work_and_on_an_unknown_grant(db):
    out = tools.which_runway(db, "3-99-0003-001-2026")
    assert out["runway_work_items"] == [] and "no runway work" in out["answer"]
    out = tools.which_runway(db, "3-99-0001-009-2030")
    assert out["found"] is False and "3-99-0001-001-2025" in out["grants_that_start_the_same"]


def test_which_runway_on_a_state_block_grant(db):
    named = tools.which_runway(db, "3-98-SBGP-002-2026")
    assert named["block_grant"] and named["record_names_airports"] == ["BLN"]
    assert named["answer"].startswith("FUNDS BLN 16/34.") and "state block grant" in named["answer"]
    silent = tools.which_runway(db, "3-98-SBGP-001-2025")
    assert silent["answer"].startswith("The record does not say which runway.")
    assert silent["runway_work_items"][0]["funds"] == []


def test_why_flagged_is_the_evidence_and_a_wrong_code_is_an_answer(db):
    assert tools.why_flagged(db, "TWO", "09/27") == evidence.lookup(db, "TWO", "09/27")
    out = tools.why_flagged(db, "XXXX", "01/19")
    assert out["found"] is False and "no airport" in out["answer"]


def test_ruled_out_lists_each_link_with_its_sentence(db):
    out = tools.ruled_out(db, "TWO")
    assert out["answer"].startswith("1 RULED_OUT link(s) at TWO, on runway(s) 09/27.")
    assert {row["runway"] for row in out["ruled_out"]} == {"09/27"}
    for row in out["ruled_out"]:
        assert row["funds_instead"] == ["04/22"] and row["rule"] == "V5"
        assert row["sentences"] and all(sentence["names"] == ["04/22"] for sentence in row["sentences"])
    assert [(runway["runway"], runway["ruled_out_links"]) for runway in out["runways_today"]] == [("04/22", 0), ("09/27", 1)]


def test_ruled_out_with_nothing_ruled_out_does_not_speak_about_money(db):
    out = tools.ruled_out(db, "UNK")
    assert out["ruled_out"] == [] and "not a statement about money" in out["answer"]


# --- the MCP server -------------------------------------------------------------------------------

def ask(store, method, params=None, number=1):
    message = {"jsonrpc": "2.0", "id": number, "method": method}
    if params is not None:
        message["params"] = params
    return mcp_server.handle(store, message)


def test_mcp_initialize_and_tool_list(store):
    hello = ask(store, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {}})["result"]
    assert hello["protocolVersion"] == "2025-03-26" and hello["serverInfo"]["name"] == "runway-ledger"
    assert ask(store, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] == mcp_server.PROTOCOLS[0]
    listed = ask(store, "tools/list")["result"]["tools"]
    assert [tool["name"] for tool in listed] == ["which_runway", "why_flagged", "ruled_out"]
    assert all(tool["annotations"]["readOnlyHint"] for tool in listed)
    assert all(set(tool) == {"name", "description", "inputSchema", "annotations"} for tool in listed)
    assert mcp_server.handle(store, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert ask(store, "resources/list")["error"]["code"] == -32601


def test_mcp_calls_answer_as_the_functions_do(store, db):
    result = ask(store, "tools/call", {"name": "which_runway", "arguments": {"grant": "3-99-0002-001-2026"}})["result"]
    assert result["isError"] is False
    assert json.loads(result["content"][0]["text"]) == tools.which_runway(db, "3-99-0002-001-2026")
    result = ask(store, "tools/call", {"name": "ruled_out", "arguments": {"airport": "TWO"}})["result"]
    assert json.loads(result["content"][0]["text"]) == tools.ruled_out(db, "TWO")


def test_mcp_has_no_tool_that_writes_or_takes_cypher(store):
    before = digest(store)
    for name, arguments in (("write_cypher", {"statement": "CREATE (:Airport {key: 'x'})"}),
                            ("read_cypher", {"statement": "MATCH (n) RETURN n"}),
                            ("which_runway", {}), ("why_flagged", {"airport": "TWO"}),
                            ("ruled_out", {"airport": 7})):
        result = ask(store, "tools/call", {"name": name, "arguments": arguments})["result"]
        assert result["isError"] is True
    odd = ask(store, "tools/call", {"name": "which_runway", "arguments": {"grant": "x'}) DETACH DELETE (n) //"}})["result"]
    assert json.loads(odd["content"][0]["text"])["found"] is False
    assert digest(store) == before


def test_mcp_serve_reads_lines_and_writes_lines(store):
    lines = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        "", "not json",
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
    ]
    out = io.StringIO()
    assert mcp_server.serve(store, io.StringIO("\n".join(lines) + "\n"), out) == 0
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [reply.get("id") for reply in replies] == [1, None, 2]
    assert replies[1]["error"]["code"] == -32700 and replies[2]["result"] == {}


def test_ledger_mcp_as_a_host_starts_it(store):
    before = digest(store)
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "why_flagged", "arguments": {"airport": "TWO", "runway": "09/27"}}},
    ]
    done = subprocess.run([sys.executable, "-m", "ledger", "--store", str(store), "mcp"], cwd=str(ROOT),
                          input="".join(json.dumps(message) + "\n" for message in messages),
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    replies = [json.loads(line) for line in done.stdout.splitlines()]
    assert [reply["id"] for reply in replies] == [1, 2, 3]
    answer = json.loads(replies[2]["result"]["content"][0]["text"])
    assert answer["counts"]["ruled_out"] == 1 and answer["counts"]["funds"] == 0
    assert digest(store) == before


# --- AGENTS.md ------------------------------------------------------------------------------------

AGENTS = ROOT / "AGENTS.md"


def section(title: str) -> list:
    lines, inside = [], False
    for line in AGENTS.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            inside = line == "## " + title
            continue
        if inside:
            lines.append(line)
    return lines


def test_agents_file_says_what_the_graph_is_in_thirty_lines():
    assert 0 < len(section("What the graph is")) <= 30


def test_agents_file_names_the_three_links_and_the_sentence_to_say():
    text = AGENTS.read_text(encoding="utf-8")
    table = "\n".join(section("The three links from money to a runway"))
    assert all("| `%s` |" % name in table for name in ("FUNDS", "MAY_FUND", "RULED_OUT"))
    assert "The record does not say which runway." in text
    assert tools.NOT_SAID == "The record does not say which runway."


def test_every_command_in_the_agents_file_is_a_real_command():
    block = "\n".join(section("Five commands"))
    named = [line.split()[1] for line in block.splitlines() if line.startswith("ledger ")]
    assert named == ["why", "evidence", "flagged", "check", "mcp"]
    real = cli._parser()._subparsers._group_actions[0].choices
    assert all(name in real for name in named)


def test_the_worked_cypher_in_the_agents_file_runs_on_the_real_store():
    from ledger import paths
    if not paths.STORE.exists():
        pytest.skip("runway-ledger.rl is not here; run `ledger build` first")
    text = AGENTS.read_text(encoding="utf-8")
    queries = [block.split("```")[0] for block in text.split("```cypher\n")[1:]]
    assert len(queries) == 3
    real = graph.open_store(paths.STORE, read_only=True)
    try:
        if graph.one(real, "MATCH (g:Grant {key: '3-31-0050-069-2025'}) RETURN count(g) AS n") == 0:
            pytest.skip("the store does not hold the grants of the worked questions")
        first, second, third = [[dict(row) for row in graph.rows(real, query)] for query in queries]
    finally:
        real.close()
    assert {row["runway"] for row in first} == {"SJT 03/21", "SJT 18/36"}
    assert {row["basis"] for row in first} == {"item sentence"} and all(row["sentence"] for row in first)
    assert [(row["ruled_out"], row["record_names"], row["grant"]) for row in second] == [("APV 08/26", "APV 18/36", "3-06-0009-014-2026")]
    assert "RUNWAY 18/36" in second[0]["sentence"]
    assert len(third) == 1 and sorted(third[0]["candidates_only"]) == ["LNK 14/32", "LNK 17/35", "LNK 18/36"]
    assert third[0]["sentences_that_name_a_runway"] == 0


# --- the published agent session ------------------------------------------------------------------

SESSION = ROOT / "docs" / "agent" / "session"


def test_the_published_transcript_is_what_the_session_notes_say():
    lines = [json.loads(line) for line in (SESSION / "transcript.jsonl").read_text(encoding="utf-8").splitlines()]
    start = [line for line in lines if line.get("type") == "system" and line.get("subtype") == "init"][0]
    assert start["model"] == "claude-haiku-5-5"
    assert sorted(start["tools"]) == ["Glob", "Grep", "Read", "mcp__runway-ledger__ruled_out",
                                      "mcp__runway-ledger__which_runway", "mcp__runway-ledger__why_flagged"]
    calls = [part["name"] for line in lines if line.get("type") == "assistant"
             for part in line["message"]["content"] if part["type"] == "tool_use"]
    assert calls[0] == "Read" and len(calls) == 8
    end = [line for line in lines if line.get("type") == "result"][0]
    notes = (SESSION / "README.md").read_text(encoding="utf-8")
    for paragraph in end["result"].split("\n"):
        assert "> " + paragraph in notes or not paragraph
    assert "claude-haiku-5-5" in notes and "claude-haiku-5-5" in (ROOT / ".env.example").read_text(encoding="utf-8")
    # One line was taken out of the transcript, the one that showed the usage of the author's
    # account, and the notes say so.
    assert len(lines) == 31 and "31 lines" in notes and "was removed, and nothing else" in notes
    assert not any(line.get("type") == "rate_limit_event" for line in lines)
    assert "utilization" not in (SESSION / "transcript.jsonl").read_text(encoding="utf-8")


def test_the_session_files_hold_no_home_folder_and_no_token():
    for path in SESSION.iterdir():
        text = path.read_text(encoding="utf-8")
        assert "/Users/" not in text and "/home/" not in text, path.name
        assert "sk-ant" not in text, path.name
    assert json.loads((SESSION / "mcp.json").read_text())["mcpServers"]["runway-ledger"]["args"] == ["mcp"]


# --- the agent measures: raw files against tools ------------------------------------------------------

MEASURES = [ROOT / "docs" / "agent" / "measure", ROOT / "docs" / "agent" / "measure-2"]


@pytest.mark.parametrize("measure", MEASURES, ids=lambda p: p.name)
def test_the_measure_transcripts_hold_no_usage_line_no_home_folder_and_no_token(measure):
    runs = sorted(path.name for path in (measure / "transcripts").iterdir())
    assert runs == ["a1.jsonl", "a2.jsonl", "a3.jsonl", "b1.jsonl", "b2.jsonl", "b3.jsonl"]
    for path in list((measure / "transcripts").iterdir()) + [p for p in measure.iterdir() if p.is_file()]:
        text = path.read_text(encoding="utf-8")
        assert "/Users/" not in text and "/home/" not in text and "sk-ant" not in text, path.name
        assert "utilization" not in text and "rate_limit_event" not in text or path.name == "README.md", path.name
    assert "was removed, and nothing else" in (measure / "README.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("measure", MEASURES, ids=lambda p: p.name)
def test_the_measure_results_are_what_the_transcripts_say(measure):
    notes = (measure / "README.md").read_text(encoding="utf-8")
    for path in sorted((measure / "transcripts").iterdir()):
        lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        start = [line for line in lines if line.get("type") == "system" and line.get("subtype") == "init"][0]
        assert start["model"] == "claude-haiku-5-5"
        mcp = [t for t in start["tools"] if t.startswith("mcp__")]
        assert bool(mcp) == path.name.startswith("b"), path.name
        calls = [part for line in lines if line.get("type") == "assistant"
                 for part in line["message"]["content"] if part["type"] == "tool_use"]
        end = [line for line in lines if line.get("type") == "result"][0]
        row = "| %s | " % path.stem.upper()
        assert row in notes, path.name
        cells = [c.strip() for c in notes.split(row)[1].split("\n")[0].split("|")]
        assert int(cells[2]) == len(calls), path.name
        assert int(cells[3]) == round(end["duration_ms"] / 1000), path.name
        assert int(cells[6].replace(",", "")) == end["usage"]["output_tokens"], path.name
