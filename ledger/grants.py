"""Read one FAA airport grant workbook into plain rows.

The FAA calls these files "AIP grant histories". They also hold the infrastructure-law
programmes (the AIG and ATRM columns), so a grant here is any FAA airport grant of the year.
"""

from __future__ import annotations

import datetime as dt
import re
import warnings
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from ledger import vocab

COLUMNS = ("State", "City", "Worksite", "LocID", "Sponsor", "Grant Number", "Award Date", "Total Amount", "Project Summary")

# Where the money of a grant comes from. Column name in the workbook -> property on the Grant.
# The 2024 workbook names two columns differently; both spellings are listed.
FUND_COLUMNS = {
    "Entitlement": "entitlement_usd",
    "Discretionary": "discretionary_usd",
    "Discretionary Noise": "discretionary_noise_usd",
    "SUM(DISC_NOISE_AMT)": "discretionary_noise_usd",
    "Discretionary MAP": "discretionary_map_usd",
    "SUM(DISC_MAP_AMT)": "discretionary_map_usd",
    "Supp Discretionary": "supp_discretionary_usd",
    "CARES": "cares_usd",
    "Econ Recover": "econ_recover_usd",
    "AIG": "aig_usd",
    "FCT": "fct_usd",
    "FCT2": "fct2_usd",
    "AFR": "afr_usd",
    "ATRM": "atrm_usd",
}
FUND_PROPERTIES = tuple(dict.fromkeys(FUND_COLUMNS.values()))
FUND_NAMES = {
    "entitlement_usd": "entitlement", "discretionary_usd": "discretionary",
    "discretionary_noise_usd": "discretionary (noise)", "discretionary_map_usd": "discretionary (military airport)",
    "supp_discretionary_usd": "supplemental discretionary", "cares_usd": "CARES Act",
    "econ_recover_usd": "economic recovery", "aig_usd": "infrastructure law (AIG)",
    "fct_usd": "contract towers (FCT)", "fct2_usd": "contract towers (FCT2)", "afr_usd": "AFR",
    "atrm_usd": "infrastructure law, terminals (ATRM)",
}

# Spellings in the owner and sponsor names that mean one word.
_ABBREVIATIONS = {
    "ARPT": "AIRPORT", "APT": "AIRPORT", "AUTH": "AUTHORITY", "AUTHO": "AUTHORITY", "DEPT": "DEPARTMENT",
    "COMM": "COMMISSION", "CMSN": "COMMISSION", "COMMN": "COMMISSION", "BD": "BOARD", "MUNI": "MUNICIPAL",
    "RGNL": "REGIONAL", "REG": "REGIONAL", "REGL": "REGIONAL", "INTL": "INTERNATIONAL", "DIV": "DIVISION",
    "TRANSN": "TRANSPORTATION", "TRANS": "TRANSPORTATION", "CO": "COUNTY", "CNTY": "COUNTY", "CTY": "COUNTY",
    "DIST": "DISTRICT", "GOVT": "GOVERNMENT", "ADMIN": "ADMINISTRATION", "AVN": "AVIATION",
    "TWP": "TOWNSHIP", "ST": "SAINT", "STE": "SAINTE", "MT": "MOUNT", "FT": "FORT", "UNIV": "UNIVERSITY",
    "METRO": "METROPOLITAN",
}
_SMALL_WORDS = {"OF", "THE", "AND", "FOR", "A", "AN", "IN", "AT", "BY", "ITS", "DBA"}


class GrantError(Exception):
    """The workbook is not what the loader expects."""


def sponsor_key(name: str, state: Optional[str]) -> str:
    """One sponsor per name and state. 'City of Kenai' and 'CITY OF KENAI' are the same
    sponsor; 'CITY OF SPRINGFIELD' in two states is two sponsors."""
    text = (name or "").upper().replace("&", " AND ")
    text = re.sub(r"[^A-Z0-9]+", " ", text).strip()
    return "%s|%s" % (text, (state or "").strip().upper())


def distinctive_words(name: str, state: Optional[str] = None, state_name: Optional[str] = None) -> List[str]:
    """The words that tell one owner from another, sorted, each once.

    'County of Clark' and 'CLARK COUNTY' both give ['CLARK', 'COUNTY']. Small joining words
    are dropped, common abbreviations are spelled out, and the sponsor's own state at the end
    of the name ('Town of Princeton, ME') is dropped. Words such as CITY, COUNTY and AUTHORITY
    stay: 'City of Grant' and 'Grant County' are two bodies.
    """
    text = (name or "").upper().replace("&", " AND ").replace("'", "")
    # "Town of Princeton, ME": the state after the last comma says where, not who.
    head, comma, tail = text.rpartition(",")
    if comma and " ".join(tail.split()) in ((state or "").upper(), (state_name or "").upper()) and tail.strip():
        text = head
    words = re.sub(r"[^A-Z0-9]+", " ", text).split()
    found = set()
    for word in words:
        word = _ABBREVIATIONS.get(word, word)
        if word == "DOT":
            found.update(("DEPARTMENT", "TRANSPORTATION"))
        elif word not in _SMALL_WORDS:
            found.add(word)
    return sorted(found)


def loc_id_note(loc_id: str) -> str:
    """Why a grant's location code may not be an airport code."""
    if loc_id.startswith("*"):
        return "state-wide or state block grant code"
    if loc_id.startswith("+"):
        return "new airport, not in the airport file yet"
    if loc_id.startswith("@"):
        return "area-wide planning code"
    return "code not found in the airport cycles loaded"


def is_block_grant(number: str) -> bool:
    """A state block grant carries SBGP where an airport grant carries the airport's number."""
    return "-SBGP-" in (number or "").upper()


def read_block_grant_states(path: Path) -> Dict[str, object]:
    """The states of the FAA State Block Grant Program, from the small data file."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
    except (OSError, yaml.YAMLError) as error:
        raise GrantError("cannot read %s (%s)" % (path, error))
    states = [str(entry["code"]).upper() for entry in data.get("states") or []]
    return {"source": str(data.get("source") or ""), "read_on": str(data.get("read_on") or ""), "states": states}


def _clean(value) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def _dollars(value) -> Optional[int]:
    return int(round(value)) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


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
        funds: Dict[str, int] = {}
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
                    funds = {FUND_COLUMNS[name]: names.index(name) for name in names if name in FUND_COLUMNS}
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
            grant = {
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
                "total_usd": _dollars(row[header["Total Amount"]]),
                "summary": summary,
                "block_grant": is_block_grant(number),
                "items": items,
            }
            # The split of the total by kind of money. A zero is left out, so only real parts show.
            for name in FUND_PROPERTIES:
                amount = _dollars(row[funds[name]]) if name in funds else None
                grant[name] = amount or None
            grants.append(grant)
        workbook.close()
    if header is None:
        raise GrantError("%s has no header row with 'Grant Number'" % path)
    return grants


def paid_from(grant: Dict[str, object]) -> str:
    """'entitlement $150,000; infrastructure law (AIG) $300,000', from the split columns."""
    parts = ["%s $%s" % (FUND_NAMES[name], format(grant[name], ",d")) for name in FUND_PROPERTIES if grant.get(name)]
    return "; ".join(parts)
