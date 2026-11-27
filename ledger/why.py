"""`ledger why`: the evidence path of one runway, in plain lines."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional

from ledger import graph

FIND_AIRPORT = """
MATCH (a:Airport) WHERE a.arpt_id = $code OR a.icao_id = $code
RETURN a ORDER BY a.current DESC, a.last_cycle DESC LIMIT 1
"""

SUGGEST_AIRPORTS = """
CALL db.index.fulltext.queryNodes('airport_text', $text) YIELD node, score
RETURN node.name AS name, node.city AS city, node.state AS state ORDER BY score DESC LIMIT 5
"""

RUNWAYS_OF = """
MATCH (a:Airport {key: $airport})-[:HAS_RUNWAY]->(w:Runway)
RETURN w ORDER BY w.current DESC, w.rwy_id
"""

OWNER = "MATCH (s:Sponsor)-[:OWNS]->(:Airport {key: $airport}) RETURN s.name AS name"

READINGS = """
MATCH (w:Runway {key: $runway})-[:HAS_READING]->(d:ConditionReading)-[:IN_CYCLE]->(c:DataCycle)
RETURN d.grade AS grade, d.grade_rank AS rank, c.key AS cycle, c.latest AS latest ORDER BY c.key
"""

GRANTS = """
MATCH (g:Grant)-[:FOR_AIRPORT]->(:Airport {key: $airport})
OPTIONAL MATCH (s:Sponsor)-[:RECEIVED]->(g)
RETURN g.key AS grant, g.fiscal_year AS year, toString(g.award_date) AS awarded, g.total_usd AS usd,
       s.name AS sponsor,
       COLLECT {
         MATCH (g)-[:HAS_ITEM]->(i:WorkItem)-[:ON_ASSET]->(t:AssetType)
         OPTIONAL MATCH (i)-[l:FUNDS|MAY_FUND]->(:Runway {key: $runway})
         RETURN {text: i.name, position: i.position, on_runway: t.on_runway, surface: t.runway_surface,
                 link: type(l), candidates: l.candidates}
         ORDER BY i.position
       } AS items
ORDER BY g.award_date, g.key
"""

FINDINGS = """
MATCH (r:Rule)<-[:BREAKS]-(f:Finding)-[:ABOUT]->(:Runway {key: $runway})
RETURN f.key AS key, r.key AS rule, r.slug AS slug, r.says AS says, f.at AS at, f.detail AS detail,
       COLLECT {
         MATCH (f)-[:BECAUSE_OF]->(e)
         RETURN {label: labels(e)[0], key: e.key, name: e.name} ORDER BY labels(e)[0], e.key
       } AS evidence
