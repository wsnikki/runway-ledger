"""`ledger brief <state>`: one state on one page, for an oversight analyst. Read-only.

The brief lists every paved runway at an open public-use airport of the state that is last
reported POOR or FAILED, in the six groups of rules R1 to R6. Each runway carries the
inspector's remark and either the quoted sentence of the award record or the reason it is in
its group. Owners that rule R12 flags in the state follow. Nothing is computed here: every
line is read from the findings and links the rules wrote.

The output is Markdown, which also reads as plain text.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Dict, List, Optional

from ledger import check, graph, paths, why

GROUPS = (
    ("R1", "The airport got runway money, and the award record shows it went to another runway"),
    ("R2", "The award record names this runway"),
    ("R3", "Runway money at the airport, still unknown which runway"),
    ("R4", "Eligible, paid directly by the FAA, and no runway work funded"),
    ("R5", "Outside the national plan, so no federal airport grant is possible"),
    ("R6", "Any federal money is hidden inside a state block grant"),
)
# In these groups a sentence of the award record is the evidence. In the others it is a reason.
WITH_SENTENCES = ("R1", "R2", "R3")

FIND_STATE = """
MATCH (s:State) WHERE s.key = $text OR toUpper(s.name) = $text
RETURN s.key AS key, s.name AS name, s.block_grant AS block_grant
"""

ALL_STATES = "MATCH (s:State) RETURN s.key AS key, s.name AS name ORDER BY key"

POOR = """
MATCH (s:State {key: $state})<-[:IN_STATE]-(a:Airport {public_use: true})-[:HAS_RUNWAY]->(w:Runway {kind: 'runway', paved: true})
MATCH (w)-[:HAS_READING]->(d:ConditionReading)-[:IN_CYCLE]->(c:DataCycle {latest: true})
WHERE d.grade IN ['POOR', 'FAILED']
OPTIONAL MATCH (w)<-[:ABOUT]-(f:Finding)-[:FROM_RULE]->(r:Rule)
WHERE r.key IN ['R1', 'R2', 'R3', 'R4', 'R5', 'R6']
RETURN a.key AS airport, a.arpt_id AS code, a.facility_name AS airport_name, a.city AS city, a.status AS status,
       a.military AS military, a.last_inspection AS inspected, w.key AS runway, w.rwy_id AS rwy_id,
       w.length_ft AS length_ft, w.surface AS surface, w.role AS role, w.closed AS closed, d.grade AS grade,
       d.remark AS remark, c.key AS cycle, r.key AS rule, f.detail AS detail,
       [(w)-[:HAS_READING]->(x:ConditionReading)-[:IN_CYCLE]->(y:DataCycle) | y.key + ' ' + coalesce(x.grade, 'no grade')] AS grades
ORDER BY code, rwy_id
"""

OWNERS = """
MATCH (o:Sponsor {state: $state})<-[:ABOUT]-(f:Finding)-[:FROM_RULE]->(r:Rule {slug: 'one-owner-two-airports'})
RETURN o.name AS owner, r.key AS rule, f.detail AS detail ORDER BY owner
"""

ITEM_STATE = {"FUNDS": "funds this runway", "RULED_OUT": "ruled out for this runway", "MAY_FUND": "a candidate only"}


class NoState(Exception):
    """The state is not in the store. The message is written for a person."""


def find_state(db, text: str) -> Dict[str, object]:
    wanted = " ".join(text.split()).upper()
    row = db.execute(FIND_STATE, {"text": wanted}).fetchone()
    if row is None:
        known = ", ".join(row["key"] for row in graph.rows(db, ALL_STATES))
        raise NoState("no state %s. Give the two-letter code or the name, for example CA or California. Codes: %s" % (text, known))
    return dict(row)


def _reason(detail: Optional[str]) -> str:
    """A finding's sentence without its opening 'POOR on 2026-11-26.': the brief says the grade once."""
    return re.sub(r"^(?:POOR|FAILED) on \d{4}-\d{2}-\d{2}\. ", "", detail or "")


def _money(amount) -> str:
    return "$" + format(amount, ",d") if amount is not None else "amount not given"


def _sentences(db, row: Dict[str, object]) -> List[str]:
    """The work items that touch this runway, each with its link state and its quoted sentence.

    A grant line can list the same work twice ("Reseal/Resurface Runway, Reseal/Resurface
    Runway"). Two such items with the same state and the same sentences are printed once."""
    airport, runway = why.find(db, row["code"], row["rwy_id"])
    found = why.evidence(db, airport, runway, with_paths=False)
    blocks: List[List[str]] = []
    for grant in found["grants"]:
        for item in grant["items"]:
            if item["state"] == "NONE" or not item["surface"]:
                continue
            state = ITEM_STATE[item["state"]]
            if item["state"] == "RULED_OUT":
                state += ", the sentence names %s" % ", ".join(sorted(item["funds"]))
            elif item["basis"] == "only runway":
                state += " by inference, as the only runway of the airport"
            elif item["basis"] == "grant text":
                state += ", by another sentence of the record"
            block = ["  - Grant %s, %s, awarded %s, \"%s\": %s." % (
                grant["grant"], _money(grant["usd"]), grant["awarded"] or "date not given", item["text"], state)]
            for quote in item["quotes"]:
                block.append("    > %s." % quote["quote"])
            if item["state"] == "FUNDS" and grant.get("pays_for") in why.PAYS_FOR_NOTE:
                block.append("    %s" % why.PAYS_FOR_NOTE[grant["pays_for"]])
            if not item["quotes"]:
                block.append("    No sentence of the award record names a runway for this work." if grant["record"]
                             else "    No award record was found for this grant.")
            if grant["record_url"]:
                block.append("    %s" % grant["record_url"])
            twice = sum(1 for other in grant["items"] if other["text"] == item["text"] and other["state"] == item["state"]
                        and other["quotes"] == item["quotes"])
            if twice > 1:
                block[0] = block[0].replace('": ', '" (listed %d times in the grant): ' % twice, 1)
            if block not in blocks:
                blocks.append(block)
    return [line for block in blocks for line in block]


