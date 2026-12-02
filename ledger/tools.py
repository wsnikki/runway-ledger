"""Three questions an agent asks, each answered in one read-only call.

    which_runway(grant)           which runway did this grant pay for, and what is the sentence
    why_flagged(airport, runway)  the three link states of one runway, its readings, its findings
    ruled_out(airport)            every runway of an airport that a sentence rules out, with the sentence

Each function takes an open connection and returns plain values. Nothing here writes. The
answers never turn a candidate (MAY_FUND) into money: where the record does not name a runway,
the answer says so in its first line, `answer`.

`ledger mcp` serves these three over MCP (ledger/mcp_server.py). `ledger evidence` prints the
second one.
"""

from __future__ import annotations

from typing import Dict, List

from ledger import evidence, graph, why

FORMAT_WHICH = "runway-ledger/which-runway/2"
FORMAT_RULED_OUT = "runway-ledger/ruled-out/1"

NOT_SAID = "The record does not say which runway."

GRANT = """
MATCH (g:Grant {key: $grant})
OPTIONAL MATCH (g)-[:IN_YEAR]->(y:FiscalYear)
OPTIONAL MATCH (s:Sponsor)-[:RECEIVED]->(g)
OPTIONAL MATCH (g)-[:FOR_AIRPORT]->(a:Airport)
OPTIONAL MATCH (g)-[:FOR_STATE]->(state:State)
OPTIONAL MATCH (g)-[:DESCRIBED_BY]->(r:AwardRecord)
RETURN g.key AS grant, y.year AS fiscal_year, toString(g.award_date) AS awarded, g.total_usd AS grant_usd,
       g.summary AS project_summary, g.block_grant AS block_grant, s.name AS recipient,
       a.key AS airport_key, a.arpt_id AS airport, a.facility_name AS airport_name, state.name AS state,
       r.key AS record, r.url AS record_url, r.phases AS phases, r.pays_for AS pays_for,
       [(r)-[:NAMES_AIRPORT]->(p:Airport) | p.arpt_id] AS record_names_airports
"""

GRANT_ITEMS = """
MATCH (:Grant {key: $grant})-[:HAS_ITEM]->(i:WorkItem)-[:ON_ASSET]->(t:AssetType)
RETURN i.key AS work_item, i.name AS work, i.position AS position, t.on_runway AS on_runway,
       t.runway_surface AS surface,
       [(i)-[f:FUNDS]->(w:Runway)<-[:HAS_RUNWAY]-(p:Airport) |
        {airport: p.arpt_id, runway: w.rwy_id, basis: f.basis, rule: f.rule, key: w.key}] AS funds,
       [(i)-[:MAY_FUND]->(w:Runway)<-[:HAS_RUNWAY]-(p:Airport)
        WHERE NOT EXISTS { (i)-[:FUNDS]->(w) } AND NOT EXISTS { (i)-[:RULED_OUT]->(w) } |
        {airport: p.arpt_id, runway: w.rwy_id, key: w.key}] AS may_fund,
       [(i)-[x:RULED_OUT]->(w:Runway)<-[:HAS_RUNWAY]-(p:Airport) |
        {airport: p.arpt_id, runway: w.rwy_id, rule: x.rule, key: w.key}] AS ruled_out
ORDER BY i.position
"""

GRADES = """
MATCH (w:Runway)-[:HAS_READING]->(d:ConditionReading)-[:IN_CYCLE]->(:DataCycle {latest: true})
WHERE w.key IN $runways
RETURN w.key AS key, d.grade AS grade
"""

RULED_OUT = """
MATCH (:Airport {key: $airport})-[:HAS_RUNWAY]->(w:Runway)<-[x:RULED_OUT]-(i:WorkItem)<-[:HAS_ITEM]-(g:Grant)
OPTIONAL MATCH (g)-[:IN_YEAR]->(y:FiscalYear)
OPTIONAL MATCH (g)-[:DESCRIBED_BY]->(r:AwardRecord)
RETURN w.rwy_id AS runway, i.key AS work_item, i.name AS work, g.key AS grant, y.year AS fiscal_year,
       g.total_usd AS grant_usd, x.rule AS rule, r.key AS record, r.url AS record_url,
       [(i)-[:FUNDS]->(o:Runway) | o.rwy_id] AS funds_instead
ORDER BY w.rwy_id, g.key, i.position
"""

