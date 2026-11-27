"""The rules, run on the fixture world by `ledger check`. Rule R1 is followed end to end."""

from __future__ import annotations

from ledger import check, graph, ontology, paths
from tests.conftest import FIXTURES


def findings(db, rule):
    return [dict(row) for row in graph.rows(
        db,
        "MATCH (:Rule {key: $rule})<-[:BREAKS]-(f:Finding)-[:ABOUT]->(s) "
        "RETURN f.key AS key, s.name AS about, f.at AS at, f.detail AS detail ORDER BY key",
        {"rule": rule},
    )]


def evidence(db, key):
    return [dict(row) for row in graph.rows(
        db,
        "MATCH (:Finding {key: $key})-[:BECAUSE_OF]->(e) RETURN labels(e)[0] AS label, e.key AS key ORDER BY label, key",
        {"key": key},
    )]


# --- R1, end to end ---------------------------------------------------------------------------

def test_r1_flags_poor_paved_runways_with_no_surface_work(db):
    found = findings(db, "R1")
    assert [finding["about"] for finding in found] == ["NIL 01/19", "NIL 10/28"]
    assert [finding["key"] for finding in found] == ["R1:10003.*A|01/19@2026-11-26", "R1:10003.*A|10/28@2026-11-26"]
    assert found[0]["at"] == "2026-11-26"
    assert found[0]["detail"] == (
        "POOR on 2026-11-26. No runway surface work for NIL in the grants of fiscal years 2025 to 2026. "
        "Other grants for this airport: 1."
    )
    assert found[1]["detail"].startswith("FAILED on 2026-11-26.")


def test_r1_finding_is_linked_to_its_rule_its_runway_and_its_evidence(db):
    key = "R1:10003.*A|01/19@2026-11-26"
    row = db.execute(
        "MATCH (r:Rule)<-[:BREAKS]-(f:Finding {key: $key})-[:ABOUT]->(w:Runway)<-[:HAS_RUNWAY]-(a:Airport) "
        "RETURN r.key AS rule, w.key AS runway, a.arpt_id AS airport, f.rule AS rule_on_finding",
        {"key": key},
    ).fetchone()
    assert dict(row) == {"rule": "R1", "runway": "10003.*A|01/19", "airport": "NIL", "rule_on_finding": "R1"}
    # The evidence: the latest reading, and the one grant the airport did get (for other work).
    assert evidence(db, key) == [
        {"label": "ConditionReading", "key": "10003.*A|01/19@2026-11-26"},
        {"label": "Grant", "key": "3-99-0003-001-2026"},
    ]


def test_r1_leaves_out_what_it_should(db):
    about = [finding["about"] for finding in findings(db, "R1")]
    assert "NIL 05/23" not in about      # POOR, but turf: not paved
    assert "ONE 18/36" not in about      # POOR, but runway surface work FUNDS it
    assert "TWO 09/27" not in about      # POOR, but runway surface work MAY_FUND it: that is R2
    assert "TWO 04/22" not in about      # GOOD


def test_r1_rule_node_holds_its_own_cypher(db):
    row = db.execute("MATCH (r:Rule {key: 'R1'})-[:APPLIES_TO]->(c:Class) RETURN r.cypher AS cypher, r.slug AS slug, c.key AS about").fetchone()
    assert row["slug"] == "poor-no-surface-work"
    assert row["about"] == "Runway"
    assert "runway_surface: true" in row["cypher"]
    assert "CREATE (f)-[:BECAUSE_OF]->(e)" in row["cypher"]


# --- the other rules, in short ----------------------------------------------------------------

def test_r2_is_the_maybe_case(db):
    found = findings(db, "R2")
    assert [finding["about"] for finding in found] == ["TWO 09/27"]
    assert "the airport has 2 runways and the grant names none" in found[0]["detail"]
    # Only the surface work item counts, not the runway lighting item of the same grant.
    assert evidence(db, found[0]["key"]) == [
        {"label": "ConditionReading", "key": "10002.*A|09/27@2026-11-26"},
        {"label": "Grant", "key": "3-99-0002-001-2026"},
        {"label": "WorkItem", "key": "3-99-0002-001-2026#1"},
    ]


