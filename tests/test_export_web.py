"""`ledger export-web`: the slice of the live page, on the fixture world. No browser and no Node needed.

The page loads data.json into Relate's browser engine and derives there. These tests do the
same with the Python engine in memory, using only what data.json holds: its load statements,
the Cypher on its Rule nodes, and its queries.
"""

from __future__ import annotations

import hashlib
import json

import pytest

from ledger import cli, derive, export_web, graph, stats
from tests.conftest import quiet


@pytest.fixture(scope="module")
def exported(store, tmp_path_factory):
    out = tmp_path_factory.mktemp("demo")
    report = export_web.export_web(store, out, say=quiet)
    return {"out": out, "report": report, "data": json.loads((out / "data.json").read_text(encoding="utf-8"))}


@pytest.fixture()
def page_engine(exported):
    """The slice in a memory engine, loaded and derived as the page does it."""
    memory = graph.open_store(":memory:")
    export_web.load_into(memory, exported["data"])
    derive.derive(memory)
    yield memory
    memory.close()


def run(db, data, name, **params):
    return [dict(row) for row in graph.rows(db, data["queries"][name], params)]


def test_the_export_is_the_same_bytes_twice(store, exported, tmp_path):
    export_web.export_web(store, tmp_path, say=quiet)
    for name in ("data.json", "numbers.json"):
        assert (tmp_path / name).read_bytes() == (exported["out"] / name).read_bytes()


def test_the_export_does_not_change_the_store(store, tmp_path):
    before = hashlib.sha256(store.read_bytes()).hexdigest()
    export_web.export_web(store, tmp_path, say=quiet)
    assert hashlib.sha256(store.read_bytes()).hexdigest() == before


def test_the_slice_holds_no_verdict_and_no_finding(exported):
    data = exported["data"]
    assert not {step["label"] for step in data["nodes"]} & set(export_web.DERIVED_LABELS)
    assert not {step["type"] for step in data["links"]} & set(export_web.DERIVED_LINKS)
    # The candidates are a statement of the sources, so they are in it.
    assert "MAY_FUND" in {step["type"] for step in data["links"]}


def test_the_slice_holds_the_flagged_airports_and_leaves_out_the_rest(db, exported):
    codes = {row["arpt_id"] for step in exported["data"]["nodes"] if step["label"] == "Airport" for row in step["rows"]}
    assert {"ONE", "TWO", "NIL", "OUT", "BLK", "IMP", "UNK"} <= codes
    # A private strip with no grade and no grant holds no finding.
    assert "PRV" not in codes
    assert len(codes) < graph.one(db, "MATCH (a:Airport) RETURN count(a) AS n")


def test_the_slice_derives_the_findings_of_the_store(db, exported, page_engine):
    assert export_web.finding_set(page_engine) == export_web.finding_set(db)
    assert exported["report"]["slice"]["findings_derived"] == len(export_web.finding_set(db))
    assert exported["report"]["slice"]["same_findings_as_the_store"] is True


def test_the_export_stops_when_the_slice_would_not_give_the_same_findings(db, exported):
    data = json.loads(json.dumps(exported["data"]))
    # Drop every quoted sentence: the slice can no longer rule a runway out.
    data["nodes"] = [step for step in data["nodes"] if step["label"] != "Mention"]
    data["links"] = [step for step in data["links"] if "Mention" not in (step["from"], step["to"])]
    with pytest.raises(export_web.ExportError, match="does not derive the findings of the store"):
        export_web.self_check(db, data)


def test_dates_are_dates_again_after_the_load(page_engine):
    row = page_engine.execute(
        "MATCH (g:Grant), (c:DataCycle {latest: true}) "
        "RETURN g.award_date <= c.effective - duration('P1D') AS earlier ORDER BY g.key LIMIT 1").fetchone()
    assert row["earlier"] in (True, False)


def test_every_statement_the_page_runs_is_in_the_data_file(exported):
    data = exported["data"]
    assert data["derive"]["rules"] == derive.RULES_IN_ORDER
    assert [statement.split("[l:")[1].split("]")[0] for statement in data["derive"]["clear"][1:5]] == list(derive.VERDICT_LINKS)
    assert any("CREATE FULLTEXT INDEX airport_text" in statement for statement in data["schema"])
    assert set(data["parity"]["queries"]) <= set(data["queries"])
    for name in ("search", "sentence", "remove_sentence", "rules", "size", "engine"):
        assert name in data["queries"]


