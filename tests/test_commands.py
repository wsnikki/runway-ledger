"""The commands a person runs: ask, why, picture, flagged, stats, check. All of them read-only."""

from __future__ import annotations

import hashlib
import json
import xml.dom.minidom
from pathlib import Path

from ledger import ask, brief, cli, graph, picture, stats, why
from tests.conftest import FIXTURES


def run(function, *args, **kwargs):
    lines = []
    code = function(*args, say=lines.append, **kwargs)
    return code, "\n".join(str(line) for line in lines)


def digest(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# --- ask ------------------------------------------------------------------------------------------

def test_ask_with_an_empty_questions_file_says_how_many_are_written_and_exits_cleanly(store, tmp_path):
    empty = tmp_path / "questions.yaml"
    empty.write_text("questions: []\n")
    code, text = run(ask.ask, store, empty)
    assert code == 0
    assert text.strip() == "0 of 12 questions are written, by the author, by hand, in %s." % empty


def test_ask_with_no_questions_file_at_all(store, tmp_path):
    code, text = run(ask.ask, store, tmp_path / "missing.yaml")
    assert code == 0
    assert "0 of 12 questions are written" in text


def test_ask_runs_the_questions_that_exist_and_says_how_many_of_twelve_that_is(store, tmp_path):
    two = tmp_path / "questions.yaml"
    two.write_text(
        "questions:\n"
        "  - id: 1\n    question: How many runways are there?\n    cypher: MATCH (w:Runway) RETURN count(w) AS runways\n"
        "  - id: 2\n    question: And how many airports?\n    cypher: MATCH (a:Airport) RETURN count(a) AS airports\n")
    code, text = run(ask.ask, store, two)
    assert code == 0
    assert "Question 1. How many runways are there?" in text and "Question 2. And how many airports?" in text
    assert "Expected: none set. The author sets it when she has checked the answer against the FAA files." in text
    assert text.strip().splitlines()[-1] == (
        "2 of 12 questions are written, by the author, by hand, in %s. 2 run. 0 have an expected answer, 0 of those match." % two)
    assert "not written yet" not in text and "No questions yet" not in text


def test_ask_prints_answer_cypher_and_path(store):
    code, text = run(ask.ask, store, FIXTURES / "questions.yaml", "1")
    assert code == 0
    assert "Question 1. How many runways are listed in the latest cycle?" in text
    assert "Expected: 19. The answer matches." in text
    assert "RETURN count(w) AS runways" in text
    assert "(Airport ONE RUNWAY FLD (ONE))-[HAS_RUNWAY]->(Runway ONE 18/36)-[HAS_READING]->(ConditionReading POOR 2026-11-26)-[IN_CYCLE]->(DataCycle Cycle 2026-11-26)" in text


def test_ask_compares_rows_in_order(store):
    code, text = run(ask.ask, store, FIXTURES / "questions.yaml", "2")
    assert code == 0
    assert "The answer matches." in text


def test_ask_says_when_an_answer_does_not_match(store):
    code, text = run(ask.ask, store, FIXTURES / "questions.yaml", "3")
    assert code == 1
    assert "THE ANSWER DOES NOT MATCH" in text


def test_ask_all_counts_what_was_checked(store):
    code, text = run(ask.ask, store, FIXTURES / "questions.yaml")
    assert code == 1  # question 3 is wrong on purpose
    assert "Expected: none set." in text
    assert "4 of 12 questions are written" in text and "4 run. 3 have an expected answer, 2 of those match." in text


def test_ask_for_an_unknown_number(store):
    code, text = run(ask.ask, store, FIXTURES / "questions.yaml", "99")
    assert code == 1
    assert "no question with the id 99" in text


# --- why ------------------------------------------------------------------------------------------

def test_why_puts_the_verdict_in_the_first_line(store):
    code, text = run(why.why, store, "TWO", "09/27")
    assert code == 0
    first = text.splitlines()[0]
    assert first == ("TWO 09/27: POOR on 2026-11-26. TWO got runway surface money: 1 work item(s) in 1 grant(s). "
                     "The award record names runway 04/22, not 09/27. This runway is the main runway (the longest).")
    assert len(text.splitlines()) < 30


def test_why_quotes_the_sentence_gives_the_record_address_and_the_remark(store):
    code, text = run(why.why, store, "TWO", "09/27")
    assert "Runway 09/27 at TWO RUNWAY MUNI (TWO), TWOTOWN TS" in text
    assert "Owner on the FAA record: TWOTOWN AIRPORT AUTHORITY" in text
    assert "Runways of this airport today: 2 (04/22, 09/27)." in text
    assert 'Inspector\'s remark, 2026-11-26: "WDSPR CRACKING; UNEVEN SFC."' in text
    assert "RULED OUT for this runway: the sentence names 04/22" in text
    assert '"THIS PROJECT RESEALS 3,000 FEET OF EXISTING RUNWAY 4/22 PAVEMENT AT A NONPRIMARY AIRPORT TO EXTEND ITS USEFUL LIFE."' in text
    assert "https://www.usaspending.gov/award/ASST_NON_39900020012026_069" in text
    assert "R1 money-went-to-another-runway, at 2026-11-26" in text


def test_why_keeps_the_three_states_apart(store):
    # The lighting item of the same grant is still only a candidate for 09/27.
    code, text = run(why.why, store, "TWO", "09/27")
    assert "MAY_FUND, a candidate only: the airport has 2 runways and no sentence settles which" in text
    assert "matched by the grant text, not by a sentence of this work item" in text
    # Seen from the other runway, the same work item is certain, and says on what basis.
    code, text = run(why.why, store, "TWO", "04/22")
    assert "FUNDS this runway. Certain: the record's sentence for this work names it" in text
    assert "FUNDS this runway. Certain, on a weaker basis: another sentence of the record names it" in text
    assert "RULED OUT" not in text


def test_why_never_walks_money_through_a_runway_that_is_ruled_out(store):
    code, text = run(why.why, store, "TWO", "09/27", full=True)
    assert code == 0
    lines = text.splitlines()
    start = lines.index("Path. Each walk is a path the graph returned. Under each group is the Cypher that returned it,")
    assert lines[start + 1] == "so you can run it again: $airport = '10002.*A', $runway = '10002.*A|09/27'."
    walks = [line.strip() for line in lines[start:] if line.strip().startswith("(")]
    money = [line for line in walks if "[FUNDS" in line]
    # Money for certain reaches 04/22 only. Where 09/27 appears beside FUNDS, it is as the ruled-out end.
    for line in money:
        assert "[RULED_OUT]->(Runway TWO 09/27)" in line or line.endswith("(Runway TWO 04/22)")
    assert not any(line.endswith("[FUNDS, item sentence]->(Runway TWO 09/27)") for line in walks)
    assert "Owner to runway, by ownership" in text and "Owner to runway, by money (FUNDS)" not in text
    assert "(Runway TWO 04/22)<-[NAMES]-(Mention Runway 4/22)<-[EVIDENCED_BY]-(WorkItem 3-99-0002-001-2026#1 Reseal/Resurface Runway)-[RULED_OUT]->(Runway TWO 09/27)" in text
    assert "Candidate only (MAY_FUND, not settled)" in text
    assert "(WorkItem 3-99-0002-001-2026#2 Install Runway Lighting)-[MAY_FUND]->(Runway TWO 09/27)" in text
    # The words "run it again" are kept: the statement behind each group of walks is printed, and it runs.
    shown = [line.strip()[len("Cypher: "):] for line in lines[start:] if line.strip().startswith("Cypher: MATCH")]
    assert " ".join(why.RULED_OUT_PATHS.split()) in shown
    db = graph.open_store(store, read_only=True)
    try:
        for statement in shown:
            db.execute(statement, {"airport": "10002.*A", "runway": "10002.*A|09/27"}).fetchall()
    finally:
        db.close()


def test_why_separates_the_ownership_path_from_the_money_path(store):
    code, text = run(why.why, store, "IMP", "15/33", full=True)
    assert code == 0
    assert "(Sponsor TEST COUNTY)-[OWNS]->(Airport IMPROVED FLD (IMP))-[HAS_RUNWAY]->(Runway IMP 15/33)" in text
    # The grant went to another spelling. The money path passes through the one Owner node.
    assert ("(Sponsor TEST COUNTY)-[SAME_AS]->(Owner TEST COUNTY)<-[SAME_AS]-(Sponsor County of Test)-[RECEIVED]->"
            "(Grant 3-99-0014-001-2026)-[HAS_ITEM]->(WorkItem 3-99-0014-001-2026#1 Reconstruct Runway)-[FUNDS, item sentence]->(Runway IMP 15/33)") in text
    assert "Owner on the FAA record: TEST COUNTY (SAME_AS County of Test)" in text
    assert "R8 funded-and-improved" in text


def test_why_full_shows_every_grant_the_evidence_and_the_sources(store):
    code, text = run(why.why, store, "kone", "18", full=True)  # ICAO code and one runway end are accepted
    assert code == 0
    assert "FUNDS this runway. Certain: the record's sentence for this work names it" in text
    assert "FUNDS this runway. It is the only runway of the airport. That is an inference from the register" in text
    assert "No award record was found for this grant." in text
    assert 'the record on what the grant pays for: "THIS GRANT FUNDS PHASE 1, WHICH CONSISTS OF DESIGN."' in text
    assert "paid from: entitlement $500,000" in text
    assert "Not counted as runways: H1" in text
    assert "2026-11-26  POOR         fell, latest cycle, airport inspected 2026-11-10" in text
    assert "because of: Mention Runway 18/36" in text
    assert "(ConditionReading FAIR 2026-10-29)-[NEXT]->(ConditionReading POOR 2026-11-26)" in text
    assert "-[IN_CYCLE]->(DataCycle Cycle 2026-11-26)-[FROM_FILE]->(SourceFile 26_Nov_2026_APT_CSV.zip)" in text
    assert "-[IN_YEAR]->(FiscalYear FY2025)-[FROM_FILE]->(SourceFile FY2025-AIP-grants.xlsx)" in text


def test_why_short_leaves_out_other_work_and_says_how_to_see_it(store):
    code, text = run(why.why, store, "ONE", "18/36")
    assert "Reconstruct Taxiway Lighting" not in text
    assert "More: add --full" in text


def test_why_as_json_for_a_program(store):
    code, text = run(why.why, store, "TWO", "09/27", fmt="json")
    assert code == 0
    data = json.loads(text)
    assert data["verdict"].startswith("TWO 09/27: POOR on 2026-11-26.")
    assert data["runway"]["rwy_id"] == "09/27" and data["airport"]["arpt_id"] == "TWO"
    items = {item["key"]: item for grant in data["grants"] for item in grant["items"]}
    assert items["3-99-0002-001-2026#1"]["state"] == "RULED_OUT"
    assert items["3-99-0002-001-2026#1"]["quotes"][0]["quote"].startswith("THIS PROJECT RESEALS 3,000 FEET")
    assert items["3-99-0002-001-2026#2"]["state"] == "MAY_FUND"
    assert data["grants"][0]["record_url"] == "https://www.usaspending.gov/award/ASST_NON_39900020012026_069"
    assert [finding["rule"] for finding in data["findings"]] == ["R1"]
    assert all(isinstance(entry["path"], str) for entry in data["paths"])
    assert data["readings"][-1]["remark"] == "WDSPR CRACKING; UNEVEN SFC."


def test_why_with_no_runway_lists_the_runways_of_the_airport(store):
    code, text = run(why.why, store, "NIL")
    assert code == 0
    assert text.splitlines()[0] == "NO GRANT FLD (NIL), NILBURG TS. Pick a runway:"
    assert "ledger why NIL 01/19" in text and "findings: R4" in text
    assert "last reported POOR, the main runway (the longest)" in text
    code, text = run(why.why, store, "CLS")
    assert "closed by the FAA remark" in text
    code, text = run(why.why, store, "NIL", fmt="json")
    assert [runway["rwy_id"] for runway in json.loads(text)["runways"]] == ["01/19", "05/23", "10/28"]


def test_why_says_when_a_runway_is_left_out_of_the_rules(store):
    code, text = run(why.why, store, "CLS", "17/35")
    assert code == 0
    assert "The FAA remark says the runway is closed" in text.splitlines()[0]
    assert 'FAA remark on the runway: "RWY 17/35 CLSD INDEFLY."' in text
    code, text = run(why.why, store, "BLK", "12/30")
    assert "paid through a state block grant (BLOCK STATE)" in text
    assert text.splitlines()[0].startswith("BLK 12/30: POOR on 2026-11-26. BLK is in BLOCK STATE, a block grant state")


def test_why_shows_a_block_grant_that_names_this_runway(store):
    code, text = run(why.why, store, "BLN", "16/34")
    assert code == 0
    assert "3-98-SBGP-002-2026" in text and "(state block grant)" in text
    assert ("FUNDS this runway, on the basis 'grant text': the FAA grant file names no airport, "
            "and the award record names this airport and this runway") in text
    assert "RUNWAY 16/34" in text


def test_why_for_an_unknown_airport_searches_names_and_owners(store):
    code, text = run(why.why, store, "XXX", "01/19")
    assert code == 1
    assert "no airport with the code XXX" in text
    code, text = run(why.why, store, "oneville")
    assert code == 1
    assert "airport  ONE   ONE RUNWAY FLD (ONE), ONEVILLE TS" in text
    assert "owner    CITY OF ONEVILLE (TS) owns ONE" in text
    code, text = run(why.why, store, "test county")
    assert "owner    TEST COUNTY (TS) owns IMP, NIL" in text
    code, text = run(why.why, store, "NIL", "99")
    assert code == 1
    assert "has no runway 99. It has: 01/19, 05/23, 10/28." in text


def test_typed_text_is_made_safe_for_the_full_text_index(store):
    assert why.search_text('O\'Hare "Intl" (ORD) ~^ AND NOT') == "o hare intl ord and not"
    # Characters the analyzer rejects do not reach it.
    code, text = run(why.why, store, 'a/b (c) "d" ^ ~ : - + ! { } [ ]')
    assert code == 1 and "no airport with the code" in text
    code, text = run(why.why, store, "~~~")
    assert code == 1


# --- flagged, stats, picture ----------------------------------------------------------------------

def test_flagged_lists_runways_to_try(store):
    code, text = run(why.flagged, store, "r4", 10)
    assert code == 0
    assert text.splitlines()[0].startswith("R4 eligible-nothing-funded.")
    assert "2 findings, showing 2." in text
    assert "ledger why NIL 01/19" in text
    assert "Other rules: R1 1  R2 2" in text
    # The default rule is the headline: the money went to another runway.
    assert cli._parser().parse_args(["flagged"]).rule == "R1"
    code, text = run(why.flagged, store, "money-went-to-another-runway", 10)
    assert "ledger why TWO 09/27" in text


def test_flagged_about_an_airport_or_an_owner(store):
    code, text = run(why.flagged, store, "R11", 10)
    assert "ledger why NEW\n" in text + "\n"
    code, text = run(why.flagged, store, "R12", 10)
    assert "  TEST COUNTY" in text
    code, text = run(why.flagged, store, "R99", 10)
    assert code == 1 and "no rule R99" in text


def test_flagged_as_json(store):
    code, text = run(why.flagged, store, "R1", 10, fmt="json")
    data = json.loads(text)
    assert data["rule"]["key"] == "R1" and data["rule"]["findings"] == 1
    assert data["shown"][0]["airport"] == "TWO" and data["shown"][0]["runway"] == "09/27"
    assert [row["key"] for row in data["rules"]] == ["R%d" % number for number in range(1, 13)]


def test_stats_reads_the_numbers_back(store):
    lines = []
    numbers = stats.stats(store, say=lines.append, full=True)
    assert numbers["latest"]["runways"] == 19
    assert numbers["latest"]["public_use"] == 17
    assert numbers["latest"]["public_use_poor_or_failed"] == 12
    assert numbers["latest"]["of_those_paved_runways"] == 11
    assert numbers["latest"]["of_those_part_paved"] == 1
    money = numbers["money"]
    assert money["work_items"] == 9 and money["faa_file_names_the_runway"] == 0
    assert money["award_record_names_a_runway"] == 6
    assert money["several_candidates"] == 3 and money["several_by_item_sentence"] == 1 and money["several_by_grant_text"] == 1
    assert money["several_still_open"] == 1 and money["open_no_record"] == 1
    assert money["one_candidate"] == 4 and money["one_candidate_text_agrees"] == 2
    assert money["one_candidate_text_names_another"] == 1 and money["one_candidate_text_is_silent"] == 1
    assert money["in_a_state_block_grant"] == 2 and money["block_grant_text_names_the_runway"] == 1
    poor = numbers["poor_paved"]
    assert poor["runways"] == 11 and poor["left_out"] == 3 and poor["in_two_groups"] == 0
    assert [poor[key] for key in ("R1", "R2", "R3", "R4", "R5", "R6")] == [1, 2, 1, 2, 1, 1]
    assert numbers["grade_changes"] == {"falls": 2, "falls_with_a_new_inspection": 1, "rises": 1, "rises_with_a_new_inspection": 1}
    assert numbers["block_grants"]["record_names_an_airport"] == 1
    text = "\n".join(lines)
    assert "0 of them: the FAA grant file names the runway" in text
    assert "the airport got runway money and the award record shows it went to another runway (R1)" in text
    assert "rises: 1, 1 of them with a new inspection date" in text
    json.dumps(why.to_plain(numbers))  # every number can be written as JSON


def test_stats_fits_one_screen_and_the_rest_is_behind_full(store):
    short, full = [], []
    numbers = stats.stats(store, say=short.append)
    assert stats.stats(store, say=full.append, full=True) == numbers
    assert len(short) <= 40 < len(full)
    text = "\n".join(short)
    # The working set is said first: the public-use part, apart from the private-use airfields.
    parts = numbers["parts"]
    assert parts["private_use"]["airports"] == 2 and parts["public_use"]["airports"] == 13
    assert parts["working_set_nodes"] + parts["private_use_nodes"] == sum(row["n"] for row in numbers["nodes"])
    assert "are private-use" in text and "are the working set" in text
    assert "0 of them: the FAA grant file names the runway" in text
    assert "V1 6  V2 3  V3 2  V4 2  V5 1  V6 6" in text
    assert short[-1].startswith("More: ledger stats --full")


# --- brief ----------------------------------------------------------------------------------------

def test_brief_puts_one_state_on_one_page(store):
    code, text = run(brief.brief, store, "ts")
    assert code == 0
    lines = text.splitlines()
    assert lines[0] == "# Runway brief: Test State (TS)" and len(lines) < 80
    assert "**6 paved runways at open public-use airports in Test State are last reported POOR or FAILED.**" in text
    # The six groups, each runway in one of them.
    for row in ("| The airport got runway money, and the award record shows it went to another runway | R1 | 1 |",
                "| The award record names this runway | R2 | 1 |",
                "| Runway money at the airport, still unknown which runway | R3 | 1 |",
                "| Eligible, paid directly by the FAA, and no runway work funded | R4 | 2 |",
                "| Outside the national plan, so no federal airport grant is possible | R5 | 1 |",
                "| Any federal money is hidden inside a state block grant | R6 | 0 |"):
        assert row in text
    # Each runway with the inspector's remark, and the quoted sentence or the reason.
    assert "- **TWO 09/27**, TWO RUNWAY MUNI, TWOTOWN. 4,000 ft, ASPH, the main runway (the longest)." in text
    assert '  - Inspector\'s remark: "WDSPR CRACKING; UNEVEN SFC."' in text
    assert '"Reseal/Resurface Runway": ruled out for this runway, the sentence names 04/22.' in text
    assert "    > THIS PROJECT RESEALS 3,000 FEET OF EXISTING RUNWAY 4/22 PAVEMENT AT A NONPRIMARY AIRPORT TO EXTEND ITS USEFUL LIFE." in text
    assert "    https://www.usaspending.gov/award/ASST_NON_39900020012026_069" in text
    assert "    By the record this grant pays for design only." in text
    assert '"Reconstruct Runway": funds this runway by inference, as the only runway of the airport.' in text
    assert "  - Inspector's remark: none in the FAA file." in text
    assert "  - NIL is in the national plan and is paid directly by the FAA, yet no runway surface work is in its grants" in text
    # The owner that rule R12 flags, and what is left out of the groups.
    assert "- **TEST COUNTY**. This owner has 2 runway(s) last reported POOR or FAILED with no runway work funded" in text
    assert "left out of the six groups: CLS 17/35 (closed by an FAA remark on the runway); MIL 08/26 (military ownership); " \
           "SHT 01/19 (the airport is closed on the FAA record)." in text
    for word in ("unsafe", "dangerous", "neglected", "ignored"):
        assert word not in text.lower()


def test_brief_takes_a_state_name_and_says_what_a_block_grant_state_is(store):
    code, text = run(brief.brief, store, "Block State")
    assert code == 0
    assert "**2 paved runways at open public-use airports in Block State are last reported POOR or FAILED.**" in text
    assert "Block State is a state block grant state" in text
    assert "Whether any reached this runway cannot be seen." in text


def test_brief_of_an_unknown_state_lists_the_codes(store):
    code, text = run(brief.brief, store, "ZZ")
    assert code == 1 and "no state ZZ" in text and "Codes: BG, TS" in text


def test_brief_can_write_a_file(store, tmp_path):
    target = tmp_path / "out" / "brief.md"
    code, text = run(brief.brief, store, "TS", target)
    assert code == 0 and "Wrote" in text
    assert target.read_text(encoding="utf-8").startswith("# Runway brief: Test State (TS)\n")


def test_picture_draws_certain_candidate_and_ruled_out(store, tmp_path):
    target = tmp_path / "path.svg"
    code, text = run(picture.picture, store, "TWO", "09/27", target)
    assert code == 0
    svg = target.read_text()
    assert svg.startswith("<svg ")
    assert "Why is runway TWO 09/27 flagged?" in svg
    assert "RULED_OUT" in svg and "MAY_FUND" in svg and "FUNDS" in svg
    assert 'stroke-dasharray="7 5"' in svg          # the candidate, dashed
    assert 'stroke-dasharray="2 4"' in svg          # ruled out, grey and crossed
    assert "THIS PROJECT RESEALS 3,000 FEET OF EXISTING RUNWAY 4/22 PAVEMENT" in svg   # the quoted sentence
    assert "TWO 04/22" in svg                       # the runway the sentence names
    assert "R1 money-went-to-another-runway" in svg
    assert "WDSPR CRACKING; UNEVEN SFC." in svg
    xml.dom.minidom.parseString(svg)  # well-formed


def test_picture_of_a_certain_link(store, tmp_path):
    target = tmp_path / "one.svg"
    code, text = run(picture.picture, store, "ONE", "18/36", target)
    svg = target.read_text()
    assert "RULED_OUT: the sentence names another runway" in svg     # the legend
    assert svg.count('stroke-dasharray="2 4"') == 1                  # and nothing ruled out in the drawing
    xml.dom.minidom.parseString(svg)


# --- the command line, and the promise that nothing but build writes ------------------------------

def test_no_command_but_build_changes_the_store_file(store, tmp_path, capsys):
    before = digest(store)
    stat_before = store.stat().st_mtime_ns
    base = ["--store", str(store)]
    assert cli.main(base + ["why", "TWO", "09/27"]) == 0
    assert cli.main(base + ["why", "TWO", "09/27", "--full"]) == 0
    assert cli.main(base + ["why", "TWO", "--format", "json"]) == 0
    assert cli.main(base + ["flagged"]) == 0
    assert cli.main(base + ["flagged", "R4", "--format", "json"]) == 0
    assert cli.main(base + ["stats"]) == 0
    assert cli.main(base + ["stats", "--format", "json"]) == 0
    assert cli.main(base + ["check", "--classes", str(FIXTURES / "classes.yaml")]) == 0
    assert cli.main(base + ["ask", "--questions", str(FIXTURES / "questions.yaml"), "1"]) == 0
    assert cli.main(base + ["picture", "TWO", "09/27", "-o", str(tmp_path / "p.svg")]) == 0
    capsys.readouterr()
    assert digest(store) == before
    assert store.stat().st_mtime_ns == stat_before


def test_check_and_stats_as_json_on_the_command_line(store, capsys):
    assert cli.main(["--store", str(store), "check", "--classes", str(FIXTURES / "classes.yaml"), "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is True and report["findings"] == 15
    assert cli.main(["--store", str(store), "stats", "--format", "json"]) == 0
    numbers = json.loads(capsys.readouterr().out)
    assert numbers["poor_paved"]["R1"] == 1


def test_check_exits_with_one_when_something_differs(store, tmp_path, capsys):
    changed = tmp_path / "rules.yaml"
    changed.write_text(Path(cli.paths.RULES).read_text().replace("duration('P2Y')", "duration('P5Y')"))
    code = cli.main(["--store", str(store), "check", "--classes", str(FIXTURES / "classes.yaml"), "--rules", str(changed)])
    assert code == 1
    assert "Check found differences" in capsys.readouterr().out


def test_command_line_reports_a_missing_store_plainly(tmp_path, capsys):
    code = cli.main(["--store", str(tmp_path / "none.rl"), "why", "ONE", "18/36"])
    assert code == 1
    assert "does not exist yet. Run: ledger build" in capsys.readouterr().err


def test_command_line_reports_a_locked_store_plainly(store_copy, capsys):
    writer = graph.open_store(store_copy)
    try:
        code = cli.main(["--store", str(store_copy), "stats"])
    finally:
        writer.close()
    assert code == 1
    message = capsys.readouterr().err
    assert "is in use by another program" in message and "Close the other program" in message
