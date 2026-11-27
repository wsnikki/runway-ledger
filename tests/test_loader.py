"""The readers: one FAA airport cycle, one grant workbook, one work item."""

from __future__ import annotations

import shutil

import pytest

from ledger import build, grants, nasr, sources, vocab
from tests.conftest import BLOCK_STATES, FIXTURES, GRANTS_2025, HEADER_2025, write_grant_workbook


def test_cycle_reads_from_a_folder_and_from_a_zip(raw_dir):
    from_folder = nasr.read_cycle(FIXTURES / "cycles" / "2026-10-29")
    from_zip = nasr.read_cycle(sources.cycle_file(raw_dir, "2026-10-29"))
    assert from_folder == from_zip
    assert from_zip["cycle"] == "2026-10-29"
    assert len(from_zip["airports"]) == 15
    assert len(from_zip["runways"]) == 21


def test_runway_rows_carry_grade_kind_and_surface():
    cycle = nasr.read_cycle(FIXTURES / "cycles" / "2026-11-26")
    runways = {runway["name"]: runway for runway in cycle["runways"]}
    assert runways["ONE 18/36"]["grade"] == "POOR"
    assert runways["ONE 18/36"]["grade_rank"] == 2
    assert runways["ONE 18/36"]["kind"] == "runway"
    assert runways["ONE 18/36"]["paved"] is True
    assert runways["ONE H1"]["kind"] == "helipad"
    assert runways["NIL 05/23"]["paved"] is False
    assert runways["NIL 10/28"]["grade_rank"] == 1
    # An empty COND is "not reported", never a grade.
    assert runways["PRV 17/35"]["grade"] is None
    assert runways["PRV 17/35"]["grade_rank"] is None


def test_airport_rows_carry_the_national_plan_flag_status_and_ownership():
    cycle = nasr.read_cycle(FIXTURES / "cycles" / "2026-11-26")
    airports = {airport["arpt_id"]: airport for airport in cycle["airports"]}
    # NASP_CODE holds N when the airport is in the national plan (NPIAS).
    assert airports["ONE"]["npias"] is True and airports["ONE"]["nasp_code"] == "NGY"
    assert airports["NIL"]["npias"] is True and airports["NIL"]["nasp_code"] == "N"
    assert airports["OUT"]["npias"] is False and airports["OUT"]["nasp_code"] is None
    assert airports["SHT"]["status"] == "CI"
    assert airports["MIL"]["military"] is True and airports["ONE"]["military"] is False
    assert airports["TWO"]["part139"] == "I A" and airports["ONE"]["part139"] is None


def test_the_inspectors_remark_is_read_from_the_remarks_file():
    cycle = nasr.read_cycle(FIXTURES / "cycles" / "2026-11-26")
    runways = {runway["name"]: runway for runway in cycle["runways"]}
    assert runways["ONE 18/36"]["remark"] == "EXTENSIVE CRACKING WITH VEGETATION GROWING THROUGH."
    assert runways["TWO 04/22"]["remark"] is None
    # The first cycle has no remark for ONE: a remark belongs to the cycle it is read from.
    earlier = {runway["name"]: runway for runway in nasr.read_cycle(FIXTURES / "cycles" / "2026-10-29")["runways"]}
    assert earlier["ONE 18/36"]["remark"] is None


def test_a_cycle_without_a_remarks_file_still_loads(tmp_path):
    shutil.copytree(FIXTURES / "cycles" / "2026-11-26", tmp_path / "cycle")
    (tmp_path / "cycle" / "APT_RMK.csv").unlink()
    cycle = nasr.read_cycle(tmp_path / "cycle")
    assert all(runway["remark"] is None and runway["closed"] is False for runway in cycle["runways"])


