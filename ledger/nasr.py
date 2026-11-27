"""Read one FAA NASR airport cycle (APT_BASE, APT_RWY, APT_CON, APT_RMK) into plain rows.

The input is the zip as the FAA publishes it, or a folder holding the same CSV files.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

# Lowest to highest. A grade the FAA file leaves empty has no rank.
GRADE_RANK = {"FAILED": 1, "POOR": 2, "FAIR": 3, "GOOD": 4, "EXCELLENT": 5}

PAVED_SURFACES = {"ASPH", "CONC", "PEM"}

# OWNERSHIP_TYPE_CODE: PU public, PR private, MA Air Force, MN Navy, MR Army, CG Coast Guard.
MILITARY_OWNERSHIP = ("MA", "MN", "MR", "CG")

BASE_COLUMNS = (
    "EFF_DATE", "SITE_NO", "SITE_TYPE_CODE", "STATE_CODE", "ARPT_ID", "CITY", "COUNTRY_CODE",
    "STATE_NAME", "ARPT_NAME", "OWNERSHIP_TYPE_CODE", "FACILITY_USE_CODE", "LAT_DECIMAL",
    "LONG_DECIMAL", "ARPT_STATUS", "ICAO_ID", "LAST_INSPECTION", "NASP_CODE", "FAR_139_TYPE_CODE",
)
RWY_COLUMNS = ("SITE_NO", "SITE_TYPE_CODE", "RWY_ID", "RWY_LEN", "RWY_WIDTH", "SURFACE_TYPE_CODE", "COND")
CON_COLUMNS = ("SITE_NO", "SITE_TYPE_CODE", "TITLE", "NAME")
RMK_COLUMNS = ("SITE_NO", "SITE_TYPE_CODE", "TAB_NAME", "REF_COL_NAME", "ELEMENT", "REMARK")

# A remark that closes the whole runway. Partial and seasonal closures ("NORTH 1000 FT CLSD",
# "CLSD NOV-APR", "CLSD TO NIGHT OPNS") do not match. This is a match on words, not a status field.
_CLOSED = re.compile(r"\bCLSD\s+(?:INDEF|PERM)|^(?:(?:RWY|RY)\s+)?(?:\S+\s+)?CLSD(?:\.|\s+DUE\s+TO\b|$)")
_CLOSED_IN_GENERAL = re.compile(r"^RWY\s+(\d{1,2}[LRC]?/\d{1,2}[LRC]?)\s+CLSD\s+(?:INDEF|PERM)")


class NasrError(Exception):
    """The cycle files are not what the loader expects."""


def airport_key(site_no: str, site_type: str) -> str:
    """The airport key. SITE_NO alone is not unique: two facilities can share one number
    and differ only by type (an airport and a heliport on the same site), so the key is both."""
    return "%s*%s" % (site_no.strip(), site_type.strip())


def runway_key(airport: str, rwy_id: str) -> str:
    return "%s|%s" % (airport, rwy_id.strip())


def reading_key(runway: str, cycle: str) -> str:
    return "%s@%s" % (runway, cycle)


def iso_date(text: str) -> Optional[str]:
    """'2026/11/26' -> '2026-11-26'. Empty or odd values give None."""
    match = re.match(r"^(\d{4})/(\d{2})/(\d{2})$", (text or "").strip())
    return "%s-%s-%s" % match.groups() if match else None


def runway_kind(rwy_id: str, surface: str) -> str:
    """The FAA runway file also lists helipads, water lanes and balloon launch sites."""
    if rwy_id.startswith("H"):
        return "helipad"
    if re.match(r"^B\d", rwy_id):
        return "balloon site"
    if surface == "WATER":
        return "water lane"
    return "runway"


def _surface_parts(surface: str) -> List[str]:
    return [part for part in re.split(r"[-/]", surface or "") if part]


def is_paved(surface: str) -> bool:
    """Paved, at least in its first-named part: ASPH, CONC, PEM, also ASPH-TURF."""
    parts = _surface_parts(surface)
    return bool(parts) and parts[0] in PAVED_SURFACES


def is_part_paved(surface: str) -> bool:
    """Paved in one part and not in another: ASPH-DIRT, CONC-TURF, ASPH-GRVL.

    The FAA wording for POOR and FAILED is about pavement cracks, so a finding about such a
    runway says that only part of it is paved."""
    parts = _surface_parts(surface)
    return is_paved(surface) and any(part not in PAVED_SURFACES for part in parts[1:])


def closes_runway(remark: str) -> bool:
    return bool(_CLOSED.search(" ".join((remark or "").upper().split())))


def _to_int(text: str) -> Optional[int]:
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return None


def _to_float(text: str) -> Optional[float]:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _has_member(source: Path, member: str) -> bool:
    source = Path(source)
    if source.is_dir():
        return (source / member).exists()
    try:
        with zipfile.ZipFile(source) as archive:
            return member in archive.namelist()
    except (zipfile.BadZipFile, OSError):
        return False


def _rows(source: Path, member: str, needed) -> Iterator[Dict[str, str]]:
    source = Path(source)
    if source.is_dir():
        path = source / member
        if not path.exists():
            raise NasrError("%s is missing from %s" % (member, source))
        handle = open(path, "r", encoding="latin-1", newline="")
        closer = handle
    else:
        try:
            archive = zipfile.ZipFile(source)
            handle = io.TextIOWrapper(archive.open(member), encoding="latin-1", newline="")
        except (KeyError, zipfile.BadZipFile, OSError) as error:
            raise NasrError("cannot read %s from %s (%s)" % (member, source, error))
        closer = archive
    try:
        reader = csv.DictReader(handle)
        missing = [name for name in needed if name not in (reader.fieldnames or [])]
        if missing:
            raise NasrError("%s in %s lacks column(s): %s" % (member, source, ", ".join(missing)))
        for row in reader:
            yield row
    finally:
        handle.close()
        if closer is not handle:
            closer.close()


def read_remarks(source: Path) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Return (condition remark per runway key, closing remark per runway key).

    The inspector's remark on a grade sits in APT_RMK.csv with REF_COL_NAME = COND. The FAA
    asks for one whenever the grade is POOR or FAILED. A cycle file without APT_RMK.csv gives
    no remarks."""
    condition: Dict[str, str] = {}
    closed: Dict[str, str] = {}
    if not _has_member(source, "APT_RMK.csv"):
        return condition, closed
    for row in _rows(source, "APT_RMK.csv", RMK_COLUMNS):
        text = " ".join(row["REMARK"].split())
        if not text:
            continue
        airport = airport_key(row["SITE_NO"], row["SITE_TYPE_CODE"])
        table, column = row["TAB_NAME"].strip(), row["REF_COL_NAME"].strip()
        if column == "COND":
            key = runway_key(airport, row["ELEMENT"])
            condition[key] = (condition[key] + " " + text) if key in condition else text
            if closes_runway(text):
                closed.setdefault(key, text)
        elif table == "RUNWAY" and column == "RWY_ID" and closes_runway(text):
            closed.setdefault(runway_key(airport, row["ELEMENT"]), text)
        elif column == "GENERAL_REMARK":
            match = _CLOSED_IN_GENERAL.match(text.upper())
            if match:
                closed.setdefault(runway_key(airport, match.group(1)), text)
    return condition, closed


