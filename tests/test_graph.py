"""The graph built from the fixture world: the key rule, the three money links, and the graph type."""

from __future__ import annotations

import shutil

import pytest
import relate

from ledger import graph, nasr, ontology
from tests.conftest import CLASSES, FIXTURES


def values(db, query, **params):
    return [next(iter(row.values())) for row in graph.rows(db, query, params)]


def records(db, query, **params):
    return [dict(row) for row in graph.rows(db, query, params)]


def test_counts_of_the_fixture_world(db):
    assert graph.one(db, "MATCH (a:Airport) RETURN count(a) AS n") == 15
    assert graph.one(db, "MATCH (w:Runway) RETURN count(w) AS n") == 22
    assert graph.one(db, "MATCH (d:ConditionReading) RETURN count(d) AS n") == 40
    assert graph.one(db, "MATCH (g:Grant) RETURN count(g) AS n") == 10
    assert values(db, "MATCH (c:DataCycle) RETURN c.key AS k ORDER BY k") == ["2026-10-29", "2026-11-26"]
    assert graph.one(db, "MATCH (:DataCycle {key: '2026-10-29'})-[:NEXT_CYCLE]->(c:DataCycle) RETURN c.latest AS latest") is True


# --- the key rule: SITE_NO alone is not unique ---------------------------------------------

def test_two_facilities_with_one_site_number_are_two_airports(db):
    rows = records(db, "MATCH (a:Airport {site_no: '10003.'}) RETURN a.key AS key, a.arpt_id AS code ORDER BY key")
    assert rows == [{"key": "10003.*A", "code": "NIL"}, {"key": "10003.*H", "code": "HEL"}]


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


def test_the_store_refuses_a_second_airport_with_the_same_key(memory):
    with pytest.raises(relate.Error):
        memory.execute("CREATE (:Airport {key: '10003.*A', name: 'a copy'})")


def test_an_airport_keeps_its_key_when_its_code_changes(db):
    row = db.execute("MATCH (a:Airport {key: '10005.*A'}) RETURN a.arpt_id AS code, a.former_ids AS former, a.current AS current").fetchone()
    assert dict(row) == {"code": "NEW", "former": ["OLD"], "current": True}
    # The grant still names the old code and is joined through it.
    row = db.execute("MATCH (g:Grant {key: '3-99-0005-001-2025'})-[:FOR_AIRPORT]->(a) RETURN a.key AS key, g.join_note AS note").fetchone()
    assert dict(row) == {"key": "10005.*A", "note": "joined by an earlier airport code"}


# --- the graph type: the engine itself refuses a wrong link -----------------------------------

def test_the_engine_refuses_a_money_link_that_does_not_start_at_a_work_item(memory):
    with pytest.raises(relate.Error, match="expected WorkItem"):
        memory.execute("MATCH (g:Grant {key: '3-99-0002-001-2026'}), (w:Runway {name: 'TWO 09/27'}) CREATE (g)-[:FUNDS {basis: 'wrong'}]->(w)")
    with pytest.raises(relate.Error, match="expected Runway"):
        memory.execute("MATCH (i:WorkItem {key: '3-99-0002-001-2026#1'}), (a:Airport {arpt_id: 'TWO'}) CREATE (i)-[:RULED_OUT]->(a)")
    with pytest.raises(relate.Error, match="expected Runway"):
        memory.execute("MATCH (m:Mention), (a:Airport {arpt_id: 'TWO'}) WITH m, a LIMIT 1 CREATE (m)-[:NAMES]->(a)")
    # Nothing was written by the refused statements.
    assert graph.one(memory, "MATCH (:Grant)-[l:FUNDS]->() RETURN count(l) AS n") == 0


def test_a_link_type_with_several_ends_is_checked_at_the_end_they_share(memory):
    # BECAUSE_OF always starts at a Finding; what it points at varies, so that end is open.
    with pytest.raises(relate.Error, match="expected Finding"):
        memory.execute("MATCH (g:Grant), (w:Runway) WITH g, w LIMIT 1 CREATE (g)-[:BECAUSE_OF]->(w)")
    # FROM_FILE always ends at a SourceFile.
    with pytest.raises(relate.Error, match="expected SourceFile"):
        memory.execute("MATCH (c:DataCycle), (w:Runway) WITH c, w LIMIT 1 CREATE (c)-[:FROM_FILE]->(w)")


