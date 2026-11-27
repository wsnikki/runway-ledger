"""Read one FAA NASR airport cycle (APT_BASE, APT_RWY, APT_CON) into plain rows.

The input is the zip as the FAA publishes it, or a folder holding the same CSV files.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from typing import Dict, Iterator, List, Optional

# Lowest to highest. A grade the FAA file leaves empty has no rank.
GRADE_RANK = {"FAILED": 1, "POOR": 2, "FAIR": 3, "GOOD": 4, "EXCELLENT": 5}

PAVED_SURFACES = {"ASPH", "CONC", "PEM"}

BASE_COLUMNS = (
    "EFF_DATE", "SITE_NO", "SITE_TYPE_CODE", "STATE_CODE", "ARPT_ID", "CITY", "COUNTRY_CODE",
    "STATE_NAME", "ARPT_NAME", "OWNERSHIP_TYPE_CODE", "FACILITY_USE_CODE", "LAT_DECIMAL",
    "LONG_DECIMAL", "ARPT_STATUS", "ICAO_ID", "LAST_INSPECTION",
)
RWY_COLUMNS = ("SITE_NO", "SITE_TYPE_CODE", "RWY_ID", "RWY_LEN", "RWY_WIDTH", "SURFACE_TYPE_CODE", "COND")
CON_COLUMNS = ("SITE_NO", "SITE_TYPE_CODE", "TITLE", "NAME")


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


def is_paved(surface: str) -> bool:
    first = re.split(r"[-/]", surface or "")[0]
    return first in PAVED_SURFACES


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
            "use": row["FACILITY_USE_CODE"].strip(),
            "public_use": row["FACILITY_USE_CODE"].strip() == "PU",
            "status": row["ARPT_STATUS"].strip(),
            "lat": _to_float(row["LAT_DECIMAL"]),
            "lon": _to_float(row["LONG_DECIMAL"]),
            "last_inspection": iso_date(row["LAST_INSPECTION"]),
            # Owners of privately owned facilities are often private persons. They are not loaded.
            "owner": owners.get(key) if ownership != "PR" else None,
        })
    if len(cycles) != 1 or None in cycles:
        raise NasrError("%s does not carry exactly one effective date (found %s)" % (source, sorted(map(str, cycles))))
    cycle = cycles.pop()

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
            "kind": runway_kind(rwy_id, surface),
            "grade": grade,
            "grade_rank": GRADE_RANK.get(grade) if grade else None,
        })
    return {"cycle": cycle, "airports": airports, "runways": runways}
