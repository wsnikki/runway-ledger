"""Test fixtures. Everything here is invented and small; no FAA file is needed to run the tests.

The fixture world, in two cycles (2026-10-29 and 2026-11-26):

  ONE  one runway (18/36, FAIR then POOR) and a helipad. Runway surface grants -> FUNDS.
  TWO  two runways (09/27 POOR, 04/22 GOOD). A runway surface grant -> MAY_FUND each.
  NIL  three runways (two paved and POOR or FAILED, one turf). No runway work funded.
  HEL  a private heliport with the same SITE_NO as NIL: only the type code tells them apart.
  OLD  renamed NEW in the second cycle. Runway 13/31 becomes 14/32; runway 02/20 is gone.
  PRV  a private strip with no grade.
  GON  an airport that is gone in the second cycle.
"""

from __future__ import annotations

import datetime as dt
import shutil
import zipfile
from pathlib import Path

import openpyxl
import pytest

from ledger import build, check, graph, paths, sources

FIXTURES = Path(__file__).parent / "fixtures"
CYCLES = ("2026-10-29", "2026-11-26")

HEADER_2025 = ["State", "City", "Worksite", "LocID", "Sponsor", "Grant Number", "Award Date", "Entitlement",
               "Discretionary", "Total Amount", "Project Summary"]
GRANTS_2025 = [
    ["TS", "Oneville", "One Runway Field", "ONE", "City of Oneville", "3-99-0001-001-2025", dt.datetime(2025, 6, 1),
     500000, 0, 500000, "Rehabilitate Runway, Reconstruct Taxiway Lighting"],
    ["TS", "Oldham", "Renamed Regional", "OLD", "City of Oldham", "3-99-0005-001-2025", dt.datetime(2025, 7, 1),
     100000, 0, 100000, "Update Airport Master Plan"],
    ["TS", "", "Test State Block Grant Program", "*TSB", "Test State Department of Transportation",
     "3-99-SBGP-001-2025", dt.datetime(2025, 8, 1), 900000, 0, 900000,
     "State Block Grant Program Nonprimary/Cargo/State Apportionment Allocation"],
]
# The FY2026 workbook of the FAA has a different top: one title row, then the header, and more columns.
HEADER_2026 = ["State", "City", "Worksite", "LocID", "Sponsor", "Grant Number", "Award Date", "Entitlement",
               "Discretionary", "FCT2", "AFR", "Total Amount", "Project Summary"]
GRANTS_2026 = [
    ["TS", "Twotown", "Two Runway Municipal", "TWO", "Twotown Airport Authority", "3-99-0002-001-2026",
     dt.datetime(2026, 8, 10), 250000, 0, 0, 0, 250000.4, "Reseal/Resurface Runway, Install Runway Lighting"],
    ["TS", "Nilburg", "No Grant Field", "NIL", "Test County", "3-99-0003-001-2026", dt.datetime(2026, 7, 7),
     80000, 0, 0, 0, 80000, "Acquire Snow Removal Equipment, Obstruction Marking/Lighting/Removal"],
    ["TS", "Oneville", "One Runway Field", "ONE", "City of Oneville", "3-99-0001-002-2026", dt.datetime(2026, 9, 1),
     120000, 0, 0, 0, 120000, "Reconstruct Runway"],
]


def write_grant_workbook(path: Path, title_rows, header, rows) -> Path:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    for row in title_rows:
        sheet.append(row)
    sheet.append(header)
    for row in rows:
        sheet.append(row)
    workbook.save(path)
    return path


@pytest.fixture(scope="session")
def raw_dir(tmp_path_factory) -> Path:
    """A folder that looks like data/raw after a download: one zip per cycle, one workbook per year."""
    raw = tmp_path_factory.mktemp("raw")
    for cycle in CYCLES:
        with zipfile.ZipFile(sources.cycle_file(raw, cycle), "w") as archive:
            for member in sources.APT_MEMBERS:
                archive.write(FIXTURES / "cycles" / cycle / member, member)
    write_grant_workbook(sources.grant_file(raw, 2025), [["FY 2025 FAA Grant Detail Report"], []], HEADER_2025, GRANTS_2025)
    write_grant_workbook(sources.grant_file(raw, 2026), [["#VALUE!", "FY 2026 FAA Grant Detail Report"]], HEADER_2026, GRANTS_2026)
    return raw


@pytest.fixture(scope="session")
def store(tmp_path_factory, raw_dir) -> Path:
    """The fixture world built and checked, exactly as `ledger build` and `ledger check` do it."""
    path = tmp_path_factory.mktemp("store") / "test-ledger.rl"
    quiet = lambda line: None
    build.build(path, raw_dir, CYCLES, (2025, 2026), FIXTURES / "classes.yaml", paths.RULES, offline=True, say=quiet)
    check.check(path, FIXTURES / "classes.yaml", paths.RULES, say=quiet)
    return path


@pytest.fixture()
def db(store):
    connection = graph.open_store(store, read_only=True)
    yield connection
    connection.close()


@pytest.fixture()
def store_copy(store, tmp_path) -> Path:
    """A private copy for a test that writes to the store."""
    copy = tmp_path / "copy.rl"
    shutil.copy(store, copy)
    return copy