def test_r3_uses_only_certain_links_awarded_a_year_before(db):
    found = findings(db, "R3")
    assert [finding["about"] for finding in found] == ["ONE 18/36"]
    # The 2026 grant is too recent to count; the 2025 grant is the evidence.
    assert evidence(db, found[0]["key"]) == [
        {"label": "ConditionReading", "key": "10001.*A|18/36@2026-11-26"},
        {"label": "Grant", "key": "3-99-0001-001-2025"},
        {"label": "WorkItem", "key": "3-99-0001-001-2025#1"},
    ]


def test_r4_grade_fell(db):
    found = findings(db, "R4")
    assert [(finding["about"], finding["detail"]) for finding in found] == [
        ("ONE 18/36", "Fell from FAIR (2026-10-29) to POOR (2026-11-26)."),
    ]


def test_r5_runway_vanished_and_possible_renumbering(db):
    found = {finding["about"]: finding["detail"] for finding in findings(db, "R5")}
    assert sorted(found) == ["NEW 02/20", "NEW 13/31"]
    assert "renumbered" not in found["NEW 02/20"]
    assert "first appears on 2026-11-26 as 14/32: it may have been renumbered" in found["NEW 13/31"]
    # GON 03/21 is gone too, but so is its airport: that is not this rule.


def test_r6_reads_the_findings_of_r1(db):
    found = findings(db, "R6")
    assert [finding["about"] for finding in found] == ["TEST COUNTY"]
    assert found[0]["detail"] == "2 runways of this owner break R1: NIL 01/19, NIL 10/28."
    assert evidence(db, found[0]["key"]) == [
        {"label": "Finding", "key": "R1:10003.*A|01/19@2026-11-26"},
        {"label": "Finding", "key": "R1:10003.*A|10/28@2026-11-26"},
    ]


# --- running the check again, and the honest report on the ontology ---------------------------

def test_check_can_run_again_without_doubling_findings(store_copy):
    quiet = lambda line: None
    first = check.check(store_copy, FIXTURES / "classes.yaml", paths.RULES, say=quiet)
    second = check.check(store_copy, FIXTURES / "classes.yaml", paths.RULES, say=quiet)
    assert first["rules"] == second["rules"]
    assert {row["key"]: row["findings"] for row in second["rules"]} == {"R1": 2, "R2": 1, "R3": 1, "R4": 1, "R5": 2, "R6": 1}


def test_check_reports_classes_without_a_definition(store_copy):
    lines = []
    report = check.check(store_copy, FIXTURES / "classes.yaml", paths.RULES, say=lines.append)
    assert len(report["missing_definitions"]) == 10
    assert "Airport" not in report["missing_definitions"]
    assert "Runway" not in report["missing_definitions"]
    assert "Sponsor" in report["missing_definitions"]
    text = "\n".join(lines)
    assert "classes with a definition written by the author: 2 of 12" in text


def test_check_never_writes_a_definition_itself(store_copy):
    check.check(store_copy, paths.CLASSES, paths.RULES, say=lambda line: None)
    db = graph.open_store(store_copy, read_only=True)
    try:
        stored = {row["label"]: row["definition"] for row in ontology.class_report(db)}
    finally:
        db.close()
    on_file = {entry["label"]: entry["definition"] for entry in ontology.load_classes(paths.CLASSES)[0]}
    assert stored == on_file


def test_check_reports_a_link_the_ontology_does_not_list(store_copy):
    # The test classes file leaves MAY_FUND out on purpose.
    report = check.check(store_copy, FIXTURES / "classes.yaml", paths.RULES, say=lambda line: None)
    assert [(row["from"], row["type"], row["to"]) for row in report["undeclared"]] == [("WorkItem", "MAY_FUND", "Runway")]
    # The real ontology file lists every link.
    report = check.check(store_copy, paths.CLASSES, paths.RULES, say=lambda line: None)
    assert report["undeclared"] == []
