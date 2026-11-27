"""The graph built from the fixture world: the key rule, and FUNDS versus MAY_FUND."""

from __future__ import annotations

import shutil

import pytest

from ledger import graph, nasr
from tests.conftest import FIXTURES


def values(db, query, **params):
    return [next(iter(row.values())) for row in graph.rows(db, query, params)]


def test_counts_of_the_fixture_world(db):
    assert graph.one(db, "MATCH (a:Airport) RETURN count(a) AS n") == 7
    assert graph.one(db, "MATCH (w:Runway) RETURN count(w) AS n") == 13
    assert graph.one(db, "MATCH (d:ConditionReading) RETURN count(d) AS n") == 22
    assert graph.one(db, "MATCH (g:Grant) RETURN count(g) AS n") == 6
    assert values(db, "MATCH (c:DataCycle) RETURN c.key AS k ORDER BY k") == ["2026-10-29", "2026-11-26"]
    assert graph.one(db, "MATCH (:DataCycle {key: '2026-10-29'})-[:NEXT]->(c:DataCycle) RETURN c.latest AS latest") is True


# --- the key rule: SITE_NO alone is not unique ---------------------------------------------

def test_two_facilities_with_one_site_number_are_two_airports(db):
    rows = graph.rows(db, "MATCH (a:Airport {site_no: '10003.'}) RETURN a.key AS key, a.arpt_id AS code ORDER BY key")
    assert [dict(row) for row in rows] == [
        {"key": "10003.*A", "code": "NIL"},
        {"key": "10003.*H", "code": "HEL"},
    ]


def test_runways_hang_on_the_right_one_of_the_two(db):
    assert values(db, "MATCH (:Airport {key: '10003.*A'})-[:HAS_RUNWAY]->(w) RETURN w.rwy_id AS r ORDER BY r") == ["01/19", "05/23", "10/28"]
    assert values(db, "MATCH (:Airport {key: '10003.*H'})-[:HAS_RUNWAY]->(w) RETURN w.rwy_id AS r") == ["H1"]
    assert nasr.airport_key("10003.", "A") != nasr.airport_key("10003.", "H")


def test_the_same_key_twice_in_one_cycle_is_refused(tmp_path):
    shutil.copytree(FIXTURES / "cycles" / "2026-11-26", tmp_path / "cycle")
    path = tmp_path / "cycle" / "APT_BASE.csv"
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines + [lines[1]]) + "\n")
    with pytest.raises(nasr.NasrError, match="appears twice"):
        nasr.read_cycle(tmp_path / "cycle")


def test_the_store_refuses_a_second_airport_with_the_same_key(store_copy):
    import relate

    db = graph.open_store(store_copy)
    try:
        with pytest.raises(relate.Error):
            db.execute("CREATE (:Airport {key: '10003.*A', name: 'a copy'})")
    finally:
        db.close()


def test_an_airport_keeps_its_key_when_its_code_changes(db):
    row = db.execute("MATCH (a:Airport {key: '10005.*A'}) RETURN a.arpt_id AS code, a.former_ids AS former, a.current AS current").fetchone()
    assert dict(row) == {"code": "NEW", "former": ["OLD"], "current": True}
    # The grant still names the old code and is joined through it.
    row = db.execute("MATCH (g:Grant {key: '3-99-0005-001-2025'})-[:FOR_AIRPORT]->(a) RETURN a.key AS key, g.join_note AS note").fetchone()
    assert dict(row) == {"key": "10005.*A", "note": "joined by an earlier airport code"}


def test_a_state_block_grant_is_kept_but_not_joined(db):
    row = db.execute("MATCH (g:Grant {key: '3-99-SBGP-001-2025'}) RETURN g.joined AS joined, g.join_note AS note, COUNT { (g)-[:FOR_AIRPORT]->() } AS airports").fetchone()
    assert dict(row) == {"joined": False, "note": "state-wide or state block grant code", "airports": 0}


# --- FUNDS versus MAY_FUND ------------------------------------------------------------------

def test_one_runway_airport_gets_funds(db):
    links = graph.rows(
        db,
        "MATCH (i:WorkItem)-[l:FUNDS|MAY_FUND]->(w:Runway)<-[:HAS_RUNWAY]-(:Airport {arpt_id: 'ONE'}) "
        "RETURN i.key AS item, type(l) AS link, w.rwy_id AS runway ORDER BY item",
    )
    assert [dict(row) for row in links] == [
        {"item": "3-99-0001-001-2025#1", "link": "FUNDS", "runway": "18/36"},
        {"item": "3-99-0001-002-2026#1", "link": "FUNDS", "runway": "18/36"},
    ]


