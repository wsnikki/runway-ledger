"""The README says where each Relate capability is used, with a file and a line. This keeps it true.

Each entry names a file and a piece of text that must be on the cited line. When code moves,
the test fails and the README is corrected, so a reader who follows a reference finds the
statement it promises.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"

# (file, text that the cited line must hold)
CLAIMS = [
    ("ledger/graph.py", "return relate.connect(str(path), read_only=read_only)"),
    ("ledger/graph.py", 'os.environ.setdefault("RELATE_SHARD_TARGET_BYTES"'),
    ("ledger/graph.py", "def write_batches"),
    ("ledger/graph.py", '"CREATE CONSTRAINT %s_key IF NOT EXISTS'),
    ("ledger/graph.py", "CREATE INDEX airport_arpt_id"),
    ("ledger/graph.py", '"CREATE FULLTEXT INDEX airport_text'),
    ("ledger/graph.py", "CREATE FULLTEXT INDEX sponsor_text"),
    ("ledger/graph.py", "ALTER CURRENT GRAPH TYPE ADD"),
    ("ledger/why.py", "SEARCH a IN (FULLTEXT INDEX airport_text"),
    ("ledger/why.py", "SEARCH s IN (FULLTEXT INDEX sponsor_text"),
    ("ledger/why.py", "MATCH p = (first)-[:NEXT]->{0,40}(last:ConditionReading)"),
    ("ledger/why.py", "MATCH p = SHORTEST 2 GROUPS"),
    ("ledger/why.py", "MATCH p = ALL SHORTEST"),
    ("ledger/why.py", "def path_line"),
    ("ledger/why.py", "def search_text"),
    ("ledger/derive.py", 'db.execute(rule["cypher"], {"rule": rule["key"]})'),
    ("ledger/agent.py", 'return [relate, "serve", "--mcp"'),
    ("ontology/rules.yaml", "MERGE (x:Owner {key: o.canon})"),
    ("ontology/rules.yaml", "CALL { MATCH (y:FiscalYear)"),
    ("ontology/rules.yaml", "duration('P2Y')"),
    ("ontology/rules.yaml", "UNWIND (coalesce(m.unmatched, [])"),
    ("tests/test_graph.py", "def test_the_engine_refuses_a_money_link_that_does_not_start_at_a_work_item"),
    ("tests/test_rules.py", "def test_retracting_the_sentence_turns_ruled_out_back_into_a_candidate"),
    ("tests/test_commands.py", "def test_no_command_but_build_changes_the_store_file"),
]


def line_of(path: str, text: str) -> int:
    for number, line in enumerate((ROOT / path).read_text(encoding="utf-8").splitlines(), start=1):
        if text in line:
            return number
    raise AssertionError("%s no longer holds: %s" % (path, text))


@pytest.mark.parametrize("path, text", CLAIMS)
def test_the_readme_cites_the_line_where_the_code_is(path, text):
    cited = "%s:%d" % (path, line_of(path, text))
    assert cited in README.read_text(encoding="utf-8"), "README.md should cite %s for: %s" % (cited, text)


def test_every_file_and_line_the_readme_cites_exists():
    cited = re.findall(r"\[((?:ledger|ontology|tests)/[\w./-]+):(\d+)\]", README.read_text(encoding="utf-8"))
    assert len(cited) >= len(CLAIMS)
    for path, number in cited:
        lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
        assert int(number) <= len(lines), "%s has no line %s" % (path, number)


def test_the_readme_claims_no_capability_the_code_does_not_use():
    text = README.read_text(encoding="utf-8")
    code = "".join(path.read_text(encoding="utf-8") for path in (ROOT / "ledger").glob("*.py"))
    code += (ROOT / "ontology" / "rules.yaml").read_text(encoding="utf-8")
    # Not used, and the README says so: no vector index, no point index, no preview ontology procedures.
    assert "VECTOR INDEX" not in code and "POINT INDEX" not in code and "db.ontology" not in code
    assert "RELATE_PREVIEW" not in code
    assert "Not used, on purpose: a vector index" in text
    # ADD, never SET: SET would drop the uniqueness constraints.
    assert "GRAPH TYPE SET" not in code
