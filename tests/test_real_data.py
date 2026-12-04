"""Checks on the real store that ships in the repository. Read-only: the file is never changed.

For the FAA cycle of 26 Nov 2026 the project plan measured, straight from APT_RWY.csv and
APT_BASE.csv: 23,215 runways, 7,480 of them at public-use facilities, 375 of those graded
POOR or FAILED. The graph must give the same three numbers. The other tests hold the cases
that were read by hand against the sources.
"""

from __future__ import annotations

import hashlib

import pytest

from ledger import ask, check, graph, paths

COUNTS = """
MATCH (:DataCycle {key: '2026-11-26'})<-[:IN_CYCLE]-(d:ConditionReading)<-[:HAS_READING]-(w:Runway)<-[:HAS_RUNWAY]-(a:Airport)
RETURN count(w) AS runways,
       count(CASE WHEN a.public_use THEN 1 END) AS public_use,
       count(CASE WHEN a.public_use AND d.grade IN ['POOR', 'FAILED'] THEN 1 END) AS poor_or_failed
"""

STATE = """
MATCH (i:WorkItem {key: $item})-[l:FUNDS|RULED_OUT|MAY_FUND]->(w:Runway)
RETURN w.name AS runway, type(l) AS link, l.basis AS basis ORDER BY runway, link
"""


@pytest.fixture(scope="module")
def real_store():
    if not paths.STORE.exists():
        pytest.skip("runway-ledger.rl is not here; run `ledger build` first")
    db = graph.open_store(paths.STORE, read_only=True)
    if graph.one(db, "MATCH (c:DataCycle {key: '2026-11-26'}) RETURN count(c) AS n") == 0:
        db.close()
        pytest.skip("the store does not hold the cycle of 2026-11-26")
    yield db
    db.close()


def rules_about(db, runway):
    return sorted(row["rule"] for row in graph.rows(
        db, "MATCH (:Runway {name: $name})<-[:ABOUT]-(:Finding)-[:FROM_RULE]->(r:Rule) RETURN DISTINCT r.key AS rule", {"name": runway}))


def test_the_three_numbers_of_the_26_nov_2026_cycle(real_store):
    row = real_store.execute(COUNTS).fetchone()
    assert dict(row) == {"runways": 23215, "public_use": 7480, "poor_or_failed": 375}


def test_every_runway_has_exactly_one_reading_per_cycle(real_store):
    doubled = graph.one(
        real_store,
        "MATCH (w:Runway)-[:HAS_READING]->(:ConditionReading)-[:IN_CYCLE]->(c:DataCycle) "
        "WITH w, c, count(*) AS n WHERE n > 1 RETURN count(*) AS doubled",
    )
    assert doubled == 0


def test_every_question_matches_its_checked_expected_answer():
    """All twelve questions carry an expected answer, checked by the author, and `ledger ask` matches each."""
    if not paths.STORE.exists():
        pytest.skip("runway-ledger.rl is not here; run `ledger build` first")
    said = []
    assert ask.ask(paths.STORE, paths.QUESTIONS, say=said.append) == 0
    assert said[-1].endswith("12 run. 12 have an expected answer, 12 of those match."), said[-1]


def test_the_national_plan_flag_matches_the_faa_count(real_store):
    row = real_store.execute(
        "MATCH (a:Airport {current: true, public_use: true}) RETURN count(a) AS public_use, count(CASE WHEN a.npias THEN 1 END) AS in_plan").fetchone()
    # The FAA says the national plan holds "nearly 3,300 public-use airports".
    assert dict(row) == {"public_use": 5156, "in_plan": 3289}


def test_the_faa_grant_file_names_no_runway(real_store):
    named = graph.one(
        real_store,
        "MATCH (i:WorkItem)-[:ON_ASSET]->(:AssetType {on_runway: true}) "
        "WHERE i.name =~ '.*[0-9]{1,2}[LRC]?[/-][0-9]{1,2}[LRC]?.*' RETURN count(i) AS n")
    assert named == 0


def test_the_headline_case_apple_valley(real_store):
    """APV 08/26 is last reported POOR. The one runway grant of the airport names 18/36.
    Read by hand on 27 Nov 2026 at https://www.usaspending.gov/award/ASST_NON_30600090142026_069 ."""
    assert [dict(row) for row in graph.rows(real_store, STATE, {"item": "3-06-0009-014-2026#1"})] == [
        {"runway": "APV 08/26", "link": "MAY_FUND", "basis": None},
        {"runway": "APV 08/26", "link": "RULED_OUT", "basis": "item sentence"},
        {"runway": "APV 18/36", "link": "FUNDS", "basis": "item sentence"},
        {"runway": "APV 18/36", "link": "MAY_FUND", "basis": None},
    ]
    quote = graph.one(real_store, "MATCH (:WorkItem {key: '3-06-0009-014-2026#1'})-[:EVIDENCED_BY]->(m:Mention) RETURN m.quote AS q")
    assert quote.startswith("THIS PROJECT REHABILITATES 6,500 FEET OF EXISTING PAVED RUNWAY 18/36")
    assert "R1" in rules_about(real_store, "APV 08/26")
    assert graph.one(real_store, "MATCH (:Runway {name: 'APV 08/26'})-[:HAS_READING]->(d)-[:IN_CYCLE]->(:DataCycle {latest: true}) RETURN d.remark AS r") == "LRG CRACKS, RAVELING."