def test_a_helipad_is_never_a_candidate(db):
    assert graph.one(db, "MATCH (:WorkItem)-[l:FUNDS|MAY_FUND]->(:Runway {kind: 'helipad'}) RETURN count(l) AS n") == 0


def test_several_runway_airport_gets_may_fund_on_each(db):
    links = graph.rows(
        db,
        "MATCH (i:WorkItem)-[l:FUNDS|MAY_FUND]->(w:Runway)<-[:HAS_RUNWAY]-(:Airport {arpt_id: 'TWO'}) "
        "RETURN i.name AS item, type(l) AS link, w.rwy_id AS runway, l.candidates AS candidates ORDER BY item, runway",
    )
    assert [dict(row) for row in links] == [
        {"item": "Install Runway Lighting", "link": "MAY_FUND", "runway": "04/22", "candidates": 2},
        {"item": "Install Runway Lighting", "link": "MAY_FUND", "runway": "09/27", "candidates": 2},
        {"item": "Reseal/Resurface Runway", "link": "MAY_FUND", "runway": "04/22", "candidates": 2},
        {"item": "Reseal/Resurface Runway", "link": "MAY_FUND", "runway": "09/27", "candidates": 2},
    ]


def test_no_work_item_is_both_certain_and_maybe(db):
    both = graph.one(db, "MATCH (i:WorkItem) WHERE EXISTS { (i)-[:FUNDS]->() } AND EXISTS { (i)-[:MAY_FUND]->() } RETURN count(i) AS n")
    assert both == 0
    assert graph.one(db, "MATCH ()-[l:FUNDS]->() RETURN count(l) AS n") == 2
    assert graph.one(db, "MATCH ()-[l:MAY_FUND]->() RETURN count(l) AS n") == 4


def test_work_that_is_not_on_a_runway_has_no_link(db):
    unlinked = values(
        db,
        "MATCH (i:WorkItem) WHERE NOT EXISTS { (i)-[:FUNDS|MAY_FUND]->() } RETURN i.name AS name ORDER BY name",
    )
    assert unlinked == [
        "Acquire Snow Removal Equipment",
        "Obstruction Marking/Lighting/Removal",
        "Reconstruct Taxiway Lighting",
        "State Block Grant Program Nonprimary/Cargo/State Apportionment Allocation",
        "Update Airport Master Plan",
    ]


def test_work_item_points_at_its_verbs_and_asset(db):
    row = db.execute(
        "MATCH (i:WorkItem {key: '3-99-0002-001-2026#1'})-[:ON_ASSET]->(t:AssetType) "
        "RETURN t.name AS asset, t.runway_surface AS surface, "
        "COLLECT { MATCH (i)-[:OF_TYPE]->(v:WorkType) RETURN v.name ORDER BY v.name } AS verbs"
    ).fetchone()
    assert dict(row) == {"asset": "Runway", "surface": True, "verbs": ["Reseal", "Resurface"]}
    assert values(db, "MATCH (:WorkItem {name: 'Obstruction Marking/Lighting/Removal'})-[:OF_TYPE]->(v) RETURN v.name AS n") == ["Not stated"]


def test_readings_chain_through_the_cycles(db):
    chain = graph.rows(
        db,
        "MATCH (:Runway {name: 'ONE 18/36'})-[:HAS_READING]->(a:ConditionReading)-[:NEXT]->(b:ConditionReading) "
        "RETURN a.grade AS before, a.cycle AS first, b.grade AS after, b.cycle AS second",
    )
    assert [dict(row) for row in chain] == [{"before": "FAIR", "first": "2026-10-29", "after": "POOR", "second": "2026-11-26"}]


def test_every_node_points_at_its_class(db):
    assert graph.one(db, "MATCH (n) WHERE NOT n:Class AND NOT EXISTS { (n)-[:IS_A]->(:Class) } RETURN count(n) AS n") == 0
    assert graph.one(db, "MATCH (:Runway)-[:IS_A]->(c:Class) RETURN DISTINCT c.key AS k") == "Runway"
