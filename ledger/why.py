"""`ledger why` and `ledger flagged`: the evidence of one runway, in plain lines.

Money is shown in three states that are never mixed:
  FUNDS       certain, with its basis and the quoted sentence
  candidate   a MAY_FUND link that no verdict has touched
  RULED OUT   the sentence names another runway
No line and no path shows money reaching a runway through a candidate that is ruled out.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional

from ledger import graph
from ledger import grants as grant_files

FIND_AIRPORT = """
MATCH (a:Airport) WHERE a.arpt_id = $code OR a.icao_id = $code
OPTIONAL MATCH (a)-[:IN_STATE]->(s:State)
RETURN a, s.key AS state, s.name AS state_name, s.block_grant AS block_grant_state
ORDER BY a.current DESC, a.last_cycle DESC LIMIT 1
"""

# Full-text search and a graph walk in one statement (the SEARCH clause of Relate 1.3.0).
SEARCH_AIRPORTS = """
MATCH (a:Airport)
SEARCH a IN (FULLTEXT INDEX airport_text FOR $text LIMIT 5) SCORE AS score
OPTIONAL MATCH (a)-[:IN_STATE]->(s:State)
RETURN a.name AS name, a.arpt_id AS code, a.city AS city, s.key AS state, score ORDER BY score DESC
"""

SEARCH_OWNERS = """
MATCH (s:Sponsor)-[:OWNS]->(a:Airport {current: true})
SEARCH s IN (FULLTEXT INDEX sponsor_text FOR $text LIMIT 20) SCORE AS score
WITH s, score, a ORDER BY a.arpt_id
RETURN s.name AS owner, s.state AS state, score, collect(a.arpt_id)[0..8] AS airports, count(a) AS owned
ORDER BY score DESC LIMIT 5
"""

RUNWAYS_OF = """
MATCH (a:Airport {key: $airport})-[:HAS_RUNWAY]->(w:Runway)
RETURN w, [(w)-[:HAS_READING]->(d:ConditionReading)-[:IN_CYCLE]->(:DataCycle {latest: true}) | d.grade][0] AS grade,
       [(w)<-[:ABOUT]-(:Finding)-[:FROM_RULE]->(r:Rule) | r.key] AS rules
ORDER BY w.current DESC, w.rwy_id
"""

OWNERS = """
MATCH (s:Sponsor)-[:OWNS]->(:Airport {key: $airport})
RETURN s.name AS name,
       [(s)-[:SAME_AS]->(:Owner)<-[l:SAME_AS|MAY_BE_SAME]-(r:Sponsor) WHERE r <> s |
        {name: r.name, link: type(l), airports: l.airports}] AS spellings
"""

# The reading history as one walk along NEXT: a quantified path with an upper bound. An
# unbounded `+` over the whole store is slow in Relate 1.3.0, and no runway has more readings
# than there are 28-day cycles in three years.
READING_WALK = """
MATCH (:Runway {key: $runway})-[:HAS_READING]->(first:ConditionReading)
WHERE NOT EXISTS { (:ConditionReading)-[:NEXT]->(first) }
MATCH p = (first)-[:NEXT]->{0,40}(last:ConditionReading)
WHERE NOT EXISTS { (last)-[:NEXT]->(:ConditionReading) }
RETURN p, [d IN nodes(p) | {grade: d.grade, rank: d.grade_rank, remark: d.remark, inspected: d.inspected,
                            cycle: [(d)-[:IN_CYCLE]->(c:DataCycle) | c.key][0],
                            latest: [(d)-[:IN_CYCLE]->(c:DataCycle) | c.latest][0]}] AS readings
"""

# Grants for the airport, and state block grants whose record names this runway.
GRANTS = """
MATCH (g:Grant)
WHERE EXISTS { (g)-[:FOR_AIRPORT]->(:Airport {key: $airport}) }
   OR EXISTS { (g)-[:HAS_ITEM]->(:WorkItem)-[:FUNDS]->(:Runway {key: $runway}) }
OPTIONAL MATCH (s:Sponsor)-[:RECEIVED]->(g)
OPTIONAL MATCH (g)-[:IN_YEAR]->(y:FiscalYear)
OPTIONAL MATCH (g)-[:DESCRIBED_BY]->(record:AwardRecord)
RETURN g AS grant, y.year AS year, toString(g.award_date) AS awarded, s.name AS sponsor,
       record.key AS record, record.url AS record_url, record.phases AS phases, record.pays_for AS pays_for