def test_a_runway_is_closed_only_when_the_remark_closes_all_of_it():
    cycle = nasr.read_cycle(FIXTURES / "cycles" / "2026-11-26")
    runways = {runway["name"]: runway for runway in cycle["runways"]}
    assert runways["CLS 17/35"]["closed"] is True
    assert runways["CLS 17/35"]["closed_remark"] == "RWY 17/35 CLSD INDEFLY."
    assert runways["UNK 02/20"]["closed"] is False          # "CLSD TO NIGHT OPNS." is not a closed runway
    assert runways["ONE 18/36"]["closed"] is False          # a general remark on a closed approach control


@pytest.mark.parametrize("remark, closed", [
    ("CLSD INDEFLY.", True),
    ("RWY 6R/24L CLSD INDEFLY.", True),
    ("RWY CLSD.", True),
    ("RWY CLSD DUE TO EDGES CONTAIN LOOSE ROCKS AND CRUMBLING.", True),
    ("BLOCK CRACKING UP TO 3 IN WIDE CRACKS. RWY CLSD INDEFLY EXECEPT FOR TAXIING.", True),
    ("RWY 08/26 CLSD PERMLY.", True),
    ("CLSD NOV-APR.", False),
    ("CLSD SS-SR.", False),
    ("RWY 08/26 CLSD TO NIGHT OPNS DUE TO RAPIDLY RISING TERRAIN.", False),
    ("CLSD WHEN ATCT CLSD. 150 FT X 95 FT BLAST PADS AVBL.", False),
    ("RY 12/30 CLSD TO PUBLIC-USE ONLY.", False),
    ("EXTENSIVE CRACKING WITH VEGETATION GROWING THROUGH.", False),
])
def test_closing_remarks(remark, closed):
    assert nasr.closes_runway(remark) is closed


@pytest.mark.parametrize("surface, paved, part_paved", [
    ("ASPH", True, False),
    ("CONC", True, False),
    ("ASPH-CONC", True, False),
    ("ASPH-TURF", True, True),
    ("ASPH-DIRT", True, True),
    ("CONC-GRVL", True, True),
    ("TURF", False, False),
    ("TURF-DIRT", False, False),
    ("GRVL", False, False),
    ("", False, False),
])
def test_part_paved_surfaces_are_told_apart(surface, paved, part_paved):
    assert nasr.is_paved(surface) is paved
    assert nasr.is_part_paved(surface) is part_paved


def test_the_longest_runway_of_each_airport_is_marked():
    cycles = [nasr.read_cycle(FIXTURES / "cycles" / cycle) for cycle in ("2026-10-29", "2026-11-26")]
    runways = {row["name"]: row for row in build.merge_cycles(cycles)["runways"].values()}
    assert runways["ONE 18/36"]["role"] == "the only runway" and runways["ONE 18/36"]["longest"] is True
    assert runways["ONE H1"]["role"] is None                       # a helipad is not a runway
    assert runways["NIL 01/19"]["role"] == "the main runway (the longest)"
    assert runways["NIL 10/28"]["role"] == "not the main runway" and runways["NIL 10/28"]["longest"] is False
    assert runways["NEW 13/31"]["role"] is None                    # not listed today


def test_each_reading_carries_the_inspection_date_of_its_own_cycle():
    cycles = [nasr.read_cycle(FIXTURES / "cycles" / cycle) for cycle in ("2026-10-29", "2026-11-26")]
    readings = build.merge_cycles(cycles)["readings"]
    first = {row["key"]: row for row in readings["2026-10-29"]}
    second = {row["key"]: row for row in readings["2026-11-26"]}
    assert first["10001.*A|18/36@2026-10-29"]["inspected"] == "2025-11-01"
    assert second["10001.*A|18/36@2026-11-26"]["inspected"] == "2026-11-10"
    assert second["10001.*A|18/36@2026-11-26"]["remark"].startswith("EXTENSIVE CRACKING")


def test_private_owners_are_not_loaded():
    cycle = nasr.read_cycle(FIXTURES / "cycles" / "2026-11-26")
    owners = {airport["arpt_id"]: airport["owner"] for airport in cycle["airports"]}
    assert owners["NIL"] == "TEST COUNTY"
    assert owners["HEL"] is None
    assert owners["PRV"] is None