def test_the_certain_contrast_k68(real_store):
    """K68 has one runway, and the record's sentence names it too."""
    links = [dict(row) for row in graph.rows(
        real_store, "MATCH (i:WorkItem)-[l:FUNDS]->(:Runway {name: 'K68 01/19'}) RETURN l.basis AS basis, count(*) AS n ORDER BY basis")]
    assert links and all(row["basis"] in ("item sentence", "grant text", "only runway") for row in links)
    assert graph.one(real_store, "MATCH (:WorkItem)-[l:RULED_OUT]->(:Runway {name: 'K68 01/19'}) RETURN count(l) AS n") == 0
    remark = graph.one(real_store, "MATCH (:Runway {name: 'K68 01/19'})-[:HAS_READING]->(d)-[:IN_CYCLE]->(:DataCycle {latest: true}) RETURN d.remark AS r")
    assert remark == "EXTENSIVE CRACKING WITH VEGETATION GROWING THROUGH."


def test_las_cruces_tells_its_true_story(real_store):
    """LRU 08/26: design funded in 2026 by a record that names 8/26; an earlier grant names 12/30;
    the inspector says the rebuild is planned; 04/22 is closed, so no rule looks at it."""
    assert [dict(row) for row in graph.rows(real_store, STATE, {"item": "3-35-0024-045-2026#1"})] == [
        {"runway": "LRU 04/22", "link": "MAY_FUND", "basis": None},
        {"runway": "LRU 04/22", "link": "RULED_OUT", "basis": "item sentence"},
        {"runway": "LRU 08/26", "link": "FUNDS", "basis": "item sentence"},
        {"runway": "LRU 08/26", "link": "MAY_FUND", "basis": None},
        {"runway": "LRU 12/30", "link": "MAY_FUND", "basis": None},
        {"runway": "LRU 12/30", "link": "RULED_OUT", "basis": "item sentence"},
    ]
    assert "R2" in rules_about(real_store, "LRU 08/26") and "R1" not in rules_about(real_store, "LRU 08/26")
    detail = graph.one(real_store, "MATCH (:Runway {name: 'LRU 08/26'})<-[:ABOUT]-(f:Finding)-[:FROM_RULE]->(:Rule {key: 'R2'}) RETURN f.detail AS d")
    assert "Likely design or one phase: the record speaks only of design." in detail
    remark = graph.one(real_store, "MATCH (:Runway {name: 'LRU 08/26'})-[:HAS_READING]->(d)-[:IN_CYCLE]->(:DataCycle {latest: true}) RETURN d.remark AS r")
    assert "PROJECTED PLANNED FOR FY27" in remark
    assert graph.one(real_store, "MATCH (w:Runway {name: 'LRU 04/22'}) RETURN w.closed AS c") is True
    assert rules_about(real_store, "LRU 04/22") == []


def test_a_runway_named_inside_a_state_block_grant_is_not_called_hidden(real_store):
    """Ennis, Texas (F41) 16/34: no grant row names the airport, the record of a Texas block grant does."""
    row = real_store.execute(
        "MATCH (g:Grant)-[:HAS_ITEM]->(i:WorkItem)-[l:FUNDS]->(:Runway {name: 'F41 16/34'}) "
        "RETURN g.key AS grant, g.block_grant AS block, l.basis AS basis").fetchone()
    assert dict(row) == {"grant": "3-48-SBGP-303-2026", "block": True, "basis": "grant text"}
    rules = rules_about(real_store, "F41 16/34")
    assert "R2" in rules and "R6" not in rules and "R4" not in rules


def test_each_poor_paved_public_runway_is_in_exactly_one_group(real_store):
    rows = [dict(row) for row in graph.rows(
        real_store,
        "MATCH (:DataCycle {latest: true})<-[:IN_CYCLE]-(d:ConditionReading)<-[:HAS_READING]-(w:Runway {kind: 'runway', paved: true})"
        "<-[:HAS_RUNWAY]-(a:Airport {public_use: true}) WHERE d.grade IN ['POOR', 'FAILED'] "
        "WITH w, a.status <> 'O' OR a.military OR w.closed AS left_out, "
        "size([(w)<-[:ABOUT]-(:Finding)-[:FROM_RULE]->(r:Rule) WHERE r.key IN ['R1', 'R2', 'R3', 'R4', 'R5', 'R6'] | r.key]) AS groups "
        "RETURN left_out, groups, count(*) AS runways ORDER BY left_out, groups",
    )]
    assert sum(row["runways"] for row in rows) == 232
    # A runway the rules look at is in one group; one they leave out is in none.
    assert all(row["groups"] == (0 if row["left_out"] else 1) for row in rows), rows


def test_no_money_reaches_a_runway_through_a_candidate_that_is_ruled_out(real_store):
    assert graph.one(real_store, "MATCH (i:WorkItem)-[:FUNDS]->(w:Runway)<-[:RULED_OUT]-(i) RETURN count(*) AS n") == 0
    assert graph.one(real_store, "MATCH (i:WorkItem)-[:RULED_OUT]->(w:Runway) WHERE NOT EXISTS { (i)-[:MAY_FUND]->(w) } RETURN count(*) AS n") == 0
    assert graph.one(real_store, "MATCH ()-[l:MAY_FUND]->() WHERE size(keys(l)) <> 1 RETURN count(l) AS n") == 0


def test_the_committed_store_passes_its_own_check_and_is_not_changed_by_it():
    if not paths.STORE.exists():
        pytest.skip("runway-ledger.rl is not here; run `ledger build` first")
    before = hashlib.sha256(paths.STORE.read_bytes()).hexdigest()
    report = check.check(paths.STORE, paths.CLASSES, paths.RULES, say=lambda line: None)
    assert report["ok"] is True, [row for row in report["rules"] if not row["same"]]
    assert hashlib.sha256(paths.STORE.read_bytes()).hexdigest() == before
    assert paths.STORE.stat().st_size < 40 * 1000 * 1000