ORDER BY g.award_date, g.key
"""

ITEMS = """
MATCH (g:Grant)-[:HAS_ITEM]->(i:WorkItem)-[:ON_ASSET]->(t:AssetType)
WHERE g.key IN $grants
OPTIONAL MATCH (i)-[certain:FUNDS]->(:Runway {key: $runway})
OPTIONAL MATCH (i)-[out:RULED_OUT]->(:Runway {key: $runway})
OPTIONAL MATCH (i)-[candidate:MAY_FUND]->(:Runway {key: $runway})
RETURN g.key AS grant, i.key AS key, i.name AS text, i.position AS position, t.on_runway AS on_runway,
       t.runway_surface AS surface, certain.basis AS basis, out IS NOT NULL AS ruled_out,
       candidate.candidates AS candidates, [(i)-[:FUNDS]->(o:Runway) | o.rwy_id] AS funds
ORDER BY g.key, i.position
"""

QUOTES = """
MATCH (i:WorkItem)-[e:EVIDENCED_BY]->(m:Mention)
WHERE i.key IN $items
RETURN i.key AS item, m.key AS mention, e.basis AS basis, m.quote AS quote, m.designators AS designators,
       m.unmatched AS unmatched, m.feet AS feet, m.phase AS phase,
       [(m)-[:NAMES]->(w:Runway) | w.rwy_id] AS names
ORDER BY i.key, m.position
"""

FINDINGS = """
MATCH (r:Rule)<-[:FROM_RULE]-(f:Finding)-[:ABOUT]->(subject)
WHERE subject.key IN $subjects
RETURN f.key AS key, r.key AS rule, r.slug AS slug, r.says AS says, f.at AS at, f.detail AS detail,
       labels(subject)[0] AS about, subject.name AS subject,
       [(f)-[:BECAUSE_OF]->(e) | {label: labels(e)[0], key: e.key, name: e.name}] AS evidence
ORDER BY r.order, f.at
"""

# One statement, two kinds of answer: how the owner is tied to the runway by ownership, and how
# by money. SHORTEST 2 GROUPS returns the shortest walks and the next shortest: OWNS then
# HAS_RUNWAY (two links), and RECEIVED, HAS_ITEM, FUNDS (three links, or five when the owner and
# the grant recipient are two spellings that meet at an Owner node).
# The last link must enter this runway itself, as HAS_RUNWAY or as FUNDS. So no walk reaches it
# through another runway, and MAY_FUND is not in the list: a candidate is never walked as money.
OWNER_PATHS = """
MATCH (o:Sponsor)-[:OWNS]->(:Airport {key: $airport}), (w:Runway {key: $runway})
MATCH p = SHORTEST 2 GROUPS (o)-[:OWNS|RECEIVED|HAS_ITEM|SAME_AS|MAY_BE_SAME]-*(via)-[:HAS_RUNWAY|FUNDS]->(w)
RETURN p ORDER BY length(p)
"""

MONEY_PATHS = """
MATCH (w:Runway {key: $runway})
MATCH p = ALL SHORTEST (:Sponsor)-[:RECEIVED|HAS_ITEM|FUNDS]->+(w)
RETURN p
"""

CANDIDATE_PATHS = """
MATCH p = (:Sponsor)-[:RECEIVED]->(g:Grant)-[:HAS_ITEM]->(i:WorkItem)-[:MAY_FUND]->(w:Runway {key: $runway})
WHERE NOT EXISTS { (i)-[:RULED_OUT]->(w) } AND NOT EXISTS { (i)-[:FUNDS]->(w) }
RETURN p ORDER BY g.key, i.position
"""

RULED_OUT_PATHS = """
MATCH p = (named:Runway)<-[:NAMES]-(:Mention)<-[:EVIDENCED_BY]-(i:WorkItem)-[:RULED_OUT]->(w:Runway {key: $runway})
WHERE EXISTS { (i)-[:FUNDS]->(named) }
RETURN p ORDER BY i.key
"""

# The walk of rule R12, as one path pattern: from a runway with nothing funded, up to its owner,
# down to another airport of the same owner, and on to the grant that funds a runway there.
# The recipient of that grant is the owner itself, or a spelling tied to the same Owner node.
OWNER_ELSEWHERE = """
MATCH (w1:Runway {key: $runway})<-[:ABOUT]-(:Finding)-[:FROM_RULE]->(:Rule {slug: 'eligible-nothing-funded'})
MATCH p = (w1)<-[:HAS_RUNWAY]-(a1:Airport)<-[:OWNS]-(o:Sponsor)-[:OWNS]->(a2:Airport)-[:HAS_RUNWAY]->(w2:Runway)
          <-[:FUNDS]-(i:WorkItem)<-[:HAS_ITEM]-(g:Grant)<-[:RECEIVED]-(r:Sponsor)