def test_the_graph_type_is_made_from_the_classes_file():
    classes, links = ontology.load_classes(CLASSES)
    elements = {element["type"]: element for element in graph.graph_type(links)}
    assert elements["FUNDS"]["element"] == "(:WorkItem)-[:FUNDS =>]->(:Runway)"
    assert elements["FUNDS"]["enforced"] == "both ends"
    assert elements["BECAUSE_OF"]["element"] == "(:Finding)-[:BECAUSE_OF =>]->()"
    assert elements["BECAUSE_OF"]["enforced"] == "the start"
    assert elements["FROM_FILE"]["element"] == "()-[:FROM_FILE =>]->(:SourceFile)"
    assert elements["FROM_FILE"]["enforced"] == "the end"


def test_the_graph_type_is_in_the_store_and_the_keys_are_still_unique(db):
    spec = graph.current_graph_type(db).replace("`", "")
    assert "(:WorkItem)-[:FUNDS =>]->(:Runway)" in spec
    assert "(:WorkItem)-[:RULED_OUT =>]->(:Runway)" in spec
    assert "(:Mention)-[:NAMES =>]->(:Runway)" in spec
    # ADD was used, not SET: the uniqueness constraints are still there.
    unique = values(db, "SHOW CONSTRAINTS YIELD name, type WHERE type = 'NODE_PROPERTY_UNIQUENESS' RETURN name ORDER BY name")
    assert "airport_key" in unique and "runway_key" in unique and len(unique) == len(graph.LABELS)


def test_no_node_carries_a_padding_link_to_its_class(db):
    assert graph.one(db, "MATCH ()-[l:IS_A]->() RETURN count(l) AS n") == 0
    assert graph.one(db, "MATCH (:Class)-[l]->() RETURN count(l) AS n") == 0
    # A Class node holds a definition and nothing else points at it but its rules.
    assert values(db, "MATCH (x)-[l]->(:Class) RETURN DISTINCT labels(x)[0] + ' ' + type(l) AS k") == ["Rule APPLIES_TO"]


# --- candidates, straight from the FAA files --------------------------------------------------

def test_every_runway_work_item_points_at_each_runway_of_its_airport(db):
    links = records(
        db,
        "MATCH (i:WorkItem)-[l:MAY_FUND]->(w:Runway) "
        "RETURN i.key AS item, w.name AS runway, l.candidates AS candidates ORDER BY item, runway",
    )
    assert links == [
        {"item": "3-99-0001-001-2025#1", "runway": "ONE 18/36", "candidates": 1},
        {"item": "3-99-0001-002-2026#1", "runway": "ONE 18/36", "candidates": 1},
        {"item": "3-99-0002-001-2026#1", "runway": "TWO 04/22", "candidates": 2},
        {"item": "3-99-0002-001-2026#1", "runway": "TWO 09/27", "candidates": 2},
        {"item": "3-99-0002-001-2026#2", "runway": "TWO 04/22", "candidates": 2},
        {"item": "3-99-0002-001-2026#2", "runway": "TWO 09/27", "candidates": 2},
        {"item": "3-99-0005-002-2026#1", "runway": "NEW 14/32", "candidates": 1},
        {"item": "3-99-0014-001-2026#1", "runway": "IMP 15/33", "candidates": 1},
        {"item": "3-99-0015-001-2026#1", "runway": "UNK 02/20", "candidates": 2},
        {"item": "3-99-0015-001-2026#1", "runway": "UNK 11/29", "candidates": 2},
    ]


def test_a_helipad_and_a_runway_that_is_gone_are_never_candidates(db):
    assert graph.one(db, "MATCH (:WorkItem)-[l:MAY_FUND|FUNDS|RULED_OUT]->(:Runway {kind: 'helipad'}) RETURN count(l) AS n") == 0
    assert graph.one(db, "MATCH (:WorkItem)-[l:MAY_FUND|FUNDS|RULED_OUT]->(:Runway {current: false}) RETURN count(l) AS n") == 0


def test_a_candidate_link_carries_no_verdict(db):
    # MAY_FUND is never edited: the only property it has is the size of its candidate set.
    assert values(db, "MATCH ()-[l:MAY_FUND]->() UNWIND keys(l) AS k RETURN DISTINCT k") == ["candidates"]


