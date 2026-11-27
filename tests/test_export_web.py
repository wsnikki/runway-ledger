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
    cleared = [statement.split("[l:")[1].split("]")[0] for statement in data["derive"]["clear"] if "[l:" in statement]
    assert cleared == list(derive.VERDICT_LINKS) and "EVIDENCED_BY" in cleared
    assert any("CREATE FULLTEXT INDEX airport_text" in statement for statement in data["schema"])
    parity = data["parity"]
    assert set(parity["runway"]) | set(parity["owner"]) | set(parity["lists"]) <= set(data["queries"])
    for name in ("search", "sentence", "remove_sentence", "rules", "size", "engine"):
        assert name in data["queries"]


def test_the_slice_holds_the_words_the_match_rule_compares_and_not_the_match(exported, page_engine):
    data = exported["data"]
    # The link from a work item to its sentence is derived, so it is not exported.
    assert "EVIDENCED_BY" not in {step["type"] for step in data["links"]}
    mention = [step for step in data["nodes"] if step["label"] == "Mention"][0]["rows"][0]
    assert {"quote", "designators", "verbs", "kinds"} <= set(mention)
    assert any(row.get("stems") for step in data["nodes"] if step["label"] == "WorkType" for row in step["rows"])
    # Loaded and derived as the page does it, rule V1 makes the links again.
    made = graph.one(page_engine, "MATCH ()-[e:EVIDENCED_BY {rule: 'V1'}]->() RETURN count(e) AS n")
    assert made == 6


def test_the_owner_case_draws_the_path_rule_r12_walked(exported, page_engine):
    data = exported["data"]
    case = [case for case in data["meta"]["cases"] if case["role"] == "owner"][0]
    assert case["name"] == "TEST COUNTY" and case["label"] == "One owner, two airports"
    owner = run(page_engine, data, "owner", owner=case["owner"])
    assert [row["rule"] for row in owner] == ["R12"] and "NIL 01/19, NIL 10/28" in owner[0]["detail"]
    here = run(page_engine, data, "owner_here", owner=case["owner"])
    assert [(row["code"], row["rwy_id"], row["rule"]) for row in here] == [("NIL", "01/19", "R4"), ("NIL", "10/28", "R4")]
    there = run(page_engine, data, "owner_there", owner=case["owner"])
    assert [(row["code"], row["rwy_id"], row["grant"], row["walked"]) for row in there] == [
        ("IMP", "15/33", "3-99-0014-001-2026", "SAME_AS")]
    assert "RUNWAY 15/33" in there[0]["quotes"][0]
    # The walk as one path: runway, airport, owner, other airport, runway, work item, grant, recipient.
    path = run(page_engine, data, "owner_path", owner=case["owner"])
    assert [(row["nothing_funded_here"], row["runway_money_there"], row["links_walked"]) for row in path] == [
        ("NIL 01/19", "IMP 15/33", 7), ("NIL 10/28", "IMP 15/33", 7)]
    assert path[0]["recipient"] == "County of Test"


def test_the_lists_of_the_two_rules_that_are_not_about_a_runway(exported, page_engine):
    data = exported["data"]
    airports = run(page_engine, data, "flagged_airports", rule="R11")
    assert [(row["code"], row["rwy_id"]) for row in airports] == [("NEW", "14/32")]
    owners = run(page_engine, data, "flagged_owners", rule="R12")
    assert [row["name"] for row in owners] == ["TEST COUNTY"]
    assert run(page_engine, data, "flagged", rule="R12") == []


def test_the_opening_case_is_a_runway_whose_money_went_to_the_runway_beside_it(exported, page_engine):
    data = exported["data"]
    first = data["meta"]["cases"][0]
    assert first["role"] == "start" and first["name"] == "TWO 09/27"
    assert [case["role"] for case in data["meta"]["cases"]].count("compare") == 1
    assert [case["role"] for case in data["meta"]["cases"]][:2] == ["start", "owner"]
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

    # Put back what the load wrote. The link to the work item is not put back: rule V1 derives it.
    assert sorted(saved["items"]) == ["3-99-0002-001-2026#1", "3-99-0002-001-2026#2"]
    steps = {step["label"]: step["cypher"] for step in data["nodes"]}
    links = {step["type"]: step["cypher"] for step in data["links"]}
    page_engine.execute(steps["Mention"], {"rows": [saved["props"]]})
    page_engine.execute(links["HAS_MENTION"], {"rows": [[saved["record"], saved["props"]["key"], {}]]})
    page_engine.execute(links["NAMES"], {"rows": [list(row) for row in saved["names"]]})
    derive.derive(page_engine)
    assert look() == before


def test_the_headline_numbers_are_those_of_the_full_store(store, exported):
    full = stats.stats(store, say=quiet)
    report = json.loads((exported["out"] / "numbers.json").read_text(encoding="utf-8"))
    assert report["headline"]["work_items_for_runway_work"] == full["money"]["work_items"]
    assert report["headline"]["named_by_the_faa_grant_file"] == 0
    assert report["headline"]["named_by_the_award_record"] == full["money"]["award_record_names_a_runway"]
    assert report["parts"] == full["parts"]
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