SIMILAR_GRANTS = "MATCH (g:Grant) WHERE g.key STARTS WITH $stem RETURN g.key AS grant ORDER BY grant LIMIT 8"


def _sorted_links(links: List[Dict[str, object]], grades: Dict[str, object]) -> List[Dict[str, object]]:
    out = []
    for link in sorted(links, key=lambda link: (link["airport"], link["runway"])):
        link = dict(link)
        link["last_reported"] = grades.get(link.pop("key"))
        out.append(link)
    return out


def _names(links: List[Dict[str, object]]) -> str:
    return ", ".join("%s %s" % (link["airport"], link["runway"]) for link in links)


def _item_answer(item: Dict[str, object], has_record: bool) -> str:
    if item["funds"]:
        basis = sorted({link["basis"] for link in item["funds"]})
        text = "FUNDS %s (basis: %s)." % (_names(item["funds"]), ", ".join(basis))
        if basis == ["only runway"]:
            text += " An inference: the airport has one runway. No sentence names it."
        if item["ruled_out"]:
            text += " RULED_OUT for %s." % _names(item["ruled_out"])
        return text
    if item["may_fund"]:
        reason = evidence.why_open(has_record, item["sentences"], {link["runway"] for link in item["may_fund"]})
        return "%s %s Candidates only (MAY_FUND): %s." % (NOT_SAID, reason, _names(item["may_fund"]))
    return "%s No runway is linked to this work item." % NOT_SAID


def which_runway(db, grant: str) -> Dict[str, object]:
    """Which runway did this grant pay for. One entry per runway work item, with its sentences."""
    number = " ".join(str(grant).split()).upper()
    head = db.execute(GRANT, {"grant": number}).fetchone()
    if head is None:
        stem = number[:9]
        near = [row["grant"] for row in graph.rows(db, SIMILAR_GRANTS, {"stem": stem})] if len(stem) >= 6 else []
        return {"format": FORMAT_WHICH, "grant": number, "found": False,
                "answer": "No grant %s in the fiscal years loaded. A grant number looks like 3-35-0024-045-2026." % number,
                "grants_that_start_the_same": near}
    head = dict(head)
    airport_key = head.pop("airport_key")
    items = [dict(row) for row in graph.rows(db, GRANT_ITEMS, {"grant": number})]
    quotes: Dict[str, List[Dict[str, object]]] = {}
    for row in graph.rows(db, why.QUOTES, {"items": [item["work_item"] for item in items]}):
        quote = dict(row)
        quotes.setdefault(quote.pop("item"), []).append(evidence.sentence(quote, head))
    keys = sorted({link["key"] for item in items for kind in ("funds", "may_fund", "ruled_out") for link in item[kind]})
    grades = {row["key"]: row["grade"] for row in graph.rows(db, GRADES, {"runways": keys})}
    runway_items, other = [], []
    for item in items:
        if not item.pop("on_runway"):
            other.append(item["work"])
            continue
        for kind in ("funds", "may_fund", "ruled_out"):
            item[kind] = _sorted_links(item[kind], grades)
        item["on_runway_surface"] = bool(item.pop("surface"))
        item["sentences"] = quotes.get(item["work_item"], [])
        item["answer"] = _item_answer(item, bool(head["record"]))
        del item["position"]
        runway_items.append(item)

    funded = sorted({(link["airport"], link["runway"]) for item in runway_items for link in item["funds"]})
    open_items = [item for item in runway_items if not item["funds"]]
    inferred = [item for item in runway_items if item["funds"] and {link["basis"] for link in item["funds"]} == {"only runway"}]
    if not runway_items:
        answer = "This grant pays for no runway work, so it funds no runway. Its work: %s." % (", ".join(other) or "none listed")
    elif not funded:
        answer = runway_items[0]["answer"] if len(runway_items) == 1 else "%s None of its %d runway work items has a certain link." % (
            NOT_SAID, len(runway_items))
    else:
        answer = "FUNDS %s." % ", ".join("%s %s" % pair for pair in funded)
        if inferred and len(inferred) == len(runway_items):
            answer += " An inference: the airport has one runway. No sentence of the record names it."
        if open_items:
            answer += " For %d other runway work item(s): %s" % (len(open_items), NOT_SAID.lower().capitalize())
    if head["block_grant"]:
        answer += " This is a state block grant: the FAA grant file names the state and no airport."
        if head["record_names_airports"]:
            answer += " Its award record names: %s." % ", ".join(sorted(head["record_names_airports"]))
    if head["pays_for"] == "design":
        answer += " The record speaks of design only, not construction."
    if head["pays_for"] == "environmental study":
        answer += " The record speaks of an environmental study only, not design or construction."
    if head["pays_for"] == "land acquisition":
        answer += " By the record the grant pays for land acquisition, not for work on the pavement."
    out = {"format": FORMAT_WHICH, "found": True, "answer": answer}
    out.update(head)
    out["block_grant"] = bool(head["block_grant"])
    out["design_only"] = head["pays_for"] == "design"
    out["phases"] = list(head["phases"] or [])
    out["record_names_airports"] = sorted(head["record_names_airports"] or [])
    out["runway_work_items"] = runway_items
    out["other_work"] = other
    out["may_claim"] = evidence.MAY_CLAIM
    return why.to_plain(out)