# --- what the award record says ---------------------------------------------------------------

def test_a_mention_holds_the_sentence_as_written_and_the_words_read_out_of_it(db):
    row = db.execute(
        "MATCH (g:Grant {key: '3-99-0002-001-2026'})-[:DESCRIBED_BY]->(r:AwardRecord)-[:HAS_MENTION]->(m:Mention) "
        "RETURN r.key AS record, r.url AS url, r.pays_for AS pays_for, m.key AS key, m.quote AS quote, "
        "m.designators AS designators, m.verbs AS verbs, m.kinds AS kinds, m.surfaces AS surfaces, "
        "m.feet AS feet, m.unmatched AS unmatched, m.phase AS phase"
    ).fetchone()
    assert dict(row) == {
        "record": "ASST_NON_39900020012026_069",
        "url": "https://www.usaspending.gov/award/ASST_NON_39900020012026_069",
        "pays_for": "construction",
        "key": "ASST_NON_39900020012026_069#1",
        "quote": "THIS PROJECT RESEALS 3,000 FEET OF EXISTING RUNWAY 4/22 PAVEMENT AT A NONPRIMARY AIRPORT TO EXTEND ITS USEFUL LIFE",
        "designators": ["4/22"], "verbs": ["RESEALS"], "kinds": ["surface"], "surfaces": [],
        "feet": 3000, "unmatched": None,
        "phase": "THIS GRANT FUNDS THE FINAL PHASE, WHICH CONSISTS OF CONSTRUCTION",
    }


def test_the_load_ties_no_sentence_to_a_work_item_the_rule_does(memory):
    """The load writes the words. The link from a work item to its sentence is made by rule V1."""
    made = records(memory, "MATCH (:WorkItem)-[e:EVIDENCED_BY]->(:Mention) RETURN e.rule AS rule, e.basis AS basis, count(*) AS links ORDER BY basis")
    assert made == [{"rule": "V1", "basis": "grant text", "links": 2}, {"rule": "V1", "basis": "item sentence", "links": 4}]
    # The two word lists the rule compares are in the graph, on the nodes the work item points at.
    assert values(memory, "MATCH (v:WorkType {key: 'Reseal'}) RETURN v.stems") == [["RESEAL", "RESURFAC", "SEAL"]]
    assert values(memory, "MATCH (t:AssetType {key: 'Runway Lighting'}) RETURN t.kinds") == [["lighting"]]
    # Take every such link away and run the stored Cypher of V1 alone: the same links come back.
    memory.execute("MATCH ()-[e:EVIDENCED_BY]->() DELETE e")
    assert values(memory, "MATCH ()-[e:EVIDENCED_BY]->() RETURN count(e)") == [0]
    memory.execute(values(memory, "MATCH (r:Rule {key: 'V1'}) RETURN r.cypher")[0], {"rule": "V1"})
    assert records(memory, "MATCH (:WorkItem)-[e:EVIDENCED_BY]->(:Mention) RETURN e.rule AS rule, e.basis AS basis, count(*) AS links ORDER BY basis") == made


def test_a_mention_names_the_runway_and_the_work_item_points_at_the_mention(db):
    rows = records(
        db,
        "MATCH (i:WorkItem)-[e:EVIDENCED_BY]->(m:Mention)-[n:NAMES]->(w:Runway) "
        "RETURN i.key AS item, e.basis AS basis, n.as_written AS written, w.name AS runway, w.current AS current ORDER BY item",
    )
    assert rows == [
        {"item": "3-98-SBGP-002-2026#1", "basis": "grant text", "written": "16/34", "runway": "BLN 16/34", "current": True},
        {"item": "3-99-0001-001-2025#1", "basis": "item sentence", "written": "18/36", "runway": "ONE 18/36", "current": True},
        {"item": "3-99-0002-001-2026#1", "basis": "item sentence", "written": "4/22", "runway": "TWO 04/22", "current": True},
        # The lighting item has no sentence of its own: the basis is the weaker 'grant text'.
        {"item": "3-99-0002-001-2026#2", "basis": "grant text", "written": "4/22", "runway": "TWO 04/22", "current": True},
        # The text names a runway the register no longer lists. The Mention stays in the graph.
        {"item": "3-99-0005-002-2026#1", "basis": "item sentence", "written": "13/31", "runway": "NEW 13/31", "current": False},
        {"item": "3-99-0014-001-2026#1", "basis": "item sentence", "written": "15/33", "runway": "IMP 15/33", "current": True},
    ]


