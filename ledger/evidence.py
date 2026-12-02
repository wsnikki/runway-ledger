"""`ledger evidence <airport> <runway> --json`: one runway, for a program or an agent.

It is the same evidence that `ledger why` prints, in one fixed shape. Money is filed under
three keys that are never mixed:

    funds      certain. Each entry has its basis and, when the basis is text, the sentence.
    may_fund   a candidate only. Nothing may be claimed from it.
    ruled_out  the work item's own sentence names another runway of the airport.

Every quoted sentence carries its address: the id of the Mention node, the id of the award
record on USAspending.gov, and the web address of that record. The shape is documented in
docs/agent/evidence-json.md and named by the `format` field. A change of shape changes that name.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Dict, List

from ledger import graph, why

FORMAT = "runway-ledger/evidence/2"

STATES = (("FUNDS", "funds"), ("MAY_FUND", "may_fund"), ("RULED_OUT", "ruled_out"))

MAY_CLAIM = {
    "funds": "This work item pays for this runway. Say the basis. 'only runway' is an inference from the register, "
             "not a statement of the record. Say what the record says the grant pays for (record_pays_for): "
             "land acquisition, design and an environmental study are not work on the pavement. A grant is not a finished repair.",
    "may_fund": "Nothing. The grant names the airport, and this runway is one of several it has. "
                "Say: the record does not say which runway.",
    "ruled_out": "This work item did not pay for this runway: its own sentence names another runway. Quote the sentence.",
}

RULE_OF_LINK = "MATCH (:WorkItem {key: $item})-[l:FUNDS|RULED_OUT]->(:Runway {key: $runway}) RETURN type(l) AS kind, l.rule AS rule"


def sentence(quote: Dict[str, object], grant: Dict[str, object]) -> Dict[str, object]:
    """One quoted sentence with its address."""
    return {
        "quote": quote["quote"],
        "names": sorted(quote.get("names") or []),
        "as_written": list(quote.get("designators") or []),
        "not_on_register": list(quote.get("unmatched") or []),
        "matched_to_item_by": quote["basis"],
        "mention": quote["mention"],
        "record": grant["record"],
        "record_url": grant["record_url"],
    }


def why_open(has_record: bool, sentences: List[Dict[str, object]], today) -> str:
    """Why a candidate is still only a candidate, in one sentence."""
    if not has_record:
        return "No award record was found for this grant."
    if not sentences:
        return "The award record names no runway for this work."
    strangers = sorted({name for sentence in sentences for name in sentence["names"] + sentence["not_on_register"]
                        if name not in today})
    if strangers:
        return "The sentence names %s, which the register does not list for this airport today." % ", ".join(strangers)
    if all(sentence["matched_to_item_by"] == "grant text" for sentence in sentences):
        return ("Another sentence of the record names %s. It is not this work item's own sentence, so it rules "
                "nothing out." % ", ".join(sorted({name for sentence in sentences for name in sentence["names"]})))
    return "The sentence does not settle it."


def money_entry(item: Dict[str, object], grant: Dict[str, object], rule, today) -> Dict[str, object]:
    entry = {
        "grant": grant["grant"],
        "fiscal_year": grant["year"],
        "awarded": grant["awarded"],
        "grant_usd": grant["usd"],
        "recipient": grant["sponsor"],
        "state_block_grant": grant["block_grant"],
        "work_item": item["key"],
        "work": item["text"],
        "on_runway_surface": bool(item["surface"]),
        "record": grant["record"],
        "record_url": grant["record_url"],
        "record_phases": list(grant["phases"]),
        "record_pays_for": grant["pays_for"],
        "design_only": grant["design_only"],
        "sentences": [sentence(quote, grant) for quote in item["quotes"]],
    }
    if item["state"] == "FUNDS":
        entry["basis"] = item["basis"]
        entry["rule"] = rule
    elif item["state"] == "RULED_OUT":
        entry["rule"] = rule
        entry["funds_instead"] = sorted(item["funds"])
    else:
        entry["candidates"] = item["candidates"]
        entry["why_open"] = why_open(bool(grant["record"]), entry["sentences"], today)
    return entry


def shape(db, found: Dict[str, object]) -> Dict[str, object]:
    """Turn what `why.evidence` found into the documented shape."""
    airport, runway = found["airport"], found["runway"]
    money: Dict[str, List[Dict[str, object]]] = {key: [] for _, key in STATES}
    keys = dict(STATES)
    other_work = 0
    today = {other["rwy_id"] for other in found["siblings"] if other.get("current")}
    for grant in found["grants"]:
        for item in grant["items"]:
            if item["state"] not in keys:
                other_work += 1
                continue
            rule = None
            if item["state"] != "MAY_FUND":
                row = db.execute(RULE_OF_LINK, {"item": item["key"], "runway": runway["key"]}).fetchone()
                rule = row["rule"] if row else None
            money[keys[item["state"]]].append(money_entry(item, grant, rule, today))
    return {
        "format": FORMAT,
        "verdict": found["verdict"],
        "airport": {
            "code": airport["arpt_id"], "icao": airport.get("icao_id"), "name": airport["facility_name"],
            "city": airport.get("city"), "state": airport.get("state"), "key": airport["key"],
            "public_use": bool(airport.get("public_use")), "in_national_plan": bool(airport.get("npias")),
            "state_block_grant_state": bool(airport.get("block_grant_state")),
            "owners": [owner["name"] for owner in found["owners"]],
            "runways_today": [{"runway": other["rwy_id"], "last_reported": other["grade"]}
                              for other in found["siblings"] if other.get("current")],
        },
        "runway": {
            "runway": runway["rwy_id"], "key": runway["key"], "length_ft": runway.get("length_ft"),
            "width_ft": runway.get("width_ft"), "surface": runway.get("surface"), "paved": bool(runway.get("paved")),
            "role": runway.get("role"), "closed": bool(runway.get("closed")), "on_register_today": bool(runway.get("current")),
            "last_reported": runway.get("grade"),
        },
        "readings": [{"cycle": reading["cycle"], "grade": reading["grade"], "inspected": reading["inspected"],
                      "remark": reading["remark"], "latest": bool(reading["latest"])} for reading in found["readings"]],
        "money": money,
        "counts": {"funds": len(money["funds"]), "may_fund": len(money["may_fund"]),
                   "ruled_out": len(money["ruled_out"]), "work_items_not_on_a_runway": other_work,
                   "grants_for_the_airport": len(found["grants"])},
        "grant_years_loaded": found["years"],
        "findings": [{"rule": finding["rule"], "name": finding["slug"], "at": finding["at"], "about": finding["about"],
                      "subject": finding["subject"], "detail": finding["detail"], "says": finding["says"],
                      "key": finding["key"]} for finding in found["findings"]],
        "may_claim": MAY_CLAIM,
        "limits": [
            "A grade is the last reported value, never a checked truth.",
            "A finding is a reason to look, not a verdict.",
            "An amount is for the whole grant, not for one work item or one runway.",
            "No grant listed is not proof of no money: in a state block grant state the money is paid to the state.",
        ],
    }


def lookup(db, airport_code: str, runway_id: str) -> Dict[str, object]:
    """The evidence of one runway as plain values. Raises why.NotFound with a message for a person."""
    airport, runway = why.find(db, airport_code, runway_id)
    found = why.evidence(db, airport, runway, with_paths=False)
    return why.to_plain(shape(db, found))


def evidence(store: Path, airport_code: str, runway_id: str, say: Callable[[str], None] = print) -> int:
    db = graph.open_store(store, read_only=True)
    try:
        try:
            out = lookup(db, airport_code, runway_id)
        except why.NotFound as error:
            say(json.dumps({"format": FORMAT, "error": str(error)}, indent=2))
            return 1
    finally:
        db.close()
    say(json.dumps(out, indent=2))
    return 0