def read_cycle(source: Path) -> Dict[str, object]:
    """Return {'cycle': ISO date, 'airports': [...], 'runways': [...]} for one cycle."""
    owners: Dict[str, str] = {}
    for row in _rows(source, "APT_CON.csv", CON_COLUMNS):
        if row["TITLE"].strip() == "OWNER" and row["NAME"].strip():
            owners[airport_key(row["SITE_NO"], row["SITE_TYPE_CODE"])] = " ".join(row["NAME"].split())

    cycles = set()
    airports: List[Dict[str, object]] = []
    seen = set()
    for row in _rows(source, "APT_BASE.csv", BASE_COLUMNS):
        key = airport_key(row["SITE_NO"], row["SITE_TYPE_CODE"])
        if key in seen:
            raise NasrError("airport key %s appears twice in %s" % (key, source))
        seen.add(key)
        cycles.add(iso_date(row["EFF_DATE"]))
        ownership = row["OWNERSHIP_TYPE_CODE"].strip()
        arpt_id = row["ARPT_ID"].strip()
        nasp_code = row["NASP_CODE"].strip()
        airports.append({
            "key": key,
            "site_no": row["SITE_NO"].strip(),
            "site_type": row["SITE_TYPE_CODE"].strip(),
            "arpt_id": arpt_id,
            "icao_id": row["ICAO_ID"].strip() or None,
            "name": "%s (%s)" % (" ".join(row["ARPT_NAME"].split()), arpt_id),
            "facility_name": " ".join(row["ARPT_NAME"].split()),
            "city": row["CITY"].strip(),
            "state": row["STATE_CODE"].strip() or None,
            "state_name": row["STATE_NAME"].strip() or None,
            "country": row["COUNTRY_CODE"].strip(),
            "ownership": ownership,
            "military": ownership in MILITARY_OWNERSHIP,
            "use": row["FACILITY_USE_CODE"].strip(),
            "public_use": row["FACILITY_USE_CODE"].strip() == "PU",
            # O operational, CI closed indefinitely, CP closed permanently.
            "status": row["ARPT_STATUS"].strip(),
            # The FAA layout: "N - NATIONAL PLAN OF INTEGRATED AIRPORT SYSTEMS (NPIAS)". An airport
            # must be in that plan to be eligible for a federal airport grant.
            "nasp_code": nasp_code or None,
            "npias": "N" in nasp_code,
            # A Part 139 certificate (airline service). Its absence stands in for "nonprimary".
            "part139": row["FAR_139_TYPE_CODE"].strip() or None,
            "lat": _to_float(row["LAT_DECIMAL"]),
            "lon": _to_float(row["LONG_DECIMAL"]),
            "last_inspection": iso_date(row["LAST_INSPECTION"]),
            # Owners of privately owned facilities are often private persons. They are not loaded.
            "owner": owners.get(key) if ownership != "PR" else None,
        })
    if len(cycles) != 1 or None in cycles:
        raise NasrError("%s does not carry exactly one effective date (found %s)" % (source, sorted(map(str, cycles))))
    cycle = cycles.pop()

    condition_remarks, closing_remarks = read_remarks(source)
    ids = {airport["key"]: airport["arpt_id"] for airport in airports}
    runways: List[Dict[str, object]] = []
    seen_runways = set()
    for row in _rows(source, "APT_RWY.csv", RWY_COLUMNS):
        airport = airport_key(row["SITE_NO"], row["SITE_TYPE_CODE"])
        if airport not in ids:
            raise NasrError("runway %s refers to airport %s, which is not in APT_BASE" % (row["RWY_ID"], airport))
        rwy_id = row["RWY_ID"].strip()
        key = runway_key(airport, rwy_id)
        if key in seen_runways:
            raise NasrError("runway key %s appears twice in %s" % (key, source))
        seen_runways.add(key)
        surface = row["SURFACE_TYPE_CODE"].strip()
        grade = row["COND"].strip().upper() or None
        runways.append({
            "key": key,
            "airport": airport,
            "rwy_id": rwy_id,
            "name": "%s %s" % (ids[airport], rwy_id),
            "length_ft": _to_int(row["RWY_LEN"]),
            "width_ft": _to_int(row["RWY_WIDTH"]),
            "surface": surface or None,
            "paved": is_paved(surface),
            "part_paved": is_part_paved(surface),
            "kind": runway_kind(rwy_id, surface),
            "grade": grade,
            "grade_rank": GRADE_RANK.get(grade) if grade else None,
            "remark": condition_remarks.get(key),
            "closed": key in closing_remarks,
            "closed_remark": closing_remarks.get(key),
        })
    return {"cycle": cycle, "airports": airports, "runways": runways}