def test_a_grant_with_no_record_has_no_award_node(db):
    assert graph.one(db, "MATCH (g:Grant {key: '3-99-0015-001-2026'}) RETURN COUNT { (g)-[:DESCRIBED_BY]->() } AS n") == 0
    assert graph.one(db, "MATCH (a:AwardRecord) RETURN count(a) AS n") == 6


# --- the verdicts the graph derives ------------------------------------------------------------

def test_funds_links_carry_their_basis_and_the_rule_that_made_them(db):
    links = records(
        db,
        "MATCH (i:WorkItem)-[l:FUNDS]->(w:Runway) "
        "RETURN i.key AS item, w.name AS runway, l.basis AS basis, l.rule AS rule ORDER BY item",
    )
    assert links == [
        {"item": "3-98-SBGP-002-2026#1", "runway": "BLN 16/34", "basis": "grant text", "rule": "V3"},
        {"item": "3-99-0001-001-2025#1", "runway": "ONE 18/36", "basis": "item sentence", "rule": "V2"},
        {"item": "3-99-0001-002-2026#1", "runway": "ONE 18/36", "basis": "only runway", "rule": "V4"},
        {"item": "3-99-0002-001-2026#1", "runway": "TWO 04/22", "basis": "item sentence", "rule": "V2"},
        {"item": "3-99-0002-001-2026#2", "runway": "TWO 04/22", "basis": "grant text", "rule": "V3"},
        # The text names 13/31, which is gone. The link rests on 'only runway': an inference.
        {"item": "3-99-0005-002-2026#1", "runway": "NEW 14/32", "basis": "only runway", "rule": "V4"},
        {"item": "3-99-0014-001-2026#1", "runway": "IMP 15/33", "basis": "item sentence", "rule": "V2"},
    ]


def test_the_runway_the_sentence_does_not_name_is_ruled_out(db):
    links = records(
        db,
        "MATCH (i:WorkItem)-[l:RULED_OUT]->(w:Runway) RETURN i.key AS item, w.name AS runway, l.basis AS basis, l.rule AS rule",
    )
    assert links == [{"item": "3-99-0002-001-2026#1", "runway": "TWO 09/27", "basis": "item sentence", "rule": "V5"}]


def test_the_weaker_grant_text_rules_nothing_out(db):
    # The lighting item FUNDS 04/22 by the grant text. 09/27 stays its candidate.
    state = records(
        db,
        "MATCH (i:WorkItem {key: '3-99-0002-001-2026#2'})-[l]->(w:Runway) RETURN type(l) AS link, w.rwy_id AS runway ORDER BY link, runway",
    )
    assert state == [
        {"link": "FUNDS", "runway": "04/22"}, {"link": "MAY_FUND", "runway": "04/22"}, {"link": "MAY_FUND", "runway": "09/27"},
    ]


def test_no_work_item_both_funds_and_rules_out_one_runway(db):
    assert graph.one(db, "MATCH (i:WorkItem)-[:FUNDS]->(w:Runway)<-[:RULED_OUT]-(i) RETURN count(*) AS n") == 0


def test_work_that_is_not_on_a_runway_has_no_link_to_a_runway(db):
    unlinked = values(
        db,
        "MATCH (i:WorkItem) WHERE NOT EXISTS { (i)-[:FUNDS|MAY_FUND|RULED_OUT]->() } RETURN i.name AS name ORDER BY name",
    )
    assert unlinked == [
        "Acquire Snow Removal Equipment",
        "Obstruction Marking/Lighting/Removal",
        "Reconstruct Taxiway Lighting",
        # Runway work inside a state block grant that names no airport: no link, to no runway.
        "Rehabilitate Runway",
        "State Block Grant Program Nonprimary/Cargo/State Apportionment Allocation",
        "Update Airport Master Plan",
    ]


# --- state block grants -----------------------------------------------------------------------