def test_the_opening_case_is_a_runway_whose_money_went_to_the_runway_beside_it(exported, page_engine):
    data = exported["data"]
    first = data["meta"]["cases"][0]
    assert first["role"] == "start" and first["name"] == "TWO 09/27"
    assert [case["role"] for case in data["meta"]["cases"]].count("compare") == 1
    findings = run(page_engine, data, "findings", subjects=[first["runway"]])
    assert [row["rule"] for row in findings] == ["R1"]
    grants = [row["grant"] for row in run(page_engine, data, "grants", airport=first["airport"], runway=first["runway"])]
    links = {(row["rwy_id"], row["type"]) for row in run(page_engine, data, "links", grants=grants)}
    assert ("09/27", "RULED_OUT") in links and ("04/22", "FUNDS") in links
    quotes = run(page_engine, data, "quotes", grants=grants)
    assert quotes and "4/22" in quotes[0]["quote"]


def test_removing_the_sentence_and_putting_it_back_with_the_page_statements(exported, page_engine):
    """What the two buttons of the page do, statement for statement, on the Python engine."""
    data = exported["data"]
    first = data["meta"]["cases"][0]
    grants = [row["grant"] for row in run(page_engine, data, "grants", airport=first["airport"], runway=first["runway"])]
    mention = [row for row in run(page_engine, data, "quotes", grants=grants) if row["basis"] == "item sentence"][0]["mention"]

    def look():
        return (sorted((row["item"], row["rwy_id"], row["type"]) for row in run(page_engine, data, "links", grants=grants)),
                [row["rule"] for row in run(page_engine, data, "findings", subjects=[first["runway"]])])

    before = look()
    saved = run(page_engine, data, "sentence", mention=mention)[0]
    page_engine.execute(data["queries"]["remove_sentence"], {"mention": mention})
    derive.derive(page_engine)
    without = look()
    assert not [link for link in without[0] if link[2] in ("RULED_OUT", "FUNDS")]
    assert without[1] == ["R3"] and before[1] == ["R1"]

    steps = {step["label"]: step["cypher"] for step in data["nodes"]}
    links = {step["type"]: step["cypher"] for step in data["links"]}
    page_engine.execute(steps["Mention"], {"rows": [saved["props"]]})
    page_engine.execute(links["HAS_MENTION"], {"rows": [[saved["record"], saved["props"]["key"], {}]]})
    page_engine.execute(links["NAMES"], {"rows": [list(row) for row in saved["names"]]})
    page_engine.execute(links["EVIDENCED_BY"], {"rows": [list(row) for row in saved["items"]]})
    derive.derive(page_engine)
    assert look() == before


def test_the_headline_numbers_are_those_of_the_full_store(store, exported):
    full = stats.stats(store, say=quiet)
    report = json.loads((exported["out"] / "numbers.json").read_text(encoding="utf-8"))
    assert report["headline"]["work_items_for_runway_work"] == full["money"]["work_items"]
    assert report["headline"]["named_by_the_faa_grant_file"] == 0
    assert report["headline"]["named_by_the_treasury_record"] == full["money"]["treasury_record_names_a_runway"]
    assert report["store"]["nodes"] == sum(row["n"] for row in full["nodes"])
    assert {row["rule"]: row["made"] for row in report["rules"]} == {row["rule"]: row["made"] for row in full["rules"]}
    assert report["slice"]["nodes_loaded"] < report["store"]["nodes"]


def test_export_web_on_the_command_line(store, tmp_path, capsys):
    assert cli.main(["--store", str(store), "export-web", "--out", str(tmp_path)]) == 0
    said = capsys.readouterr().out
    assert "opened read-only" in said and "gives the same" in said
    assert (tmp_path / "data.json").exists() and (tmp_path / "numbers.json").exists()


def test_export_web_reports_a_missing_store_plainly(tmp_path, capsys):
    assert cli.main(["--store", str(tmp_path / "none.rl"), "export-web", "--out", str(tmp_path)]) == 1
    assert "Run: ledger build" in capsys.readouterr().err