WHERE a2 <> a1 AND EXISTS { (i)-[:ON_ASSET]->(:AssetType {runway_surface: true}) }
  AND NOT EXISTS { (g)-[:DESCRIBED_BY]->(:AwardRecord {pays_for: 'land acquisition'}) }
  AND (r = o OR EXISTS { (o)-[:SAME_AS]->(:Owner)<-[:SAME_AS|MAY_BE_SAME]-(r) })
RETURN p ORDER BY g.key, i.key, w2.key
"""

OTHER_PATHS = (
    ("One owner, two airports: nothing funded here, runway money there (rule R12)", OWNER_ELSEWHERE),
    ("Where the airport is", "MATCH p = (:Airport {key: $airport})-[:IN_STATE]->(:State) RETURN p"),
    ("Where the readings come from",
     "MATCH p = (:Runway {key: $runway})-[:HAS_READING]->(:ConditionReading)-[:IN_CYCLE]->(:DataCycle {latest: true})"
     "-[:FROM_FILE]->(:SourceFile) RETURN p"),
    ("Where the money lines come from, one walk per fiscal year",
     "MATCH p = (:Airport {key: $airport})<-[:FOR_AIRPORT]-(:Grant)-[:IN_YEAR]->(y:FiscalYear)-[:FROM_FILE]->(:SourceFile) "
     "WITH y, collect(p)[0] AS p RETURN p ORDER BY y.year"),
    ("Where the quoted sentences come from",
     "MATCH p = (:Airport {key: $airport})<-[:FOR_AIRPORT]-(:Grant)-[:DESCRIBED_BY]->(:AwardRecord)-[:FROM_FILE]->(:SourceFile) "
     "WITH collect(p)[0] AS p WHERE p IS NOT NULL RETURN p"),
    ("Why it is flagged",
     "MATCH p = (:Rule)<-[:FROM_RULE]-(f:Finding)-[:ABOUT]->(:Runway {key: $runway}) RETURN p ORDER BY f.key"),
)

MONEY_STATE_RULES = ("R1", "R2", "R3", "R4", "R5", "R6")

# What the phase sentences of the award record say the grant pays for, when that is not the
# pavement itself. A FUNDS link says which runway; this says what part of the work.
PAYS_FOR_NOTE = {
    "land acquisition": "By the record this grant pays for land acquisition, not for work on the pavement.",
    "design": "By the record this grant pays for design only.",
    "environmental study": "By the record this grant pays for an environmental study only, not for work on the pavement.",
}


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
        text = link.type
        basis = link.properties.get("basis") if hasattr(link, "properties") else None
        if link.type == "FUNDS" and basis:
            text = "FUNDS, %s" % basis
        parts.append(("-[%s]->" if forward else "<-[%s]-") % text)
        parts.append(node_text(nodes[index + 1]))
    return "".join(parts)


def search_text(text: str) -> str:
    """Typed text as a full-text query. The analyzer of Relate 1.3.0 rejects quotes, brackets,
    `~`, `^` and the like, and reads AND, OR and NOT in capitals as operators. So only letters
    and digits are kept, in lower case."""
    return " ".join(re.sub(r"[^A-Za-z0-9]+", " ", text or "").lower().split())


def _ends(rwy_id: str) -> List[str]:
    return [end.lstrip("0") or "0" for end in rwy_id.upper().split("/")]


def suggest(db, text: str) -> List[str]:
    """Lines to print when a code is not found: airports and owners that match the words."""
    words = search_text(text)
    if not words:
        return []
    lines = []
    for hit in graph.rows(db, SEARCH_AIRPORTS, {"text": words}):
        lines.append("  airport  %-5s %s, %s %s" % (hit["code"], hit["name"], hit["city"], hit["state"] or ""))
    for hit in graph.rows(db, SEARCH_OWNERS, {"text": words}):
        more = "" if hit["owned"] <= len(hit["airports"]) else " and %d more" % (hit["owned"] - len(hit["airports"]))
        lines.append("  owner    %s (%s) owns %s%s" % (hit["owner"], hit["state"] or "", ", ".join(hit["airports"]), more))
    return lines


def find_airport(db, airport_code: str):
    code = airport_code.strip().upper()
    row = db.execute(FIND_AIRPORT, {"code": code}).fetchone()
    if row is None:
        message = "no airport with the code %s." % code
        hints = suggest(db, airport_code)
        if hints:
            message += " Matches by name:\n" + "\n".join(hints)
        raise NotFound(message)
    airport = dict(row["a"].properties)
    airport.update({"state": row["state"], "state_name": row["state_name"], "block_grant_state": bool(row["block_grant_state"])})
    return airport


def runways_of(db, airport: Dict[str, object]) -> List[Dict[str, object]]:
    found = []
    for row in graph.rows(db, RUNWAYS_OF, {"airport": airport["key"]}):
        runway = dict(row["w"].properties)
        runway.update({"grade": row["grade"], "rules": sorted(set(row["rules"]), key=lambda key: int(key[1:]))})
        found.append(runway)
    return found


def find(db, airport_code: str, runway_id: str):
    """Return (airport, runway) as plain values, or raise NotFound with a helpful message."""
    airport = find_airport(db, airport_code)
    runways = runways_of(db, airport)
    wanted = runway_id.strip().upper()
    for runway in runways:
        if runway["rwy_id"].upper() == wanted:
            return airport, runway
    # "2L/20R" for "02L/20R", or one end only ("20R").
    for runway in runways:
        ends = _ends(runway["rwy_id"])
        if _ends(wanted) == ends or (len(_ends(wanted)) == 1 and _ends(wanted)[0] in ends):
            return airport, runway
    raise NotFound("%s has no runway %s. It has: %s." % (
        airport["name"], wanted, ", ".join(runway["rwy_id"] for runway in runways) or "none"))


def item_state(item: Dict[str, object]) -> str:
    """The one state a work item has towards this runway. FUNDS wins, then RULED OUT, then candidate."""
    if item["basis"]:
        return "FUNDS"
    if item["ruled_out"]:
        return "RULED_OUT"
    if item["candidates"]:
        return "MAY_FUND"
    return "NONE"


def evidence(db, airport: Dict[str, object], runway: Dict[str, object], with_paths: bool = True) -> Dict[str, object]:
    """Everything the store holds about one runway, as plain values."""
    params = {"airport": airport["key"], "runway": runway["key"]}
    walk = db.execute(READING_WALK, {"runway": runway["key"]}).fetchone()
    readings = [dict(reading) for reading in walk["readings"]] if walk else []
    grants = []
    for row in graph.rows(db, GRANTS, params):
        grant = dict(row["grant"].properties)
        grants.append({
            "grant": grant["key"], "year": row["year"], "awarded": row["awarded"], "usd": grant.get("total_usd"),
            "sponsor": row["sponsor"], "block_grant": bool(grant.get("block_grant")),
            "paid_from": grant_files.paid_from(grant), "record": row["record"], "record_url": row["record_url"],
            "phases": row["phases"] or [], "pays_for": row["pays_for"], "design_only": row["pays_for"] == "design",
            "items": [],
        })
    by_grant = {grant["grant"]: grant for grant in grants}
    items = [dict(row) for row in graph.rows(db, ITEMS, {"grants": list(by_grant), "runway": runway["key"]})]
    by_item = {}
    for item in items:
        item["state"] = item_state(item)
        item["quotes"] = []
        by_item[item["key"]] = item
        by_grant[item.pop("grant")]["items"].append(item)
    for row in graph.rows(db, QUOTES, {"items": list(by_item)}):
        quote = dict(row)
        by_item[quote.pop("item")]["quotes"].append(quote)
    owners = [dict(row) for row in graph.rows(db, OWNERS, params)]
    subjects = [runway["key"], airport["key"]] + [
        row["key"] for row in graph.rows(db, "MATCH (s:Sponsor)-[:OWNS]->(:Airport {key: $airport}) RETURN s.key AS key", params)]
    findings = [dict(row) for row in graph.rows(db, FINDINGS, {"subjects": subjects})]
    for finding in findings:
        finding["evidence"] = sorted(finding["evidence"], key=lambda piece: (piece["label"], piece["key"]))
    found = {
        "airport": airport,
        "runway": runway,
        "siblings": runways_of(db, airport),
        "owners": owners,
        "readings": readings,
        "grants": grants,
        "findings": findings,
        "years": [row["year"] for row in graph.rows(db, "MATCH (y:FiscalYear) RETURN y.year AS year ORDER BY year")],
        "paths": [],
    }
    found["verdict"] = verdict(found)
    if with_paths:
        found["paths"] = paths_of(db, params, walk)
    return found


def paths_of(db, params: Dict[str, str], walk) -> List[Dict[str, object]]:
    """The walks behind the answer, each with a word on what it shows and the Cypher that returned it."""
    out = []

    def add(shows: str, path, cypher: str) -> None:
        out.append({"shows": shows, "path": path, "cypher": " ".join(cypher.split())})

    for path in [row["p"] for row in graph.rows(db, OWNER_PATHS, params)]:
        kinds = {link.type for link in path.relationships}
        add("Owner to runway, by money (FUNDS)" if "RECEIVED" in kinds else "Owner to runway, by ownership", path, OWNER_PATHS)
    seen = {path_line(entry["path"]) for entry in out}
    for path in [row["p"] for row in graph.rows(db, MONEY_PATHS, {"runway": params["runway"]})]:
        if not any(path_line(path) in line for line in seen):
            add("Money for certain (FUNDS)", path, MONEY_PATHS)
    for path in [row["p"] for row in graph.rows(db, CANDIDATE_PATHS, {"runway": params["runway"]})]:
        add("Candidate only (MAY_FUND, not settled)", path, CANDIDATE_PATHS)
    for path in [row["p"] for row in graph.rows(db, RULED_OUT_PATHS, {"runway": params["runway"]})]:
        add("Ruled out: the sentence names another runway", path, RULED_OUT_PATHS)
    if walk:
        add("Reading history, one walk along NEXT", walk["p"], READING_WALK)
    for title, query in OTHER_PATHS:
        for row in graph.rows(db, query, params):
            add(title, row["p"], query)
    return out


def verdict(found: Dict[str, object]) -> str:
    """The first line of the answer: what the graph can say about this runway, in one breath."""
    runway = found["runway"]
    state = [finding for finding in found["findings"] if finding["about"] == "Runway" and finding["rule"] in MONEY_STATE_RULES]
    if state:
        return "%s: %s" % (runway["name"], state[0]["detail"])
    latest = [reading for reading in found["readings"] if reading["latest"]]
    grade = latest[0]["grade"] if latest else None
    if not runway["current"]:
        return "%s: not listed in the latest cycle. Last listed on %s." % (runway["name"], runway["last_cycle"])
    items = [item for grant in found["grants"] for item in grant["items"] if item["on_runway"]]
    certain = sum(1 for item in items if item["state"] == "FUNDS")
    open_ = sum(1 for item in items if item["state"] == "MAY_FUND")
    out = sum(1 for item in items if item["state"] == "RULED_OUT")
    text = "%s: last reported %s. " % (runway["name"], grade or "with no grade")
    if not items:
        text += "No runway work for this airport in the grants loaded."
    else:
        text += "Runway work items for this airport: %d fund this runway for certain, %d are still candidates, %d are ruled out." % (
            certain, open_, out)
    if runway.get("closed"):
        text += " The FAA remark says the runway is closed, so no rule on poor runways looks at it."
    return text


def _money(amount: Optional[int]) -> str:
    return "$" + format(amount, ",d") if amount is not None else "amount not given"


def _state_text(item: Dict[str, object], block_grant: bool = False) -> str:
    state = item["state"]
    if state == "FUNDS":
        basis = item["basis"]
        if basis == "item sentence":
            return "FUNDS this runway. Certain: the record's sentence for this work names it"
        if basis == "grant text" and block_grant:
            return ("FUNDS this runway, on the basis 'grant text': the FAA grant file names no airport, "
                    "and the award record names this airport and this runway")
        if basis == "grant text":
            return "FUNDS this runway. Certain, on a weaker basis: another sentence of the record names it"
        return ("FUNDS this runway. It is the only runway of the airport. That is an inference from the "
                "register: no sentence names it")
    if state == "RULED_OUT":
        return "RULED OUT for this runway: the sentence names %s" % ", ".join(sorted(item["funds"]))
    if state == "MAY_FUND":
        return "MAY_FUND, a candidate only: the airport has %s runways and no sentence settles which" % item["candidates"]
    if item["on_runway"]:
        return "runway work, no link to this runway"
    return "not runway work"


def _quote_lines(item: Dict[str, object], grant: Dict[str, object]) -> List[str]:
    lines = []
    for quote in item["quotes"]:
        lines.append('"%s."' % quote["quote"])
        notes = []
        if quote["basis"] == "grant text" and not grant["block_grant"]:
            notes.append("matched by the grant text, not by a sentence of this work item")
        if quote["unmatched"]:
            notes.append("names %s, which the register does not list" % ", ".join(quote["unmatched"]))
        if quote["phase"] and quote["phase"] != quote["quote"]:
            notes.append('the record on what the grant pays for: "%s."' % quote["phase"])
        if notes:
            lines.append("(%s)" % "; ".join(notes))
    if item["state"] == "FUNDS" and grant.get("pays_for") in PAYS_FOR_NOTE:
        lines.append(PAYS_FOR_NOTE[grant["pays_for"]])
    if item["on_runway"] and not item["quotes"]:
        lines.append("No sentence of the award record names a runway for this work." if grant["record"]
                     else "No award record was found for this grant.")
    if grant["record_url"] and item["on_runway"]:
        lines.append(grant["record_url"])
    return lines


def _header(found: Dict[str, object], say) -> None:
    airport, runway = found["airport"], found["runway"]
    size = "%s ft x %s ft" % (format(runway["length_ft"] or 0, ",d"), runway["width_ft"] or "?")
    surface = runway.get("surface") or "surface not given"
    if runway.get("part_paved"):
        surface += " (paved in part only)"
    say("  Runway %s at %s, %s %s. %s, %s, %s%s." % (
        runway["rwy_id"], airport["name"], airport["city"], airport["state"] or airport["country"], size, surface,
        runway["kind"] if runway["kind"] != "runway" else (runway.get("role") or "not listed today"),
        "" if not runway.get("closed") else ", closed by the FAA remark"))
    real = [sibling["rwy_id"] for sibling in found["siblings"] if sibling["current"] and sibling["kind"] == "runway"]
    other = [sibling["rwy_id"] for sibling in found["siblings"] if sibling["current"] and sibling["kind"] != "runway"]
    line = "  Runways of this airport today: %d (%s)" % (len(real), ", ".join(real) or "none")
    if other:
        line += ". Not counted as runways: %s" % ", ".join(other)
    say(line + ".")
    facts = ["public-use" if airport["public_use"] else "private-use",
             "in the national plan (NPIAS)" if airport.get("npias") else "not in the national plan (NPIAS)"]
    if airport.get("status") and airport["status"] != "O":
        facts.append("airport closed (status %s)" % airport["status"])
    if airport.get("military"):
        facts.append("military ownership")
    if airport.get("block_grant_state") and airport.get("npias") and not airport.get("part139"):
        facts.append("paid through a state block grant (%s)" % (airport.get("state_name") or airport["state"]))
    say("  Airport: %s." % ", ".join(facts))
    names = []
    for owner in found["owners"]:
        text = owner["name"]
        for spelling in owner["spellings"]:
            text += " (%s %s)" % (spelling["link"], spelling["name"])
        names.append(text)
    say("  Owner on the FAA record: %s" % (", ".join(names) or "not loaded (privately owned, or no owner given)"))


def _readings(found: Dict[str, object], say, full: bool) -> None:
    readings = found["readings"]
    if not readings:
        say("  Last reported condition: none")
        return
    if not full:
        say("  Last reported condition (the grade in each FAA cycle, never a checked truth): %s" % ", ".join(
            "%s %s" % (reading["grade"] or "NOT REPORTED", reading["cycle"]) for reading in readings))
    else:
        say("Last reported condition. This is the grade in the FAA file of each cycle, never a checked truth.")
        before = None
        for reading in readings:
            notes = []
            if before is not None and reading["rank"] is not None:
                if reading["rank"] < before:
                    notes.append("fell")
                elif reading["rank"] > before:
                    notes.append("rose")
            if reading["latest"]:
                notes.append("latest cycle")
            notes.append("airport inspected %s" % (reading["inspected"] or "on no date given"))
            say("  %s  %-12s %s" % (reading["cycle"], reading["grade"] or "NOT REPORTED", ", ".join(notes)))
            if reading["rank"] is not None:
                before = reading["rank"]
    last = readings[-1]
    if last.get("remark"):
        say('  Inspector\'s remark, %s: "%s"' % (last["cycle"], last["remark"]))
    elif last["grade"] in ("POOR", "FAILED"):
        say("  Inspector's remark, %s: none in the FAA file" % last["cycle"])
    if found["runway"].get("closed_remark") and found["runway"]["closed_remark"] != last.get("remark"):
        say('  FAA remark on the runway: "%s"' % found["runway"]["closed_remark"])
    if not full:
        say("  Airport last inspected, per the FAA record: %s" % (last.get("inspected") or "no date given"))


def print_why(found: Dict[str, object], say: Callable[[str], None] = print, full: bool = False) -> None:
    runway = found["runway"]
    years = found["years"]
    span = "fiscal years %s to %s" % (years[0], years[-1]) if years else "no fiscal year loaded"
    say(found["verdict"])
    say("")
    _header(found, say)
    if not runway["current"]:
        say("  Not listed in the latest cycle. Last listed on %s." % runway["last_cycle"])
    if full:
        say("")
    _readings(found, say, full)

    say("")
    grants = found["grants"]
    shown = grants if full else [grant for grant in grants if any(item["state"] != "NONE" for item in grant["items"])]
    say("Money. FAA airport grants for this airport, %s. The FAA grant file names the airport and the work," % span)
    say("never the runway. A quoted sentence is from the award record of the same grant on USAspending.gov.")
    if not shown:
        say("  no runway work" if grants else "  no grants")
    for grant in shown:
        say("  FY%s  %s  awarded %s  %s  to %s%s" % (
            grant["year"], grant["grant"], grant["awarded"] or "date not given", _money(grant["usd"]),
            grant["sponsor"] or "sponsor not given", "  (state block grant)" if grant["block_grant"] else ""))
        if full and grant["paid_from"]:
            say("        paid from: %s" % grant["paid_from"])
        for item in grant["items"]:
            if not full and item["state"] == "NONE":
                continue
            say("        %d. %s" % (item["position"], item["text"]))
            say("           %s" % _state_text(item, grant["block_grant"]))
            for line in _quote_lines(item, grant):
                say("           %s" % line)
    hidden = len(grants) - len(shown)
    if hidden:
        say("  %d more grant(s) for this airport pay for other work. See them with --full." % hidden)
    if shown:
        say("  An amount is for the whole grant, not for one work item or one runway.")

    say("")
    say("Findings. A finding is a reason to look, not a verdict.")
    if not found["findings"]:
        say("  none for this runway")
    for finding in found["findings"]:
        about = "" if finding["about"] == "Runway" else ", about the %s %s" % (
            "owner" if finding["about"] == "Sponsor" else "airport", finding["subject"])
        say("  %s %s, at %s%s" % (finding["rule"], finding["slug"], finding["at"], about))
        if full or finding["about"] != "Runway" or finding["rule"] not in MONEY_STATE_RULES:
            say("      %s" % finding["detail"])
        if full:
            say("      Rule: %s" % finding["says"])
            for piece in finding["evidence"]:
                # Two work items can carry the same words, so a work item is named with its key.
                name = "%s %s" % (piece["key"], piece["name"]) if piece["label"] == "WorkItem" else piece["name"]
                say("      because of: %s %s" % (piece["label"], name))

    if full:
        say("")
        say("Path. Each walk is a path the graph returned. Under each group is the Cypher that returned it,")
        say("so you can run it again: $airport = '%s', $runway = '%s'." % (found["airport"]["key"], runway["key"]))
        title, cypher, printed = None, None, set()

        def close() -> None:
            if cypher:
                say("    Cypher: %s" % (cypher if cypher not in printed else "the same statement as above"))
                printed.add(cypher)

        for entry in found["paths"]:
            if entry["shows"] != title:
                close()
                title, cypher = entry["shows"], entry["cypher"]
                say("  %s" % title)
            say("    " + path_line(entry["path"]))
        close()
    else:
        say("")
        say("More: add --full for every grant, the evidence of each finding and the paths. "
            "Picture: ledger picture %s %s" % (found["airport"]["arpt_id"], runway["rwy_id"]))


def as_json(found: Dict[str, object]) -> Dict[str, object]:
    """The same evidence as plain values that `json.dumps` can write."""
    out = dict(found)
    out["paths"] = [{"shows": entry["shows"], "path": path_line(entry["path"]), "cypher": entry["cypher"]}
                    for entry in found["paths"]]
    return out


def to_plain(value):
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: to_plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_plain(item) for item in value]
    return value


def print_runways(airport: Dict[str, object], runways: List[Dict[str, object]], say: Callable[[str], None] = print) -> None:
    say("%s, %s %s. Pick a runway:" % (airport["name"], airport["city"], airport["state"] or airport["country"]))
    for runway in runways:
        if not runway["current"]:
            note = "not listed today, last listed %s" % runway["last_cycle"]
        elif runway["kind"] != "runway":
            note = runway["kind"]
        else:
            note = "last reported %s, %s%s" % (runway["grade"] or "with no grade", runway.get("role") or "",
                                              ", closed by the FAA remark" if runway.get("closed") else "")
        rules = ("  findings: %s" % ", ".join(runway["rules"])) if runway["rules"] else ""
        say("  ledger why %s %-9s %6s ft  %-10s %s%s" % (
            airport["arpt_id"], runway["rwy_id"], format(runway["length_ft"] or 0, ",d"), runway.get("surface") or "", note, rules))


def why(store: Path, airport_code: str, runway_id: Optional[str] = None, full: bool = False, fmt: str = "text",
        say: Callable[[str], None] = print) -> int:
    import json

    db = graph.open_store(store, read_only=True)
    try:
        try:
            if not runway_id:
                airport = find_airport(db, airport_code)
                runways = runways_of(db, airport)
                if fmt == "json":
                    say(json.dumps(to_plain({"airport": airport, "runways": runways}), indent=2))
                else:
                    print_runways(airport, runways, say)
                return 0
            airport, runway = find(db, airport_code, runway_id)
        except NotFound as error:
            say("ledger: %s" % error)
            return 1
        found = evidence(db, airport, runway, with_paths=full or fmt == "json")
    finally:
        db.close()
    if fmt == "json":
        say(json.dumps(to_plain(as_json(found)), indent=2))
    else:
        print_why(found, say, full=full)
    return 0


def flagged(store: Path, rule: str, limit: int, fmt: str = "text", say: Callable[[str], None] = print) -> int:
    """List things one rule flags, so a reader can pick one for `ledger why`."""
    import json

    key = rule.upper()
    db = graph.open_store(store, read_only=True)
    try:
        rules = [dict(row) for row in graph.rows(
            db, "MATCH (r:Rule {kind: 'finding'}) RETURN r.key AS key, r.slug AS slug, r.title AS title, "
                "COUNT { (r)<-[:FROM_RULE]-(:Finding) } AS findings ORDER BY r.order")]
        chosen = [row for row in rules if row["key"] == key or row["slug"] == rule.lower()]
        if not chosen:
            say("ledger: no rule %s. Rules: %s" % (rule, ", ".join(row["key"] for row in rules) or "none (run ledger build)"))
            return 1
        chosen = chosen[0]
        found = [dict(row) for row in graph.rows(
            db,
            "MATCH (:Rule {key: $rule})<-[:FROM_RULE]-(f:Finding)-[:ABOUT]->(s) "
            "OPTIONAL MATCH (a:Airport)-[:HAS_RUNWAY]->(s) "
            "RETURN labels(s)[0] AS about, coalesce(a.arpt_id, s.arpt_id) AS airport, s.rwy_id AS runway, s.name AS name, "
            "f.at AS at, f.detail AS detail ORDER BY f.at DESC, name LIMIT $limit",
            {"rule": chosen["key"], "limit": limit},
        )]
    finally:
        db.close()
    if fmt == "json":
        say(json.dumps({"rule": chosen, "shown": found, "rules": rules}, indent=2))
        return 0
    say("%s %s. %s" % (chosen["key"], chosen["slug"], chosen["title"]))
    say("%d findings, showing %d." % (chosen["findings"], len(found)))
    for row in found:
        if row["about"] == "Runway":
            say("  ledger why %s %s" % (row["airport"], row["runway"]))
        elif row["about"] == "Airport":
            say("  ledger why %s" % row["airport"])
        else:
            say("  %s" % row["name"])
        say("      %s" % row["detail"])
    say("Other rules: " + "  ".join("%s %d" % (row["key"], row["findings"]) for row in rules if row["key"] != chosen["key"]))
    return 0