def test_a_missing_column_is_reported_plainly(tmp_path):
    shutil.copytree(FIXTURES / "cycles" / "2026-11-26", tmp_path / "cycle")
    path = tmp_path / "cycle" / "APT_RWY.csv"
    path.write_text(path.read_text().replace('"COND"', '"CONDITION"'))
    with pytest.raises(nasr.NasrError, match="COND"):
        nasr.read_cycle(tmp_path / "cycle")


def test_cycle_stamp_and_urls():
    assert sources.cycle_stamp("2026-11-26") == "26_Nov_2026"
    assert sources.cycle_stamp("2026-10-01") == "01_Oct_2026"
    assert sources.cycle_url("2026-11-26").endswith("/extra/26_Nov_2026_APT_CSV.zip")
    assert sources.full_archive_url("2024-10-31").endswith("28DaySubscription_Effective_2024-10-31.zip")


def test_file_facts_give_checksum_size_and_fetch_time(tmp_path):
    path = tmp_path / "file.txt"
    path.write_bytes(b"runway")
    facts = sources.file_facts(path)
    assert facts["bytes"] == 6
    import hashlib

    assert facts["sha256"] == hashlib.sha256(b"runway").hexdigest()
    assert facts["fetched"].endswith("Z") and "T" in facts["fetched"]


def test_grant_workbook_with_either_header_layout(raw_dir):
    first = grants.read_grants(sources.grant_file(raw_dir, 2025), 2025)
    second = grants.read_grants(sources.grant_file(raw_dir, 2026), 2026)
    assert [grant["key"] for grant in first] == ["3-99-0001-001-2025", "3-99-0005-001-2025", "3-98-SBGP-001-2025"]
    assert len(second) == 7
    grant = first[0]
    assert grant["fiscal_year"] == 2025
    assert grant["award_date"] == "2024-10-15"
    assert grant["total_usd"] == 500000
    assert grant["sponsor_key"] == "CITY OF ONEVILLE|TS"
    assert [item["text"] for item in grant["items"]] == ["Rehabilitate Runway", "Reconstruct Taxiway Lighting"]
    assert [item["key"] for item in grant["items"]] == ["3-99-0001-001-2025#1", "3-99-0001-001-2025#2"]
    # A total with cents is rounded to whole dollars.
    assert second[0]["total_usd"] == 250000


def test_the_split_of_a_grant_by_kind_of_money_is_read(raw_dir):
    second = {grant["key"]: grant for grant in grants.read_grants(sources.grant_file(raw_dir, 2026), 2026)}
    two = second["3-99-0002-001-2026"]
    assert two["entitlement_usd"] == 150000 and two["discretionary_usd"] == 100000
    assert two["aig_usd"] is None                      # a zero is left out
    assert grants.paid_from(two) == "entitlement $150,000; discretionary $100,000"
    assert grants.paid_from(second["3-99-0005-002-2026"]) == "infrastructure law (AIG) $300,000"
    # The 2025 workbook has no AIG column at all.
    first = grants.read_grants(sources.grant_file(raw_dir, 2025), 2025)[0]
    assert first["aig_usd"] is None and first["entitlement_usd"] == 500000


def test_a_state_block_grant_is_known_by_its_number(raw_dir):
    first = {grant["key"]: grant for grant in grants.read_grants(sources.grant_file(raw_dir, 2025), 2025)}
    assert first["3-98-SBGP-001-2025"]["block_grant"] is True
    assert first["3-99-0001-001-2025"]["block_grant"] is False
    assert grants.read_block_grant_states(BLOCK_STATES)["states"] == ["BG"]


def test_the_real_list_of_block_grant_states_has_ten_states_and_its_source():
    from ledger import paths

    listed = grants.read_block_grant_states(paths.BLOCK_GRANT_STATES)
    assert listed["states"] == ["GA", "IL", "MI", "MO", "NH", "NC", "PA", "TN", "TX", "WI"]
    assert listed["source"] == "https://www.faa.gov/airports/aip/state_block"


