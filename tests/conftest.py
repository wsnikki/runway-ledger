"""Test fixtures. Everything here is invented and small; no FAA file and no network is needed.

The fixture world, in two cycles (2026-10-29 and 2026-11-26). TS is a state paid directly by
the FAA; BG is a state block grant state.

  ONE  one runway (18/36, FAIR then POOR) and a helipad. Two runway grants: the record of the
       first names 18/36 and speaks only of design; the second has no record ('only runway').
  TWO  two runways (09/27 POOR, 04/22). One grant. The record's sentence names 4/22, so the
       work item FUNDS 04/22 and is RULED_OUT for 09/27: the money went to the other runway.
  NIL  three runways (two paved and POOR or FAILED, one turf). Eligible, and no runway work.
  HEL  a private heliport with the same SITE_NO as NIL: only the type code tells them apart.
  OLD  renamed NEW in the second cycle. Runway 13/31 becomes 14/32; runway 02/20 is gone.
       A grant record still names 13/31: the text and the register disagree.
  PRV  a private strip with no grade.
  GON  an airport that is gone in the second cycle.
  OUT  public-use but outside the national plan, part-paved runway, POOR.
  BLK  in the block grant state, POOR: any money is hidden inside a state grant.
  BLN  in the block grant state, POOR: a block grant record names the airport and the runway.
  MIL  military; CLS runway closed by an FAA remark; SHT airport closed. All POOR, all left out.
  IMP  one runway, POOR then GOOD, with a grant in between. Same owner as NIL, other spelling.
  UNK  two runways, one POOR. A runway grant with no record: still unknown which runway.
"""

from __future__ import annotations

import datetime as dt
import shutil
import zipfile
from pathlib import Path

import openpyxl
import pytest

from ledger import build, graph, ontology, paths, sources

FIXTURES = Path(__file__).parent / "fixtures"
CYCLES = ("2026-10-29", "2026-11-26")
YEARS = (2025, 2026)
CLASSES = FIXTURES / "classes.yaml"
AWARDS = FIXTURES / "awards.jsonl"
BLOCK_STATES = FIXTURES / "block-grant-states.yaml"

HEADER_2025 = ["State", "City", "Worksite", "LocID", "Sponsor", "Grant Number", "Award Date", "Entitlement",
               "Discretionary", "Total Amount", "Project Summary"]
GRANTS_2025 = [
    ["TS", "Oneville", "One Runway Field", "ONE", "City of Oneville", "3-99-0001-001-2025", dt.datetime(2024, 10, 15),
     500000, 0, 500000, "Rehabilitate Runway, Reconstruct Taxiway Lighting"],
    ["TS", "Oldham", "Renamed Regional", "OLD", "City of Oldham", "3-99-0005-001-2025", dt.datetime(2025, 7, 1),
     100000, 0, 100000, "Update Airport Master Plan"],
    ["BG", "", "Block State Block Grant Program", "*BGB", "Block State Department of Transportation",
     "3-98-SBGP-001-2025", dt.datetime(2025, 8, 1), 900000, 0, 900000,
     "State Block Grant Program Nonprimary/Cargo/State Apportionment Allocation, Rehabilitate Runway"],
]
# The FY2026 workbook of the FAA has a different top: one title row, then the header, and more columns.
HEADER_2026 = ["State", "City", "Worksite", "LocID", "Sponsor", "Grant Number", "Award Date", "Entitlement",
               "Discretionary", "AIG", "FCT2", "AFR", "Total Amount", "Project Summary"]
GRANTS_2026 = [
    ["TS", "Twotown", "Two Runway Municipal", "TWO", "Twotown Airport Authority", "3-99-0002-001-2026",
     dt.datetime(2026, 8, 10), 150000, 100000, 0, 0, 0, 250000.4, "Reseal/Resurface Runway, Install Runway Lighting"],
    ["TS", "Nilburg", "No Grant Field", "NIL", "Test County", "3-99-0003-001-2026", dt.datetime(2026, 7, 7),
     80000, 0, 0, 0, 0, 80000, "Acquire Snow Removal Equipment, Obstruction Marking/Lighting/Removal"],
    ["TS", "Oneville", "One Runway Field", "ONE", "City of Oneville", "3-99-0001-002-2026", dt.datetime(2026, 9, 1),
     120000, 0, 0, 0, 0, 120000, "Reconstruct Runway"],
    ["TS", "Oldham", "Renamed Regional", "NEW", "Oldham Airport Board", "3-99-0005-002-2026", dt.datetime(2026, 7, 15),
     0, 0, 300000, 0, 0, 300000, "Rehabilitate Runway"],
    ["BG", "", "Block State Block Grant Program", "*BGB", "Block State Department of Transportation",
     "3-98-SBGP-002-2026", dt.datetime(2026, 9, 18), 700000, 0, 0, 0, 0, 700000, "Rehabilitate Runway"],
    ["TS", "Betterton", "Improved Field", "IMP", "County of Test", "3-99-0014-001-2026", dt.datetime(2026, 11, 2),
     900000, 0, 0, 0, 0, 900000, "Reconstruct Runway"],
    ["TS", "Unknownville", "Unknown Money Regional", "UNK", "Unknownville Airport Authority", "3-99-0015-001-2026",
     dt.datetime(2026, 6, 6), 400000, 0, 0, 0, 0, 400000, "Rehabilitate Runway"],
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


def quiet(line) -> None:
    pass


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


def build_world(store: Path, raw_dir: Path, classes: Path = CLASSES, rules: Path = paths.RULES) -> dict:
    """Build the fixture world exactly as `ledger build` does, offline, with the fixture award records."""
    return build.build(store, raw_dir, CYCLES, YEARS, classes, rules, offline=True, awards_path=AWARDS,
                       block_states_path=BLOCK_STATES, say=quiet)


@pytest.fixture(scope="session")
def store(tmp_path_factory, raw_dir) -> Path:
    """The fixture world as a store file. Tests open it read-only and must not change it."""
    path = tmp_path_factory.mktemp("store") / "test-ledger.rl"
    build_world(path, raw_dir)
    return path


@pytest.fixture()
def db(store):
    connection = graph.open_store(store, read_only=True)
    yield connection
    connection.close()


@pytest.fixture()
def store_copy(store, tmp_path) -> Path:
    """A private copy of the store file for a test that writes to it."""
    copy = tmp_path / "copy.rl"
    shutil.copy(store, copy)
    return copy


@pytest.fixture()
def memory(raw_dir):
    """The fixture world loaded into a store in memory: a copy that a test may change freely."""
    read = build.read_sources(raw_dir, CYCLES, YEARS, offline=True, awards_path=AWARDS,
                              block_states_path=BLOCK_STATES, say=quiet)
    classes, links = ontology.load_classes(CLASSES)
    rules = ontology.load_rules(paths.RULES)
    connection = graph.open_store(":memory:")
    build.load(connection, read["loaded"], read["grants"], read["records"], read["files"], read["block_states"],
               classes, links, rules, say=quiet)
    yield connection
    connection.close()