def _entry(db, row: Dict[str, object]) -> List[str]:
    size = "%s ft" % format(row["length_ft"] or 0, ",d")
    grades = ", ".join(sorted(row["grades"]))
    lines = ["- **%s %s**, %s, %s. %s, %s, %s. Last reported grade in each cycle loaded: %s." % (
        row["code"], row["rwy_id"], row["airport_name"], row["city"], size, row["surface"] or "surface not given",
        row["role"] or "not listed today", grades)]
    lines.append("  - Inspector's remark: %s" % ('"%s"' % row["remark"] if row["remark"] else "none in the FAA file."))
    if row["rule"] in WITH_SENTENCES:
        lines.extend(_sentences(db, row))
    lines.append("  - %s" % _reason(row["detail"]))
    return lines


def _left_out(row: Dict[str, object]) -> str:
    if row["status"] != "O":
        why_out = "the airport is closed on the FAA record"
    elif row["military"]:
        why_out = "military ownership"
    elif row["closed"]:
        why_out = "closed by an FAA remark on the runway"
    else:
        why_out = "funded as the only runway, with no sentence that names it"
    return "%s %s (%s)" % (row["code"], row["rwy_id"], why_out)


def lines_of(db, state: Dict[str, object], store_name: str) -> List[str]:
    rows = [dict(row) for row in graph.rows(db, POOR, {"state": state["key"]})]
    owners = [dict(row) for row in graph.rows(db, OWNERS, {"state": state["key"]})]
    latest = graph.one(db, "MATCH (c:DataCycle {latest: true}) RETURN c.key AS key")
    years = check.years_text(db)
    grouped = [row for row in rows if row["rule"]]
    out = ["# Runway brief: %s (%s)" % (state["name"].title(), state["key"]), ""]
    out.append("Made by `ledger brief %s` from %s. FAA airport data of %s, FAA airport grants of %s, award records from "
               "USAspending.gov. United States federal data only." % (state["key"], store_name, latest, years))
    out.append("")
    one = len(grouped) == 1
    out.append("**%d paved %s at open public-use airports in %s %s last reported POOR or FAILED.** Each is in one "
               "group below, with the inspector's remark and the quoted sentence of the award record or the reason. A grade is "
               "the last word an inspector reported, not a measured index, and it does not say a runway cannot be used. A "
               "finding is a reason to look, never a verdict." % (
                   len(grouped), "runway" if one else "runways", state["name"].title(), "is" if one else "are"))
    if state["block_grant"]:
        out.append("")
        out.append("%s is a state block grant state: the FAA pays its smaller airports through the state, and those grants "
                   "name the state, not the airport." % state["name"].title())
    out.append("")
    out.append("| Group | Rule | Runways |")
    out.append("|---|---|---|")
    for rule, title in GROUPS:
        out.append("| %s | %s | %d |" % (title, rule, sum(1 for row in grouped if row["rule"] == rule)))
    for rule, title in GROUPS:
        mine = [row for row in grouped if row["rule"] == rule]
        if not mine:
            continue
        out.extend(["", "## %s (%s): %d" % (title, rule, len(mine)), ""])
        for row in mine:
            out.extend(_entry(db, row))
    if owners:
        out.extend(["", "## One owner, a poor runway with nothing funded here and runway money there (%s): %d" % (
            owners[0]["rule"], len(owners)), ""])
        for row in owners:
            out.append("- **%s**. %s" % (row["owner"], row["detail"]))
    rest = [row for row in rows if not row["rule"]]
    if rest:
        out.extend(["", "## Not in a group: %d" % len(rest), ""])
        out.append("Last reported POOR or FAILED, and left out of the six groups: %s." % "; ".join(_left_out(row) for row in rest))
    out.extend(["", "## What this brief cannot say", ""])
    out.append("- Grants before the fiscal years loaded, and state or local money, are not in it. A runway repaired with them "
               "shows as \"no runway work funded\".")
    out.append("- A link from a grant to a runway is not a finished repair. A grant can pay for design, for land, or for one phase.")
    out.append("- An amount is for the whole grant, not for one work item or one runway.")
    out.append("- For one runway in full: `ledger why <airport> <runway> --full`.")
    return out


def brief(store: Path, state_text: str, output: Optional[Path] = None, say: Callable[[str], None] = print) -> int:
    db = graph.open_store(store, read_only=True)
    try:
        try:
            state = find_state(db, state_text)
        except NoState as error:
            say("ledger: %s" % error)
            return 1
        lines = lines_of(db, state, Path(store).name)
    finally:
        db.close()
    if output is None:
        for line in lines:
            say(line)
        return 0
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    say("Wrote %s (%d lines)" % (paths.show(output), len(lines)))
    return 0