def test_a_grant_number_used_twice_is_an_error(tmp_path):
    path = write_grant_workbook(tmp_path / "twice.xlsx", [], HEADER_2025, [GRANTS_2025[0], GRANTS_2025[0]])
    with pytest.raises(grants.GrantError, match="twice"):
        grants.read_grants(path, 2025)


@pytest.mark.parametrize("text, verbs, asset", [
    ("Rehabilitate Runway", ["Rehabilitate"], "Runway"),
    ("Reseal/Resurface Runway Pavement", ["Reseal", "Resurface"], "Runway Pavement"),
    ("Acquire and Install Electrical Emergency Generator", ["Acquire", "Install"], "Electrical Emergency Generator"),
    ("Construct or Improve Fuel Farm", ["Construct", "Improve"], "Fuel Farm"),
    ("Rehabiitate Deicing Containment Equipment", ["Rehabilitate"], "Deicing Containment Equipment"),
    ("Rehabilitate runway signage/markings", ["Rehabilitate"], "Runway Signage/Markings"),
    ("Obstruction Marking\\Lighting\\Removal", [], "Obstruction Marking/Lighting/Removal"),
    ("Update Airport Master Plan", ["Update"], "Airport Master Plan"),
])
def test_work_item_is_split_into_verbs_and_asset(text, verbs, asset):
    assert vocab.parse_item(text) == (verbs, asset)


@pytest.mark.parametrize("asset, on_runway, surface", [
    ("Runway", True, True),
    ("Runway Pavement Surface/Pavement Joints", True, True),
    ("Runway Lighting", True, False),
    ("Runway Visual Guidance System", True, False),
    ("Runway Safety Area", True, False),
    ("Taxiway", False, False),
])
def test_asset_flags(asset, on_runway, surface):
    assert vocab.asset_flags(asset) == {"on_runway": on_runway, "runway_surface": surface}


def test_sponsor_key_joins_spellings_but_not_states():
    assert grants.sponsor_key("City of Kenai", "AK") == grants.sponsor_key("CITY OF KENAI", "ak")
    assert grants.sponsor_key("Alaska DOT&PF", "AK") == "ALASKA DOT AND PF|AK"
    assert grants.sponsor_key("City of Springfield", "IL") != grants.sponsor_key("City of Springfield", "MO")


@pytest.mark.parametrize("one, other, same", [
    ("CLARK COUNTY", "County of Clark", True),
    ("TIPTON ARPT AUTHORITY", "Tipton Airport Authority", True),
    ("METRO KNOXVILLE ARPT AUTH", "Metropolitan Knoxville Airport Authority", True),
    ("CITY OF MT PLEASANT", "City of Mount Pleasant", True),
    ("KALAMAZOO CO", "County of Kalamazoo", True),
    ("NAVAJO NATION", "The Navajo Nation", True),
    # The words CITY, COUNTY and AUTHORITY tell bodies apart, so they are kept.
    ("CITY OF CEDAR RAPIDS", "The Cedar Rapids Airport Commission", False),
    ("CITY OF GRANT", "Grant County", False),
    ("CITY OF ELBA", "Elba Airport Authority", False),
])
def test_distinctive_words_decide_whether_two_spellings_are_one_owner(one, other, same):
    assert (grants.distinctive_words(one) == grants.distinctive_words(other)) is same


def test_the_sponsors_own_state_at_the_end_of_a_name_is_dropped():
    assert grants.distinctive_words("Town of Princeton, ME", "ME", "MAINE") == ["PRINCETON", "TOWN"]
    assert grants.distinctive_words("City of Ottumwa, Iowa", "IA", "IOWA") == ["CITY", "OTTUMWA"]
    # A state name that is the whole name stays.
    assert grants.distinctive_words("State of Vermont", "VT", "VERMONT") == ["STATE", "VERMONT"]