def test_a_state_block_grant_gets_one_link_to_its_state_and_none_to_an_airport(db):
    rows = records(
        db,
        "MATCH (g:Grant {block_grant: true}) RETURN g.key AS key, g.joined AS joined, "
        "[(g)-[:FOR_STATE]->(s:State) | s.key] AS states, COUNT { (g)-[:FOR_AIRPORT]->() } AS airports ORDER BY key",
    )
    assert rows == [
        {"key": "3-98-SBGP-001-2025", "joined": False, "states": ["BG"], "airports": 0},
        {"key": "3-98-SBGP-002-2026", "joined": False, "states": ["BG"], "airports": 0},
    ]
    assert graph.one(db, "MATCH (s:State {key: 'BG'}) RETURN s.block_grant AS b") is True
    assert graph.one(db, "MATCH (s:State {key: 'TS'}) RETURN s.block_grant AS b") is False


def test_a_block_grant_record_that_names_an_airport_names_its_runway(db):
    row = db.execute(
        "MATCH (:Grant {key: '3-98-SBGP-002-2026'})-[:DESCRIBED_BY]->(r:AwardRecord)-[n:NAMES_AIRPORT]->(a:Airport) "
        "MATCH (r)-[:HAS_MENTION]->(:Mention)-[:NAMES]->(w:Runway) RETURN a.arpt_id AS airport, n.as_written AS written, w.name AS runway"
    ).fetchone()
    assert dict(row) == {"airport": "BLN", "written": "BLN", "runway": "BLN 16/34"}
    # The other block grant names no airport, so nothing links it to one.
    assert graph.one(db, "MATCH (:Grant {key: '3-98-SBGP-001-2025'})-[:DESCRIBED_BY]->(r) RETURN COUNT { (r)-[:NAMES_AIRPORT]->() } AS n") == 0


# --- owners: one node for two spellings --------------------------------------------------------

def test_two_spellings_that_meet_at_an_airport_point_at_one_owner(db):
    rows = records(
        db,
        "MATCH (s:Sponsor)-[l:SAME_AS|MAY_BE_SAME]->(o:Owner) "
        "RETURN o.name AS owner, s.name AS spelling, type(l) AS link, l.basis AS basis, l.airports AS airports ORDER BY owner, spelling",
    )
    assert rows == [
        {"owner": "CITY OF OLDHAM", "spelling": "CITY OF OLDHAM", "link": "SAME_AS", "basis": "the spelling on the FAA record", "airports": None},
        # Only the word OLDHAM is shared: a candidate, with the airport where they meet as the evidence.
        {"owner": "CITY OF OLDHAM", "spelling": "Oldham Airport Board", "link": "MAY_BE_SAME",
         "basis": "they meet at an airport, the words differ", "airports": ["NEW"]},
        {"owner": "TEST COUNTY", "spelling": "County of Test", "link": "SAME_AS", "basis": "all distinctive words match", "airports": ["IMP"]},
        {"owner": "TEST COUNTY", "spelling": "TEST COUNTY", "link": "SAME_AS", "basis": "the spelling on the FAA record", "airports": None},
        {"owner": "UNKNOWNVILLE ARPT AUTH", "spelling": "UNKNOWNVILLE ARPT AUTH", "link": "SAME_AS", "basis": "the spelling on the FAA record", "airports": None},
        {"owner": "UNKNOWNVILLE ARPT AUTH", "spelling": "Unknownville Airport Authority", "link": "SAME_AS",
         "basis": "all distinctive words match", "airports": ["UNK"]},
    ]


def test_a_spelling_shared_by_owner_and_recipient_needs_no_owner_node(db):
    # 'City of Oneville' and 'CITY OF ONEVILLE' are one Sponsor node already.
    assert graph.one(db, "MATCH (s:Sponsor {key: 'CITY OF ONEVILLE|TS'}) RETURN COUNT { (s)-[:SAME_AS|MAY_BE_SAME]->() } AS n") == 0
    assert graph.one(db, "MATCH (o:Owner) RETURN count(o) AS n") == 3


# --- sources and readings ---------------------------------------------------------------------

def test_each_source_file_is_a_node_with_its_address_and_checksum(db):
    files = records(db, "MATCH (f:SourceFile) RETURN f.key AS file, f.kind AS kind, size(f.sha256) AS digest, f.fetched IS NOT NULL AS dated ORDER BY file")
    assert [row["file"] for row in files] == [
        "26_Nov_2026_APT_CSV.zip", "29_Oct_2026_APT_CSV.zip", "FY2025-AIP-grants.xlsx", "FY2026-AIP-grants.xlsx", "awards.jsonl"]
    assert all(row["digest"] == 64 and row["dated"] for row in files)
    assert graph.one(db, "MATCH (f:SourceFile {key: '26_Nov_2026_APT_CSV.zip'}) RETURN f.url AS url").endswith("/extra/26_Nov_2026_APT_CSV.zip")


