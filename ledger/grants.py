"""Read one FAA Airport Improvement Program grant workbook into plain rows."""

from __future__ import annotations

import datetime as dt
import re
import warnings
from pathlib import Path
from typing import Dict, List, Optional

from ledger import vocab

COLUMNS = ("State", "City", "Worksite", "LocID", "Sponsor", "Grant Number", "Award Date", "Total Amount", "Project Summary")


class GrantError(Exception):
    """The workbook is not what the loader expects."""


def sponsor_key(name: str, state: Optional[str]) -> str:
    """One sponsor per name and state. 'City of Kenai' and 'CITY OF KENAI' are the same
    sponsor; 'CITY OF SPRINGFIELD' in two states is two sponsors."""
    text = (name or "").upper().replace("&", " AND ")
    text = re.sub(r"[^A-Z0-9]+", " ", text).strip()
    return "%s|%s" % (text, (state or "").strip().upper())


def loc_id_note(loc_id: str) -> str:
    """Why a grant's location code may not be an airport code."""
    if loc_id.startswith("*"):
        return "state-wide or state block grant code"
    if loc_id.startswith("+"):
        return "new airport, not in the airport file yet"
    if loc_id.startswith("@"):
        return "area-wide planning code"
    return "code not found in the airport cycles loaded"


def _clean(value) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def read_grants(path: Path, fiscal_year: int) -> List[Dict[str, object]]:
    """Return one dict per grant, each with its work items split out."""
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # the FAA workbooks carry a header that openpyxl cannot parse
        try:
            workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
        except Exception as error:  # openpyxl raises several unrelated types here
            raise GrantError("cannot open %s (%s)" % (path, error))
        sheet = workbook.worksheets[0]
        header = None
        grants: List[Dict[str, object]] = []
        seen = set()
        for row in sheet.iter_rows(values_only=True):
            if header is None:
                names = [_clean(cell) for cell in row]
                if "Grant Number" in names:
                    missing = [name for name in COLUMNS if name not in names]
                    if missing:
                        raise GrantError("%s lacks column(s): %s" % (path, ", ".join(missing)))
                    header = {name: names.index(name) for name in COLUMNS}
                continue
            number = _clean(row[header["Grant Number"]])
            if not number:
                continue
            if number in seen:
                raise GrantError("grant number %s appears twice in %s" % (number, path))
            seen.add(number)
            award = row[header["Award Date"]]
            if isinstance(award, dt.datetime):
                award = award.date()
            if not isinstance(award, dt.date):
                award = None
            total = row[header["Total Amount"]]
            state = _clean(row[header["State"]]).upper()
            sponsor = _clean(row[header["Sponsor"]])
            summary = _clean(row[header["Project Summary"]])
            items = []
            for position, text in enumerate(vocab.split_summary(summary), start=1):
                verbs, asset = vocab.parse_item(text)
                items.append({
                    "key": "%s#%d" % (number, position),
                    "name": text,
                    "text": text,
                    "position": position,
                    "verbs": verbs or [vocab.UNSTATED],
                    "verb_stated": bool(verbs),
                    "asset": asset,
                })
            grants.append({
                "key": number,
                "name": number,
                "fiscal_year": fiscal_year,
                "state": state,
                "city": _clean(row[header["City"]]),
                "worksite": _clean(row[header["Worksite"]]),
                "loc_id": _clean(row[header["LocID"]]).upper(),
                "sponsor": sponsor,
                "sponsor_key": sponsor_key(sponsor, state) if sponsor else None,
                "award_date": award.isoformat() if award else None,
                "total_usd": int(round(total)) if isinstance(total, (int, float)) else None,
                "summary": summary,
                "items": items,
            })
        workbook.close()
    if header is None:
        raise GrantError("%s has no header row with 'Grant Number'" % path)
    return grants
