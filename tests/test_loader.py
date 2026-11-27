"""The readers: one FAA airport cycle, one grant workbook, one work item."""

from __future__ import annotations

import shutil

import pytest

from ledger import grants, nasr, sources, vocab
from tests.conftest import FIXTURES, GRANTS_2025, HEADER_2025, write_grant_workbook


def test_cycle_reads_from_a_folder_and_from_a_zip(raw_dir):
    from_folder = nasr.read_cycle(FIXTURES / "cycles" / "2026-10-29")
    from_zip = nasr.read_cycle(sources.cycle_file(raw_dir, "2026-10-29"))
    assert from_folder == from_zip
    assert from_zip["cycle"] == "2026-10-29"
    assert len(from_zip["airports"]) == 7
    assert len(from_zip["runways"]) == 12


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


def test_grant_workbook_with_either_header_layout(raw_dir):
    first = grants.read_grants(sources.grant_file(raw_dir, 2025), 2025)
    second = grants.read_grants(sources.grant_file(raw_dir, 2026), 2026)
    assert [grant["key"] for grant in first] == ["3-99-0001-001-2025", "3-99-0005-001-2025", "3-99-SBGP-001-2025"]
    assert len(second) == 3
    grant = first[0]
    assert grant["fiscal_year"] == 2025
    assert grant["award_date"] == "2025-06-01"
    assert grant["total_usd"] == 500000
    assert grant["sponsor_key"] == "CITY OF ONEVILLE|TS"
    assert [item["text"] for item in grant["items"]] == ["Rehabilitate Runway", "Reconstruct Taxiway Lighting"]
    assert [item["key"] for item in grant["items"]] == ["3-99-0001-001-2025#1", "3-99-0001-001-2025#2"]
    # A total with cents is rounded to whole dollars.
    assert second[0]["total_usd"] == 250000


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