def test_source_files_are_linked_from_cycles_years_and_records_only(db):
    kinds = records(db, "MATCH (x)-[:FROM_FILE]->(:SourceFile) RETURN labels(x)[0] AS label, count(*) AS links ORDER BY label")
    assert kinds == [{"label": "AwardRecord", "links": 6}, {"label": "DataCycle", "links": 2}, {"label": "FiscalYear", "links": 2}]
    # A finding can still be walked back to the file its reading came from.
    path = db.execute(
        "MATCH p = (:Finding {key: 'R1:10002.*A|09/27@2026-11-26'})-[:BECAUSE_OF]->(:ConditionReading)-[:IN_CYCLE]->(:DataCycle)"
        "-[:FROM_FILE]->(f:SourceFile) RETURN f.key AS file").fetchone()
    assert path["file"] == "26_Nov_2026_APT_CSV.zip"


def test_one_fact_has_one_encoding(db):
    # The cycle of a reading is its IN_CYCLE link; the year of a grant is its IN_YEAR link.
    assert graph.one(db, "MATCH (d:ConditionReading) WHERE d.cycle IS NOT NULL RETURN count(d) AS n") == 0
    assert graph.one(db, "MATCH (g:Grant) WHERE g.fiscal_year IS NOT NULL RETURN count(g) AS n") == 0
    assert graph.one(db, "MATCH (a:Airport) WHERE a.state IS NOT NULL RETURN count(a) AS n") == 0
    assert graph.one(db, "MATCH (g:Grant) WHERE NOT EXISTS { (g)-[:IN_YEAR]->(:FiscalYear) } RETURN count(g) AS n") == 0
    assert values(db, "MATCH (y:FiscalYear) RETURN y.key AS k ORDER BY k") == ["FY2025", "FY2026"]


def test_work_item_points_at_its_verbs_and_asset(db):
    row = db.execute(
        "MATCH (i:WorkItem {key: '3-99-0002-001-2026#1'})-[:ON_ASSET]->(t:AssetType) "
        "RETURN t.name AS asset, t.runway_surface AS surface, "
        "COLLECT { MATCH (i)-[:OF_TYPE]->(v:WorkType) RETURN v.name ORDER BY v.name } AS verbs"
    ).fetchone()
    assert dict(row) == {"asset": "Runway", "surface": True, "verbs": ["Reseal", "Resurface"]}
    assert values(db, "MATCH (:WorkItem {name: 'Obstruction Marking/Lighting/Removal'})-[:OF_TYPE]->(v) RETURN v.name AS n") == ["Not stated"]


def test_readings_chain_through_the_cycles_and_carry_the_remark(db):
    chain = records(
        db,
        "MATCH (:Runway {name: 'ONE 18/36'})-[:HAS_READING]->(a:ConditionReading)-[:NEXT]->(b:ConditionReading) "
        "RETURN a.grade AS before, a.inspected AS seen_before, b.grade AS after, b.inspected AS seen_after, b.remark AS remark",
    )
    assert chain == [{"before": "FAIR", "seen_before": "2025-11-01", "after": "POOR", "seen_after": "2026-11-10",
                      "remark": "EXTENSIVE CRACKING WITH VEGETATION GROWING THROUGH."}]


def test_the_reading_history_is_one_bounded_walk(db):
    from ledger import why

    row = db.execute(why.READING_WALK, {"runway": "10001.*A|18/36"}).fetchone()
    assert [reading["grade"] for reading in row["readings"]] == ["FAIR", "POOR"]
    assert [reading["cycle"] for reading in row["readings"]] == ["2026-10-29", "2026-11-26"]
    assert "{0,40}" in why.READING_WALK


def test_a_locked_store_is_reported_plainly(store_copy):
    writer = graph.open_store(store_copy)
    try:
        with pytest.raises(graph.StoreError, match="in use by another program"):
            graph.open_store(store_copy, read_only=True)
    finally:
        writer.close()
