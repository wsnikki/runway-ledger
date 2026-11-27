"""The rules on the fixture world: each finding, the retraction of a verdict, and `ledger check`."""

from __future__ import annotations

import hashlib
from pathlib import Path

from ledger import check, derive, graph, ontology, paths
from tests.conftest import CLASSES, build_world, quiet

FORBIDDEN = ("unsafe", "dangerous", "neglected", "ignored")


def findings(db, rule):
    return [dict(row) for row in graph.rows(
        db,
        "MATCH (:Rule {key: $rule})<-[:FROM_RULE]-(f:Finding)-[:ABOUT]->(s) "
        "RETURN f.key AS key, s.name AS about, f.at AS at, f.detail AS detail ORDER BY key",
        {"rule": rule},
    )]


def evidence(db, key):
    return [dict(row) for row in graph.rows(
        db,
        "MATCH (:Finding {key: $key})-[:BECAUSE_OF]->(e) RETURN labels(e)[0] AS label, e.key AS key ORDER BY label, key",
        {"key": key},
    )]


def about(db, rule):
    return [finding["about"] for finding in findings(db, rule)]


def state_of(db, item, runway):
    """The links from one work item to one runway."""
    return sorted(row["link"] for row in graph.rows(
        db, "MATCH (:WorkItem {key: $item})-[l]->(:Runway {name: $runway}) RETURN type(l) AS link", {"item": item, "runway": runway}))