ORDER BY r.key, f.at
"""

OWNER_FINDINGS = """
MATCH (:Airport {key: $airport})<-[:OWNS]-(s:Sponsor)<-[:ABOUT]-(f:Finding)-[:BREAKS]->(r:Rule)
RETURN r.key AS rule, r.slug AS slug, f.detail AS detail, s.name AS owner
"""

PATHS = (
    "MATCH p = (:Sponsor)-[:OWNS]->(:Airport)-[:HAS_RUNWAY]->(:Runway {key: $runway}) RETURN p",
    "MATCH p = (:Airport {key: $airport})-[:HAS_RUNWAY]->(:Runway {key: $runway}) "
    "WHERE NOT EXISTS { (:Sponsor)-[:OWNS]->(:Airport {key: $airport}) } RETURN p",
    "MATCH p = (:Airport {key: $airport})-[:IN_STATE]->(:State) RETURN p",
    # The whole reading history as one walk: first reading, then NEXT as often as it goes.
    "MATCH p = (:Runway {key: $runway})-[:HAS_READING]->(first:ConditionReading)-[:NEXT]->*(last:ConditionReading) "
    "WHERE NOT EXISTS { (:ConditionReading)-[:NEXT]->(first) } AND NOT EXISTS { (last)-[:NEXT]->(:ConditionReading) } "
    "RETURN p",
    "MATCH p = (:Runway {key: $runway})-[:HAS_READING]->(:ConditionReading)-[:IN_CYCLE]->(:DataCycle {latest: true}) RETURN p",
    "MATCH p = (:Sponsor)-[:RECEIVED]->(g:Grant)-[:HAS_ITEM]->(i:WorkItem)-[:FUNDS|MAY_FUND]->(:Runway {key: $runway}) "
    "RETURN p ORDER BY g.key, i.position",
    "MATCH p = (:Rule)<-[:BREAKS]-(f:Finding)-[:ABOUT]->(:Runway {key: $runway}) RETURN p ORDER BY f.key",
    "MATCH p = (f:Finding)-[:BECAUSE_OF]->(e) WHERE EXISTS { (f)-[:ABOUT]->(:Runway {key: $runway}) } "
    "RETURN p ORDER BY f.key, labels(e)[0], e.name",
)


class NotFound(Exception):
    """The airport or runway is not in the store. The message is written for a person."""


def node_text(node) -> str:
    label = node.labels[0] if node.labels else "?"
    name = node.properties.get("name", "")
    if label == "WorkItem":
        # Two work items can carry the same words, so a work item is shown with its key.
        name = "%s %s" % (node.properties.get("key", ""), name)
    return "(%s %s)" % (label, name)


def path_line(path) -> str:
    """One path as one line: (Airport X)-[HAS_RUNWAY]->(Runway Y)."""
    nodes = path.nodes
    parts = [node_text(nodes[0])]
    for index, link in enumerate(path.relationships):
        forward = link.start_node == nodes[index].id
        parts.append(("-[%s]->" if forward else "<-[%s]-") % link.type)
        parts.append(node_text(nodes[index + 1]))
    return "".join(parts)


def _ends(rwy_id: str) -> List[str]:
    return [end.lstrip("0") or "0" for end in rwy_id.upper().split("/")]


def find(db, airport_code: str, runway_id: str):
    """Return (airport node, runway node), or raise NotFound with a helpful message."""
    code = airport_code.strip().upper()
    row = db.execute(FIND_AIRPORT, {"code": code}).fetchone()
    if row is None:
        hints = graph.rows(db, SUGGEST_AIRPORTS, {"text": airport_code.strip()})
        message = "no airport with the code %s." % code
        if hints:
            message += " Close matches by name: " + "; ".join(
                "%s, %s %s" % (hint["name"], hint["city"], hint["state"] or "") for hint in hints)
        raise NotFound(message)
    airport = row["a"]
    runways = [found["w"] for found in graph.rows(db, RUNWAYS_OF, {"airport": airport.properties["key"]})]
    wanted = runway_id.strip().upper()
    for runway in runways:
        if runway.properties["rwy_id"].upper() == wanted:
            return airport, runway
    # "2L/20R" for "02L/20R", or one end only ("20R").
    for runway in runways:
        ends = _ends(runway.properties["rwy_id"])
        if _ends(wanted) == ends or (len(_ends(wanted)) == 1 and _ends(wanted)[0] in ends):
            return airport, runway
    raise NotFound("%s has no runway %s. It has: %s." % (
        airport.properties["name"], wanted, ", ".join(runway.properties["rwy_id"] for runway in runways) or "none"))


def evidence(db, airport, runway) -> Dict[str, object]:
    """Everything the store holds about one runway, as plain values."""
    params = {"airport": airport.properties["key"], "runway": runway.properties["key"]}
    siblings = [found["w"].properties for found in graph.rows(db, RUNWAYS_OF, {"airport": params["airport"]})]
    paths = []
    for query in PATHS:
        paths.extend(row["p"] for row in graph.rows(db, query, params))
    return {
        "airport": dict(airport.properties),
        "runway": dict(runway.properties),
        "siblings": [dict(sibling) for sibling in siblings],
        "owners": [row["name"] for row in graph.rows(db, OWNER, params)],
        "readings": [dict(row) for row in graph.rows(db, READINGS, params)],
        "grants": [dict(row) for row in graph.rows(db, GRANTS, params)],
        "findings": [dict(row) for row in graph.rows(db, FINDINGS, params)],
        "owner_findings": [dict(row) for row in graph.rows(db, OWNER_FINDINGS, params)],
        "years": [row["year"] for row in graph.rows(db, "MATCH (g:Grant) RETURN DISTINCT g.fiscal_year AS year ORDER BY year")],
        "paths": paths,
    }


def _money(amount: Optional[int]) -> str:
    return "$" + format(amount, ",d") if amount is not None else "amount not given"


def _link_text(item: Dict[str, object]) -> str:
    if item["link"] == "FUNDS":
        return "FUNDS this runway: it is the only runway of the airport, so this is certain"
    if item["link"] == "MAY_FUND":
        return "MAY_FUND this runway: the airport has %s runways and the grant names none" % item["candidates"]
    if item["on_runway"]:
        return "runway work, no link to this runway"
    return "not runway work"


def print_why(found: Dict[str, object], say: Callable[[str], None] = print) -> None:
    airport, runway = found["airport"], found["runway"]
    say("Runway %s at %s, %s %s" % (runway["rwy_id"], airport["name"], airport["city"], airport["state"] or airport["country"]))
    size = "%s ft x %s ft" % (format(runway["length_ft"] or 0, ",d"), runway["width_ft"] or "?")
    say("  %s, surface %s, %s, %s facility" % (
        size, runway.get("surface") or "not given", runway["kind"], "public-use" if airport["public_use"] else "private-use"))
    say("  key %s" % runway["key"])
    if not runway["current"]:
        say("  Not listed in the latest cycle. Last listed on %s." % runway["last_cycle"])
    owners = found["owners"]
    say("  Owner on the FAA record: %s" % (", ".join(owners) if owners else "not loaded (privately owned, or no owner given)"))
    real = [sibling["rwy_id"] for sibling in found["siblings"] if sibling["current"] and sibling["kind"] == "runway"]
    other = [sibling["rwy_id"] for sibling in found["siblings"] if sibling["current"] and sibling["kind"] != "runway"]
    line = "  Runways of this airport today: %d (%s)" % (len(real), ", ".join(real) or "none")
    if other:
        line += ". Not counted as runways: %s" % ", ".join(other)
    say(line)

    say("")
    say("Last reported condition. This is the grade in the FAA file of each cycle, never a checked truth.")
    before = None
    for reading in found["readings"]:
        notes = []
        if before is not None and reading["rank"] is not None:
            if reading["rank"] < before:
                notes.append("fell")
            elif reading["rank"] > before:
                notes.append("rose")
        if reading["latest"]:
            notes.append("latest cycle")
        say("  %s  %-12s %s" % (reading["cycle"], reading["grade"] or "NOT REPORTED", ", ".join(notes)))
        if reading["rank"] is not None:
            before = reading["rank"]
    if not found["readings"]:
        say("  none")
    say("  Airport last inspected, per the FAA record: %s" % (airport.get("last_inspection") or "no date given"))

    years = found["years"]
    span = "fiscal years %s to %s" % (years[0], years[-1]) if years else "no fiscal year loaded"
    say("")
    say("Money. FAA Airport Improvement Program grants for this airport, %s." % span)
    say("A grant names the airport and the work. It never names the runway.")
    if not found["grants"]:
        say("  none")
    for grant in found["grants"]:
        say("  FY%s  %s  awarded %s  %s  to %s" % (
            grant["year"], grant["grant"], grant["awarded"] or "date not given", _money(grant["usd"]),
            grant["sponsor"] or "sponsor not given"))
        for item in grant["items"]:
            say("        %d. %-44s %s" % (item["position"], item["text"], _link_text(item)))
    if found["grants"]:
        say("  The amount is for the whole grant, not for one work item.")

    say("")
    say("Findings. A finding is a reason to look, not a verdict.")
    if not found["findings"] and not found["owner_findings"]:
        say("  none for this runway")
    for finding in found["findings"]:
        say("  %s %s, at %s" % (finding["rule"], finding["slug"], finding["at"]))
        say("      %s" % finding["detail"])
        say("      Rule: %s" % finding["says"])
        for piece in finding["evidence"]:
            # Two work items can carry the same words, so a work item is named with its key.
            name = "%s %s" % (piece["key"], piece["name"]) if piece["label"] == "WorkItem" else piece["name"]
            say("      because of: %s %s" % (piece["label"], name))
    for finding in found["owner_findings"]:
        say("  %s %s, about the owner %s" % (finding["rule"], finding["slug"], finding["owner"]))
        say("      %s" % finding["detail"])

    say("")
    say("Path. Every line is a walk in the graph that you can run again.")
    for path in found["paths"]:
        say("  " + path_line(path))


def why(store: Path, airport_code: str, runway_id: str, say: Callable[[str], None] = print) -> int:
    db = graph.open_store(store, read_only=True)
    try:
        try:
            airport, runway = find(db, airport_code, runway_id)
        except NotFound as error:
            say("ledger: %s" % error)
            return 1
        print_why(evidence(db, airport, runway), say)
    finally:
        db.close()
    return 0


def flagged(store: Path, rule: str, limit: int, say: Callable[[str], None] = print) -> int:
    """List things that break one rule, so a reader can pick one for `ledger why`."""
    db = graph.open_store(store, read_only=True)
    try:
        title = graph.one(db, "MATCH (r:Rule {key: $rule}) RETURN r.title AS title", {"rule": rule.upper()})
        if title is None:
            known = [row["key"] for row in graph.rows(db, "MATCH (r:Rule) RETURN r.key AS key ORDER BY key")]
            say("ledger: no rule %s. Rules: %s" % (rule, ", ".join(known) or "none (run ledger check)"))
            return 1
        found = graph.rows(
            db,
            "MATCH (:Rule {key: $rule})<-[:BREAKS]-(f:Finding)-[:ABOUT]->(s) "
            "OPTIONAL MATCH (a:Airport)-[:HAS_RUNWAY]->(s) "
            "RETURN a.arpt_id AS airport, s.rwy_id AS runway, s.name AS name, f.at AS at, f.detail AS detail "
            "ORDER BY f.at DESC, name LIMIT $limit",
            {"rule": rule.upper(), "limit": limit},
        )
        total = graph.one(db, "MATCH (:Rule {key: $rule})<-[:BREAKS]-(f:Finding) RETURN count(f) AS n", {"rule": rule.upper()})
    finally:
        db.close()
    say("%s. %s" % (rule.upper(), title))
    say("%d findings, showing %d." % (total, len(found)))
    for row in found:
        if row["airport"]:
            say("  ledger why %s %s" % (row["airport"], row["runway"]))
        else:
            say("  %s" % row["name"])
        say("      %s" % row["detail"])
    return 0
