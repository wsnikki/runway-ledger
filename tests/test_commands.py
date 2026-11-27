"""The commands a person runs: ask, why, picture, flagged, stats."""

from __future__ import annotations

from ledger import ask, cli, picture, stats, why
from tests.conftest import FIXTURES


def run(function, *args):
    lines = []
    code = function(*args, say=lines.append)
    return code, "\n".join(str(line) for line in lines)


def test_ask_with_an_empty_questions_file_says_so_and_exits_cleanly(store, tmp_path):
    empty = tmp_path / "questions.yaml"
    empty.write_text("questions: []\n")
    code, text = run(ask.ask, store, empty)
    assert code == 0
    assert "No questions yet" in text
    assert "writes the twelve questions herself" in text


def test_ask_with_no_questions_file_at_all(store, tmp_path):
    code, text = run(ask.ask, store, tmp_path / "missing.yaml")
    assert code == 0
    assert "No questions yet" in text


def test_ask_prints_answer_cypher_and_path(store):
    code, text = run(ask.ask, store, FIXTURES / "questions.yaml", "1")
    assert code == 0
    assert "Question 1. How many runways are listed in the latest cycle?" in text
    assert "Expected: 10. The answer matches." in text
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
    assert "Expected: not set yet." in text
    assert "4 question(s) run. 3 with an expected answer, 2 of those match." in text


def test_ask_for_an_unknown_number(store):
    code, text = run(ask.ask, store, FIXTURES / "questions.yaml", "99")
    assert code == 1
    assert "no question with the id 99" in text


def test_why_prints_the_evidence_path_of_a_maybe_runway(store):
    code, text = run(why.why, store, "TWO", "09/27")
    assert code == 0
    assert "Runway 09/27 at TWO RUNWAY MUNI (TWO)" in text
    assert "Owner on the FAA record: TWOTOWN AIRPORT AUTHORITY" in text
    assert "Runways of this airport today: 2 (04/22, 09/27)" in text
    assert "MAY_FUND this runway: the airport has 2 runways and the grant names none" in text
    assert "R2 poor-maybe-funded, at 2026-11-26" in text
    assert "(Sponsor TWOTOWN AIRPORT AUTHORITY)-[RECEIVED]->(Grant 3-99-0002-001-2026)-[HAS_ITEM]->(WorkItem 3-99-0002-001-2026#1 Reseal/Resurface Runway)-[MAY_FUND]->(Runway TWO 09/27)" in text
    assert "(Rule R2 poor-maybe-funded)<-[BREAKS]-(Finding R2 TWO 09/27 at 2026-11-26)-[ABOUT]->(Runway TWO 09/27)" in text


def test_why_shows_the_certain_link_and_the_fall(store):
    code, text = run(why.why, store, "kone", "18")  # ICAO code and one runway end are accepted
    assert code == 0
    assert "FUNDS this runway: it is the only runway of the airport, so this is certain" in text
    assert "Not counted as runways: H1" in text
    assert "2026-11-26  POOR         fell, latest cycle" in text
    assert "Airport last inspected, per the FAA record: 2026-01-15" in text


def test_why_for_an_unknown_airport_or_runway(store):
    code, text = run(why.why, store, "XXX", "01/19")
    assert code == 1
    assert "no airport with the code XXX" in text
    code, text = run(why.why, store, "NIL", "99")
    assert code == 1
    assert "has no runway 99. It has: 01/19, 05/23, 10/28." in text


def test_flagged_lists_runways_to_try(store):
    code, text = run(why.flagged, store, "r1", 10)
    assert code == 0
    assert "2 findings, showing 2." in text
    assert "ledger why NIL 01/19" in text


def test_picture_writes_one_svg(store, tmp_path):
    target = tmp_path / "path.svg"
    code, text = run(picture.picture, store, "TWO", "09/27", target)
    assert code == 0
    svg = target.read_text()
    assert svg.startswith("<svg ")
    assert "Why is runway TWO 09/27 flagged?" in svg
    assert "MAY_FUND" in svg and "stroke-dasharray" in svg
    assert "R2 poor-maybe-funded" in svg
    import xml.dom.minidom

    xml.dom.minidom.parseString(svg)  # well-formed


def test_stats_reads_the_numbers_back(store):
    lines = []
    numbers = stats.stats(store, say=lines.append)
    assert numbers["headline"]["runways"] == 10
    assert numbers["headline"]["public_use"] == 8
    assert numbers["headline"]["public_use_poor_or_failed"] == 5
    assert numbers["funding"]["funds_one_runway_for_certain"] == 2
    assert numbers["funding"]["may_fund_one_of_several"] == 2


def test_command_line_reports_a_missing_store_plainly(tmp_path, capsys):
    code = cli.main(["--store", str(tmp_path / "none.rl"), "why", "ONE", "18/36"])
    assert code == 1
    assert "does not exist yet. Run: ledger build" in capsys.readouterr().err