def digest(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# --- R1, the headline rule, end to end ------------------------------------------------------------

def test_r1_the_money_went_to_the_other_runway(db):
    found = findings(db, "R1")
    assert [finding["about"] for finding in found] == ["TWO 09/27"]
    assert found[0]["key"] == "R1:10002.*A|09/27@2026-11-26"
    assert found[0]["detail"] == (
        "POOR on 2026-11-26. TWO got runway surface money: 1 work item(s) in 1 grant(s). "
        "The award record names runway 04/22, not 09/27. This runway is the main runway (the longest)."
    )


def test_r1_finding_cites_its_own_sentence(db):
    key = "R1:10002.*A|09/27@2026-11-26"
    row = db.execute(
        "MATCH (r:Rule)<-[:FROM_RULE]-(f:Finding {key: $key})-[:ABOUT]->(w:Runway)<-[:HAS_RUNWAY]-(a:Airport) "
        "RETURN r.key AS rule, w.key AS runway, a.arpt_id AS airport", {"key": key}).fetchone()
    assert dict(row) == {"rule": "R1", "runway": "10002.*A|09/27", "airport": "TWO"}
    # The evidence: the reading, the grant, the work item, the quoted sentence, and the runway it names.
    assert evidence(db, key) == [
        {"label": "ConditionReading", "key": "10002.*A|09/27@2026-11-26"},
        {"label": "Grant", "key": "3-99-0002-001-2026"},
        {"label": "Mention", "key": "ASST_NON_39900020012026_069#1"},
        {"label": "Runway", "key": "10002.*A|04/22"},
        {"label": "WorkItem", "key": "3-99-0002-001-2026#1"},
    ]
    quote = graph.one(db, "MATCH (:Finding {key: $key})-[:BECAUSE_OF]->(m:Mention) RETURN m.quote AS quote", {"key": key})
    assert "RUNWAY 4/22" in quote


def test_r1_rule_node_holds_its_own_cypher(db):
    row = db.execute("MATCH (r:Rule {key: 'R1'})-[:APPLIES_TO]->(c:Class) RETURN r.cypher AS cypher, r.match AS match, r.slug AS slug, r.kind AS kind, c.key AS about").fetchone()
    assert row["slug"] == "money-went-to-another-runway"
    assert row["about"] == "Runway" and row["kind"] == "finding"
    assert "RULED_OUT" in row["match"]
    assert "CREATE (f)-[:BECAUSE_OF]->(e)" in row["cypher"] and "CREATE" not in row["match"]
    verdict = db.execute("MATCH (r:Rule {slug: 'ruled-out-by-item-sentence'}) RETURN r.key AS key, r.kind AS kind, r.cypher AS cypher").fetchone()
    assert verdict["key"] == "V5" and verdict["kind"] == "verdict" and "CREATE (i)-[:RULED_OUT" in verdict["cypher"]
    # The match of a work item to its sentence is a rule too, and it runs first.
    match = db.execute("MATCH (r:Rule {key: 'V1'}) RETURN r.slug AS slug, r.order AS place, r.cypher AS cypher").fetchone()
    assert match["slug"] == "sentence-of-the-work-item" and match["place"] == 1
    assert "CREATE (i)-[:EVIDENCED_BY" in match["cypher"]


# --- retract the evidence, and the verdict changes ------------------------------------------------

def test_retracting_the_sentence_turns_ruled_out_back_into_a_candidate(memory):
    item = "3-99-0002-001-2026#1"
    assert state_of(memory, item, "TWO 09/27") == ["MAY_FUND", "RULED_OUT"]
    assert state_of(memory, item, "TWO 04/22") == ["FUNDS", "MAY_FUND"]
    assert about(memory, "R1") == ["TWO 09/27"]
    assert "TWO 09/27" not in about(memory, "R3")

    # Take away the quoted sentence. Nothing else is touched.
    memory.execute("MATCH (m:Mention {key: 'ASST_NON_39900020012026_069#1'}) DETACH DELETE m")
    results = derive.derive(memory)

    # The verdicts that rested on it are gone: both runways are plain candidates again.
    assert state_of(memory, item, "TWO 09/27") == ["MAY_FUND"]
    assert state_of(memory, item, "TWO 04/22") == ["MAY_FUND"]
    # And the finding about the runway changed with them.
    assert about(memory, "R1") == []
    assert "TWO 09/27" in about(memory, "R3")
    detail = [finding["detail"] for finding in findings(memory, "R3") if finding["about"] == "TWO 09/27"][0]
    assert "may have paid for this runway or for another one" in detail
    made = {row["key"]: row["made"] for row in results}
    # No sentence of that record is left, so V1 ties nothing to its two work items, and V5 rules nothing out.
    assert made["V5"] == 0 and made["R1"] == 0 and made["V2"] == 2 and made["V1"] == 4


def test_a_sentence_with_more_feet_than_the_runway_is_long_rules_nothing_out(memory):
    item = "3-99-0002-001-2026#1"
    # Runway 04/22 is 3,000 feet long. A sentence about 7,000 feet of it may cover more than it names.
    memory.execute("MATCH (m:Mention {key: 'ASST_NON_39900020012026_069#1'}) SET m.feet = 7000")
    derive.derive(memory)
    assert state_of(memory, item, "TWO 04/22") == ["FUNDS", "MAY_FUND"]
    assert state_of(memory, item, "TWO 09/27") == ["MAY_FUND"]
    assert about(memory, "R1") == []
    detail = [finding["detail"] for finding in findings(memory, "R3") if finding["about"] == "TWO 09/27"][0]
    assert "names another runway, but not in a way that rules this one out" in detail


def test_a_sentence_that_differs_from_the_register_on_length_and_surface_rules_nothing_out(memory):
    item = "3-99-0002-001-2026#1"
    sentence = "MATCH (m:Mention {key: 'ASST_NON_39900020012026_069#1'}) "
    memory.execute("MATCH (w:Runway {name: 'TWO 04/22'}) SET w.surface = 'ASPH'")
    # One difference is not enough: records often say CONCRETE of an asphalt runway of the right length.
    memory.execute(sentence + "SET m.surfaces = ['CONCRETE']")
    derive.derive(memory)
    assert state_of(memory, item, "TWO 09/27") == ["MAY_FUND", "RULED_OUT"]
    # More feet than the register gives the runway, and another surface: it may not be that runway.
    memory.execute(sentence + "SET m.feet = 3100")
    derive.derive(memory)
    assert state_of(memory, item, "TWO 04/22") == ["FUNDS", "MAY_FUND"]
    assert state_of(memory, item, "TWO 09/27") == ["MAY_FUND"]
    assert about(memory, "R1") == []
    detail = [finding["detail"] for finding in findings(memory, "R3") if finding["about"] == "TWO 09/27"][0]
    assert "Check: the award record names another runway, with more feet than the register gives that runway and another surface" in detail
    # "ASPHALT CONCRETE" is asphalt: one of the two words is the register's own.
    memory.execute(sentence + "SET m.surfaces = ['ASPHALT', 'CONCRETE']")
    derive.derive(memory)
    assert state_of(memory, item, "TWO 09/27") == ["MAY_FUND", "RULED_OUT"]


def test_land_is_not_pavement(memory):
    # ONE 18/36 is POOR, and a 2024 grant names it. As built, its record speaks of design.
    assert about(memory, "R7") == ["ONE 18/36"]
    memory.execute("MATCH (r:AwardRecord {key: 'ASST_NON_39900010012025_069'}) SET r.pays_for = 'land acquisition'")
    derive.derive(memory)
    # The link to the runway stays: the record names it. What the grant pays for is said beside it.
    assert state_of(memory, "3-99-0001-001-2025#1", "ONE 18/36") == ["FUNDS", "MAY_FUND"]
    detail = [finding["detail"] for finding in findings(memory, "R2") if finding["about"] == "ONE 18/36"][0]
    assert "By the record the grant(s) pay for land acquisition, not for work on the pavement." in detail
    # And a land purchase is not "funded, not yet better".
    assert about(memory, "R7") == []


def test_a_grant_for_design_or_land_alone_does_not_close_the_loop(memory):
    assert about(memory, "R8") == ["IMP 15/33"]
    for paid in ("design", "land acquisition"):
        memory.execute("MATCH (:Grant {key: '3-99-0014-001-2026'})-[:DESCRIBED_BY]->(r:AwardRecord) SET r.pays_for = $paid", {"paid": paid})
        derive.derive(memory)
        assert about(memory, "R8") == []


def test_deriving_again_changes_nothing(memory):
    def snapshot():
        links = [tuple(row.values()) for row in graph.rows(
            memory, "MATCH (a)-[l:FUNDS|RULED_OUT|SAME_AS|MAY_BE_SAME]->(b) RETURN a.key, type(l), l.basis, l.rule, b.key ORDER BY a.key, type(l), b.key")]
        found = [tuple(row.values()) for row in graph.rows(memory, "MATCH (f:Finding) RETURN f.key, f.detail ORDER BY f.key")]
        return links, found

    before = snapshot()
    derive.derive(memory)
    assert snapshot() == before


def test_derive_needs_only_the_graph(memory):
    # The statements come from the Rule nodes, in their stored order, each with its own key.
    rules = [dict(row) for row in memory.execute(derive.RULES_IN_ORDER).fetchall()]
    assert [rule["key"] for rule in rules][:7] == ["V1", "V2", "V3", "V4", "V5", "V6", "R1"]
    assert all("$rule" in rule["cypher"] for rule in rules)
    derive.clear(memory)
    assert graph.one(memory, "MATCH (f:Finding) RETURN count(f) AS n") == 0
    assert graph.one(memory, "MATCH ()-[l:EVIDENCED_BY|FUNDS|RULED_OUT|SAME_AS|MAY_BE_SAME]->() RETURN count(l) AS n") == 0
    assert graph.one(memory, "MATCH (o:Owner) RETURN count(o) AS n") == 0
    # The sources and the candidates are still there.
    assert graph.one(memory, "MATCH ()-[l:MAY_FUND]->() RETURN count(l) AS n") == 10
    assert graph.one(memory, "MATCH (m:Mention) RETURN count(m) AS n") == 5


# --- the money state of a poor runway: each lands in exactly one group ---------------------------

def test_r2_the_record_names_this_runway(db):
    found = {finding["about"]: finding["detail"] for finding in findings(db, "R2")}
    assert sorted(found) == ["BLN 16/34", "ONE 18/36"]
    # A record that speaks only of design is said to be design.
    assert "Likely design or one phase: the record speaks only of design." in found["ONE 18/36"]
    # A runway named inside a state block grant rests on the grant text, and says so.
    assert "This is a state block grant: the FAA grant file names no airport" in found["BLN 16/34"]


def test_r3_still_unknown(db):
    found = findings(db, "R3")
    assert [finding["about"] for finding in found] == ["UNK 02/20"]
    assert "The airport has 2 runways and the FAA grant file names none." in found[0]["detail"]
    assert "No award record was found" in found[0]["detail"]


def test_r4_eligible_and_nothing_funded_with_the_main_runway_label(db):
    found = {finding["about"]: finding["detail"] for finding in findings(db, "R4")}
    assert sorted(found) == ["NIL 01/19", "NIL 10/28"]
    assert found["NIL 01/19"] == (
        "POOR on 2026-11-26. NIL is in the national plan and is paid directly by the FAA, yet no runway surface work "
        "is in its grants of fiscal years 2025 to 2026. Other grants for this airport: 1. "
        "This runway is the main runway (the longest)."
    )
    assert found["NIL 10/28"].startswith("FAILED on 2026-11-26.")
    assert found["NIL 10/28"].endswith("This runway is not the main runway. The FAA funds a second runway only when it is justified.")
    assert evidence(db, "R4:10003.*A|01/19@2026-11-26") == [
        {"label": "Airport", "key": "10003.*A"},
        {"label": "ConditionReading", "key": "10003.*A|01/19@2026-11-26"},
        {"label": "Grant", "key": "3-99-0003-001-2026"},
    ]


def test_r5_outside_the_national_plan(db):
    found = findings(db, "R5")
    assert [finding["about"] for finding in found] == ["OUT 06/24"]
    assert "is not in the national plan (NPIAS), so it cannot receive a federal airport grant" in found[0]["detail"]
    assert "It is paved in part only (ASPH-TURF)." in found[0]["detail"]


def test_r6_hidden_inside_a_state_block_grant_and_nothing_is_claimed(db):
    found = findings(db, "R6")
    assert [finding["about"] for finding in found] == ["BLK 12/30"]
    assert "1 runway surface work item(s) in 1 block grant(s) to BLOCK STATE name no airport" in found[0]["detail"]
    assert "Whether any reached this runway cannot be seen." in found[0]["detail"]
    # The evidence walks Runway, Airport, State, block Grant. No link reaches the runway.
    assert evidence(db, found[0]["key"]) == [
        {"label": "Airport", "key": "10009.*A"},
        {"label": "ConditionReading", "key": "10009.*A|12/30@2026-11-26"},
        {"label": "Grant", "key": "3-98-SBGP-001-2025"},
        {"label": "State", "key": "BG"},
    ]
    assert graph.one(db, "MATCH (:WorkItem)-[l]->(:Runway {name: 'BLK 12/30'}) RETURN count(l) AS n") == 0


def test_a_runway_named_by_a_block_grant_record_is_not_called_hidden(db):
    assert "BLN 16/34" not in about(db, "R6")
    assert "BLN 16/34" not in about(db, "R4")
    assert "BLN 16/34" in about(db, "R2")


def test_every_poor_paved_public_runway_is_in_exactly_one_group(db):
    rows = [dict(row) for row in graph.rows(
        db,
        "MATCH (:DataCycle {latest: true})<-[:IN_CYCLE]-(d:ConditionReading)<-[:HAS_READING]-(w:Runway {kind: 'runway', paved: true})"
        "<-[:HAS_RUNWAY]-(a:Airport {public_use: true}) WHERE d.grade IN ['POOR', 'FAILED'] "
        "RETURN w.name AS runway, [(w)<-[:ABOUT]-(:Finding)-[:FROM_RULE]->(r:Rule) WHERE r.key IN ['R1', 'R2', 'R3', 'R4', 'R5', 'R6'] | r.key] AS rules "
        "ORDER BY runway",
    )]
    assert {row["runway"]: row["rules"] for row in rows} == {
        "BLK 12/30": ["R6"], "BLN 16/34": ["R2"], "NIL 01/19": ["R4"], "NIL 10/28": ["R4"], "ONE 18/36": ["R2"],
        "OUT 06/24": ["R5"], "TWO 09/27": ["R1"], "UNK 02/20": ["R3"],
        # Military, closed runway, closed airport: left out of every rule on poor runways.
        "MIL 08/26": [], "CLS 17/35": [], "SHT 01/19": [],
    }


def test_military_and_closed_are_left_out_of_every_rule(db):
    flagged = {row["name"] for row in graph.rows(db, "MATCH (:Finding)-[:ABOUT]->(w:Runway) RETURN DISTINCT w.name AS name")}
    assert not flagged & {"MIL 08/26", "CLS 17/35", "SHT 01/19", "NIL 05/23"}


# --- the other rules, in short ------------------------------------------------------------------

def test_r7_funded_not_yet_better_needs_two_years_and_says_design(db):
    found = findings(db, "R7")
    assert [finding["about"] for finding in found] == ["ONE 18/36"]
    assert found[0]["detail"] == (
        "POOR on 2026-11-26. Runway surface work was funded for certain (basis: item sentence): 1 work item(s) in "
        "1 grant(s), the first awarded 2024-10-15. Likely design or one phase: the record speaks only of design."
    )
    # The 2026 grant is too recent to count; the 2024 award and its sentence are the evidence.
    assert evidence(db, found[0]["key"]) == [
        {"label": "ConditionReading", "key": "10001.*A|18/36@2026-11-26"},
        {"label": "Grant", "key": "3-99-0001-001-2025"},
        {"label": "Mention", "key": "ASST_NON_39900010012025_069#1"},
        {"label": "WorkItem", "key": "3-99-0001-001-2025#1"},
    ]


def test_r8_funded_and_improved_closes_the_loop(db):
    found = findings(db, "R8")
    assert [(finding["about"], finding["detail"]) for finding in found] == [(
        "IMP 15/33",
        "Rose from POOR (2026-10-29) to GOOD (2026-11-26). Runway surface work was funded for certain "
        "(basis: item sentence): 1 work item(s) in 1 grant(s), the first awarded 2026-11-02.",
    )]


def test_r9_grade_fell_only_with_a_new_inspection(db):
    found = findings(db, "R9")
    assert [(finding["about"], finding["detail"]) for finding in found] == [
        ("ONE 18/36", "Fell from FAIR (2026-10-29) to POOR (2026-11-26), 1 step(s). The FAA record shows a new inspection, dated 2026-11-10."),
    ]
    # TWO 04/22 fell from EXCELLENT to GOOD with the same inspection date: not a new observation.
    fell = graph.one(db, "MATCH (:Runway {name: 'TWO 04/22'})-[:HAS_READING]->(a)-[:NEXT]->(b) RETURN a.grade_rank > b.grade_rank AS fell")
    assert fell is True and "TWO 04/22" not in about(db, "R9")


def test_r10_the_register_changed_and_possible_renumbering(db):
    found = {finding["about"]: finding["detail"] for finding in findings(db, "R10")}
    assert sorted(found) == ["NEW 02/20", "NEW 13/31"]
    assert found["NEW 02/20"].startswith("The register changed: runway 02/20 is listed on 2026-10-29 and not on 2026-11-26")
    assert "renumbered" not in found["NEW 02/20"]
    assert "first appears on 2026-11-26 as 14/32: it may have been renumbered" in found["NEW 13/31"]
    # GON 03/21 is gone too, but so is its airport: that is not this rule.


def test_r11_the_text_and_the_register_disagree_is_a_check_not_a_fault(db):
    found = findings(db, "R11")
    assert [finding["about"] for finding in found] == ["RENAMED RGNL (NEW)"]
    assert found[0]["detail"] == (
        "Check: the award record names runway 13/31 at NEW in 1 sentence(s) of 1 grant(s). "
        "The register of 2026-11-26 lists 14/32. Listed in an earlier cycle: 13/31 (until 2026-10-29). "
        "The runway may be renumbered, new, or loosely written."
    )
    assert "wrong" not in found[0]["detail"].lower()
    assert evidence(db, found[0]["key"]) == [
        {"label": "Grant", "key": "3-99-0005-002-2026"},
        {"label": "Mention", "key": "ASST_NON_39900050022026_069#1"},
        {"label": "Runway", "key": "10005.*A|13/31"},
    ]


def test_r12_walks_two_airports_of_one_owner_and_says_which_match_it_walked(db):
    found = findings(db, "R12")
    assert [finding["about"] for finding in found] == ["TEST COUNTY"]
    assert found[0]["detail"] == (
        "This owner has 2 runway(s) last reported POOR or FAILED with no runway work funded (NIL 01/19, NIL 10/28), "
        "and runway surface money for certain at another of its airports (IMP 15/33): 1 work item(s) in 1 grant(s). "
        "Owner and recipient are matched by: SAME_AS."
    )
    assert evidence(db, found[0]["key"]) == [
        {"label": "Finding", "key": "R4:10003.*A|01/19@2026-11-26"},
        {"label": "Finding", "key": "R4:10003.*A|10/28@2026-11-26"},
        {"label": "Grant", "key": "3-99-0014-001-2026"},
        {"label": "WorkItem", "key": "3-99-0014-001-2026#1"},
    ]


def test_no_rule_and_no_finding_uses_a_word_of_blame(db):
    texts = [row["text"] for row in graph.rows(db, "MATCH (r:Rule) RETURN r.title + ' ' + r.says + ' ' + r.cypher AS text")]
    texts += [row["text"] for row in graph.rows(db, "MATCH (f:Finding) RETURN f.detail AS text")]
    texts.append(Path(paths.RULES).read_text())
    for text in texts:
        for word in FORBIDDEN:
            assert word not in text.lower(), word


# --- `ledger check`: read-only, and honest about the ontology -----------------------------------

def test_check_runs_every_rule_again_and_leaves_the_file_alone(store):
    before = digest(store)
    report = check.check(store, CLASSES, paths.RULES, say=quiet)
    assert report["ok"] is True
    assert {row["key"]: row["in_store"] for row in report["rules"]} == {
        "V1": 6, "V2": 3, "V3": 2, "V4": 2, "V5": 1, "V6": 6,
        "R1": 1, "R2": 2, "R3": 1, "R4": 2, "R5": 1, "R6": 1, "R7": 1, "R8": 1, "R9": 1, "R10": 2, "R11": 1, "R12": 1,
    }
    assert all(row["same"] for row in report["rules"])
    assert all(row["found_now"] == row["in_store"] for row in report["rules"] if row["kind"] == "finding")
    assert all(row["breaks"] == 0 for row in report["invariants"])
    assert report["findings"] == 15 and report["subjects"] == 13
    assert digest(store) == before


def test_check_sees_a_rule_that_changed_since_the_build(store, tmp_path):
    changed = tmp_path / "rules.yaml"
    changed.write_text(Path(paths.RULES).read_text().replace("duration('P2Y')", "duration('P5Y')"))
    lines = []
    report = check.check(store, CLASSES, changed, say=lines.append)
    assert report["ok"] is False
    row = [row for row in report["rules"] if row["key"] == "R7"][0]
    assert row["same"] is False and row["found_now"] == 0 and row["only_in_store"] == 1
    text = "\n".join(lines)
    assert "DIFFERS" in text and "changed since the build (R7)" in text and "Check found differences" in text


def test_check_sees_a_verdict_that_lost_its_evidence(store_copy):
    db = graph.open_store(store_copy)
    db.execute("MATCH (m:Mention {key: 'ASST_NON_39900020012026_069#1'}) DETACH DELETE m")
    db.flush()
    db.close()
    report = check.check(store_copy, CLASSES, paths.RULES, say=quiet)
    assert report["ok"] is False
    broken = [row["says"] for row in report["invariants"] if row["breaks"]]
    assert "every FUNDS link by text has a quoted sentence that names its runway" in broken


def test_check_reports_classes_without_a_definition(store):
    lines = []
    report = check.check(store, CLASSES, paths.RULES, say=lines.append)
    assert len(report["missing_definitions"]) == 15
    assert "Airport" not in report["missing_definitions"]
    assert "Runway" not in report["missing_definitions"]
    for name in ("Sponsor", "Mention", "Award Record", "Owner", "Source File", "Fiscal Year"):
        assert name in report["missing_definitions"]
    # On screen it is one line with the count, not a list of what is missing.
    text = "\n".join(lines)
    assert "class definitions written by the author, by hand: 2 of 17" in text
    assert "no definition yet" not in text and "Source File" not in text


def test_the_store_never_holds_a_definition_the_author_did_not_write(store, raw_dir, tmp_path):
    db = graph.open_store(store, read_only=True)
    try:
        stored = {row["label"]: row["definition"] for row in graph.rows(db, "MATCH (c:Class) RETURN c.key AS label, c.definition AS definition")}
    finally:
        db.close()
    on_file = {entry["label"]: entry["definition"] for entry in ontology.load_classes(CLASSES)[0]}
    assert stored == on_file
    # Built from the real classes file, every definition in the store is the one on file, word for word.
    real = tmp_path / "real.rl"
    build_world(real, raw_dir, classes=paths.CLASSES)
    db = graph.open_store(real, read_only=True)
    try:
        stored = {row["label"]: row["definition"] for row in graph.rows(db, "MATCH (c:Class) RETURN c.key AS label, c.definition AS definition")}
    finally:
        db.close()
    assert stored == {entry["label"]: entry["definition"] for entry in ontology.load_classes(paths.CLASSES)[0]}
    assert check.check(real, paths.CLASSES, paths.RULES, say=quiet)["ok"] is True


def test_check_says_when_the_file_has_a_definition_the_store_lacks(store, tmp_path):
    edited = tmp_path / "classes.yaml"
    edited.write_text(Path(CLASSES).read_text().replace(
        '{label: Sponsor, name: Sponsor, key: test, source: test, definition: ""}',
        '{label: Sponsor, name: Sponsor, key: test, source: test, definition: "Written after the build."}'))
    lines = []
    report = check.check(store, edited, paths.RULES, say=lines.append)
    assert report["definitions_behind"] == ["Sponsor"]
    assert "Sponsor" not in report["missing_definitions"]
    assert "the store holds an older copy of: Sponsor" in "\n".join(lines)


def test_check_reports_a_link_the_ontology_does_not_list(store, tmp_path):
    fewer = tmp_path / "classes.yaml"
    fewer.write_text(Path(CLASSES).read_text().replace("  - {from: WorkItem, type: EVIDENCED_BY, to: Mention}\n", ""))
    report = check.check(store, fewer, paths.RULES, say=quiet)
    assert [(row["from"], row["type"], row["to"]) for row in report["undeclared"]] == [("WorkItem", "EVIDENCED_BY", "Mention")]
    assert report["ok"] is False
    # The real ontology file lists every link the fixture world holds.
    report = check.check(store, paths.CLASSES, paths.RULES, say=quiet)
    assert report["undeclared"] == [] and report["graph_type"]["missing"] == []