def why_flagged(db, airport: str, runway: str) -> Dict[str, object]:
    """The three link states of one runway with each quoted sentence, its readings and its findings."""
    try:
        return evidence.lookup(db, airport, runway)
    except why.NotFound as error:
        return {"format": evidence.FORMAT, "found": False, "answer": str(error)}


def ruled_out(db, airport: str) -> Dict[str, object]:
    """Every RULED_OUT link at one airport: the runway, the work item, the sentence, the runway it names."""
    try:
        place = why.find_airport(db, airport)
    except why.NotFound as error:
        return {"format": FORMAT_RULED_OUT, "found": False, "answer": str(error)}
    runways = [runway for runway in why.runways_of(db, place) if runway.get("current") and runway.get("kind") == "runway"]
    rows = [dict(row) for row in graph.rows(db, RULED_OUT, {"airport": place["key"]})]
    quotes: Dict[str, List[Dict[str, object]]] = {}
    for row in graph.rows(db, why.QUOTES, {"items": sorted({row["work_item"] for row in rows})}):
        quote = dict(row)
        quotes.setdefault(quote.pop("item"), []).append(quote)
    for row in rows:
        row["funds_instead"] = sorted(row["funds_instead"])
        row["sentences"] = [evidence.sentence(quote, row) for quote in quotes.get(row["work_item"], [])
                            if quote["basis"] == "item sentence"]
    code = place["arpt_id"]
    names = sorted({row["runway"] for row in rows})
    if rows:
        answer = "%d RULED_OUT link(s) at %s, on runway(s) %s. Each rests on a sentence that names another runway." % (
            len(rows), code, ", ".join(names))
    else:
        answer = ("No runway of %s is ruled out for any work item. That is not a statement about money: "
                  "ask why_flagged for one runway to see its FUNDS and MAY_FUND links." % code)
    return why.to_plain({
        "format": FORMAT_RULED_OUT, "found": True, "answer": answer,
        "airport": {"code": code, "name": place["facility_name"], "state": place.get("state"),
                    "state_block_grant_state": bool(place.get("block_grant_state"))},
        "runways_today": [{"runway": runway["rwy_id"], "last_reported": runway["grade"],
                           "ruled_out_links": sum(1 for row in rows if row["runway"] == runway["rwy_id"]),
                           "findings": runway["rules"]} for runway in runways],
        "ruled_out": rows,
        "may_claim": evidence.MAY_CLAIM["ruled_out"],
    })
