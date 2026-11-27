"""`ledger export-web`: write the two data files of the live page in docs/demo.

Relate's browser build runs in memory and cannot open a `.rl` file. So the page gets rows,
exported from the store, and loads them into the browser engine with plain Cypher.

    data.json     the slice: every airport that a finding touches, with its runways, readings,
                  owners, grants, work items, award records and sentences, and all the rules and
                  classes. It holds what the load wrote and nothing a rule derived: no link from a
                  work item to its sentence, no FUNDS link, no RULED_OUT link and no Finding. The
                  page derives them in the browser, by running the Cypher of the Rule nodes, as
                  `ledger build` does (ledger/derive.py).
    numbers.json  the headline numbers, counted on the full store, never on the slice.

The slice is closed under the rules. Before anything is written, this module loads the slice
into a memory engine, derives, and compares every finding with the store. If one differs, the
export stops. So "the page finds what the file holds" is checked on every export.

Everything the page runs is in data.json: the statements that load it, the statements that
derive, and the queries that draw a runway or the path of one owner. The JavaScript holds no
Cypher of its own.

The store is opened read-only. The output is the same bytes for the same store.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

import relate

from ledger import derive, graph, ontology, paths, stats, why

OUT = paths.ROOT / "docs" / "demo"
WASM_PACKAGE = "@relate/relate-wasm"

# What the rules make. None of it is exported: the page makes it again.
DERIVED_LABELS = ("Finding",) + derive.VERDICT_NODES
DERIVED_LINKS = derive.VERDICT_LINKS + ("FROM_RULE", "ABOUT", "BECAUSE_OF")

# Small lists that every rule may read. They are exported whole.
WHOLE_LABELS = ("DataCycle", "State", "FiscalYear", "WorkType", "AssetType", "SourceFile", "Class", "Rule")

LOAD_NODES = "UNWIND $rows AS r CREATE (n:%s) SET n = r"
LOAD_LINKS = "UNWIND $rows AS r MATCH (a:%s {key: r[0]}), (b:%s {key: r[1]}) CREATE (a)-[l:%s]->(b) SET l = r[2]"
TO_DATE = "MATCH (n:%s) WHERE n.%s IS NOT NULL SET n.%s = date(n.%s)"

# The runway the page opens on, then the one-click examples. Each is used only if the store
# holds it; an invented test world falls back to its own first findings.
START = ("FLO", "01/19")
COMPARE = ("P10", "04/22")
# The owner whose path the page draws for rule R12: (name on the FAA record, state).
OWNER = ("STATE OF VERMONT", "VT")
EXAMPLES = (
    ("K68", "01/19", "Land, not pavement"),
    ("LHX", "12/30", "Check: the sentence and the register differ"),
    ("F41", "16/34", "Found inside a state block grant"),
)

# The queries of the page. Each is written so that it gives the same rows on the slice as on
# the full store, and the parity test runs every one of them on both.
QUERIES = {
    "case": """
MATCH (a:Airport {key: $airport})-[:HAS_RUNWAY]->(w:Runway {key: $runway})
OPTIONAL MATCH (a)-[:IN_STATE]->(s:State)
RETURN a.key AS airport, a.arpt_id AS code, a.facility_name AS airport_name, a.city AS city,
       s.key AS state, s.name AS state_name, s.block_grant AS block_grant_state, a.npias AS npias,
       w.key AS runway, w.rwy_id AS rwy_id, w.length_ft AS length_ft, w.width_ft AS width_ft,
       w.surface AS surface, w.role AS role
""",
    "owners": """
MATCH (s:Sponsor)-[:OWNS]->(:Airport {key: $airport})
RETURN s.key AS key, s.name AS name,
       [(s)-[:SAME_AS]->(:Owner)<-[l:SAME_AS|MAY_BE_SAME]-(r:Sponsor)
        WHERE r <> s AND EXISTS { (r)-[:RECEIVED]->(:Grant)-[:FOR_AIRPORT]->(:Airport {key: $airport}) } |
        {name: r.name, link: type(l)}] AS spellings
ORDER BY name
""",
    "runways": """
MATCH (:Airport {key: $airport})-[:HAS_RUNWAY]->(w:Runway {current: true, kind: 'runway'})
RETURN w.key AS key, w.rwy_id AS rwy_id, w.length_ft AS length_ft, w.surface AS surface, w.role AS role,
       [(w)-[:HAS_READING]->(d:ConditionReading)-[:IN_CYCLE]->(:DataCycle {latest: true}) | d.grade][0] AS grade,
       [(w)<-[:ABOUT]-(:Finding)-[:FROM_RULE]->(r:Rule) | r.key] AS rules
ORDER BY rwy_id
""",
    # The reading history as one walk along NEXT: a quantified path, as in `ledger why`.
    "readings": """
MATCH (:Runway {key: $runway})-[:HAS_READING]->(first:ConditionReading)
WHERE NOT EXISTS { (:ConditionReading)-[:NEXT]->(first) }
MATCH p = (first)-[:NEXT]->{0,40}(last:ConditionReading)
WHERE NOT EXISTS { (last)-[:NEXT]->(:ConditionReading) }
UNWIND nodes(p) AS d
MATCH (d)-[:IN_CYCLE]->(c:DataCycle)
RETURN c.key AS cycle, d.grade AS grade, d.remark AS remark, d.inspected AS inspected, c.latest AS latest
ORDER BY cycle
""",
    # Grants for the airport, and state block grants whose record names this runway.
    "grants": """
MATCH (g:Grant)
WHERE EXISTS { (g)-[:FOR_AIRPORT]->(:Airport {key: $airport}) }
   OR EXISTS { (g)-[:HAS_ITEM]->(:WorkItem)-[:FUNDS]->(:Runway {key: $runway}) }
OPTIONAL MATCH (s:Sponsor)-[:RECEIVED]->(g)
OPTIONAL MATCH (g)-[:IN_YEAR]->(y:FiscalYear)
OPTIONAL MATCH (g)-[:DESCRIBED_BY]->(record:AwardRecord)
RETURN g.key AS grant, y.year AS year, toString(g.award_date) AS awarded, g.total_usd AS usd,
       g.block_grant AS block_grant, s.name AS sponsor, record.key AS record, record.url AS record_url,
       record.phases AS phases, record.pays_for AS pays_for
ORDER BY awarded, grant
""",
    "items": """
MATCH (g:Grant)-[:HAS_ITEM]->(i:WorkItem)-[:ON_ASSET]->(t:AssetType)
WHERE g.key IN $grants
RETURN g.key AS grant, i.key AS key, i.name AS text, i.position AS position, t.on_runway AS on_runway,
       t.runway_surface AS surface
ORDER BY grant, position
""",
    # The three kinds of link from money to a runway, as the graph holds them right now.
    "links": """
MATCH (g:Grant)-[:HAS_ITEM]->(i:WorkItem)-[l:MAY_FUND|FUNDS|RULED_OUT]->(w:Runway)
WHERE g.key IN $grants
RETURN i.key AS item, w.key AS runway, w.rwy_id AS rwy_id, type(l) AS type, l.basis AS basis, l.rule AS rule
ORDER BY item, runway, type
""",
    "quotes": """
MATCH (g:Grant)-[:HAS_ITEM]->(i:WorkItem)-[e:EVIDENCED_BY]->(m:Mention)
WHERE g.key IN $grants
RETURN i.key AS item, m.key AS mention, m.position AS position, e.basis AS basis, m.quote AS quote,
       m.unmatched AS unmatched, m.feet AS feet, [(m)-[:NAMES]->(w:Runway) | w.rwy_id] AS names
ORDER BY item, position, mention
""",
    "findings": """
MATCH (r:Rule)<-[:FROM_RULE]-(f:Finding)-[:ABOUT]->(subject)
WHERE subject.key IN $subjects
RETURN f.key AS key, r.key AS rule, r.slug AS slug, r.title AS title, r.order AS position, f.at AS at,
       f.detail AS detail, labels(subject)[0] AS about, subject.name AS subject, subject.key AS subject_key
ORDER BY position, at, key
""",
    "flagged": """
MATCH (:Rule {key: $rule})<-[:FROM_RULE]-(f:Finding)-[:ABOUT]->(w:Runway)<-[:HAS_RUNWAY]-(a:Airport)
OPTIONAL MATCH (a)-[:IN_STATE]->(s:State)
RETURN a.key AS airport, w.key AS runway, a.arpt_id AS code, w.rwy_id AS rwy_id, a.facility_name AS name,
       a.city AS city, s.key AS state, f.at AS at, f.detail AS detail
ORDER BY code, rwy_id, at
""",
    "counts": """
MATCH (r:Rule {kind: 'finding'})
OPTIONAL MATCH (r)-[:APPLIES_TO]->(c:Class)
OPTIONAL MATCH (r)<-[:FROM_RULE]-(f:Finding)
RETURN r.key AS rule, r.slug AS slug, r.title AS title, r.order AS position, c.key AS about, count(f) AS findings
ORDER BY position
""",
    # The same list for the two rules that are not about a runway: R11 flags an airport, R12 an owner.
    "flagged_airports": """
MATCH (:Rule {key: $rule})<-[:FROM_RULE]-(f:Finding)-[:ABOUT]->(a:Airport)
OPTIONAL MATCH (a)-[:IN_STATE]->(s:State)
OPTIONAL MATCH (a)-[:HAS_RUNWAY]->(w:Runway {current: true, kind: 'runway', longest: true})
WITH a, s, f, w ORDER BY w.rwy_id
WITH a, s, f, collect(w)[0] AS w
RETURN a.key AS airport, w.key AS runway, a.arpt_id AS code, w.rwy_id AS rwy_id, a.facility_name AS name,
       a.city AS city, s.key AS state, f.at AS at, f.detail AS detail
ORDER BY code, at
""",
    "flagged_owners": """
MATCH (:Rule {key: $rule})<-[:FROM_RULE]-(f:Finding)-[:ABOUT]->(o:Sponsor)
RETURN o.key AS owner, o.name AS name, o.state AS state, f.at AS at, f.detail AS detail
ORDER BY name, state, at
""",
}

# The queries that draw the path of one owner, for rule R12: a runway flagged by R4 at one of
# its airports, and runway money for certain at another. Each takes $owner, a Sponsor key, and
# starts from the finding the rule wrote, so the page draws what the rule found.
OWNER_QUERIES = {
    "owner": """
MATCH (o:Sponsor {key: $owner})
OPTIONAL MATCH (o)<-[:ABOUT]-(f:Finding)-[:FROM_RULE]->(r:Rule)
RETURN o.key AS key, o.name AS name, o.state AS state, r.key AS rule, r.slug AS slug, r.title AS title,
       f.at AS at, f.detail AS detail
ORDER BY rule, at
""",
    "owner_here": """
MATCH (:Sponsor {key: $owner})<-[:ABOUT]-(f:Finding)-[:FROM_RULE]->(:Rule {slug: 'one-owner-two-airports'})
MATCH (f)-[:BECAUSE_OF]->(found:Finding)-[:ABOUT]->(w:Runway)<-[:HAS_RUNWAY]-(a:Airport)
MATCH (found)-[:FROM_RULE]->(r:Rule)
MATCH (w)-[:HAS_READING]->(d:ConditionReading)-[:IN_CYCLE]->(:DataCycle {latest: true})
RETURN a.key AS airport, a.arpt_id AS code, a.facility_name AS airport_name, a.city AS city, w.key AS runway,
       w.rwy_id AS rwy_id, w.length_ft AS length_ft, w.surface AS surface, w.role AS role, d.grade AS grade,
       d.remark AS remark, r.key AS rule, r.slug AS slug, found.detail AS detail
ORDER BY code, rwy_id
""",
    "owner_there": """
MATCH (o:Sponsor {key: $owner})<-[:ABOUT]-(f:Finding)-[:FROM_RULE]->(:Rule {slug: 'one-owner-two-airports'})
MATCH (f)-[:BECAUSE_OF]->(i:WorkItem)-[l:FUNDS]->(w:Runway)<-[:HAS_RUNWAY]-(a:Airport)<-[:OWNS]-(o)
MATCH (g:Grant)-[:HAS_ITEM]->(i)
OPTIONAL MATCH (r:Sponsor)-[:RECEIVED]->(g)
OPTIONAL MATCH (g)-[:IN_YEAR]->(y:FiscalYear)
OPTIONAL MATCH (g)-[:DESCRIBED_BY]->(record:AwardRecord)
RETURN a.key AS airport, a.arpt_id AS code, a.facility_name AS airport_name, a.city AS city, w.key AS runway,
       w.rwy_id AS rwy_id, w.length_ft AS length_ft, w.surface AS surface, w.role AS role,
       [(w)-[:HAS_READING]->(d:ConditionReading)-[:IN_CYCLE]->(:DataCycle {latest: true}) | d.grade][0] AS grade,
       g.key AS grant, y.year AS year, toString(g.award_date) AS awarded, g.total_usd AS usd, r.name AS recipient,
       CASE WHEN r = o THEN 'the same spelling'
            WHEN EXISTS { (o)-[:SAME_AS]->(:Owner)<-[:SAME_AS]-(r) } THEN 'SAME_AS'
            WHEN EXISTS { (o)-[:SAME_AS]->(:Owner)<-[:MAY_BE_SAME]-(r) } THEN 'MAY_BE_SAME'
            ELSE null END AS walked,
       record.url AS record_url, record.pays_for AS pays_for, i.key AS item, i.name AS text, i.position AS position,
       l.basis AS basis, [(i)-[:EVIDENCED_BY]->(m:Mention)-[:NAMES]->(w) | m.quote] AS quotes
ORDER BY code, rwy_id, awarded, grant, position
""",
    # The walk itself, as one path pattern: from the runway with nothing funded, up to its owner,
    # down to another airport of the same owner, and on to the grant that funds a runway there.
    "owner_path": """
MATCH (o:Sponsor {key: $owner})-[:OWNS]->(a1:Airport)-[:HAS_RUNWAY]->(w1:Runway)
      <-[:ABOUT]-(:Finding)-[:FROM_RULE]->(:Rule {slug: 'eligible-nothing-funded'})
MATCH p = (w1)<-[:HAS_RUNWAY]-(a1)<-[:OWNS]-(o)-[:OWNS]->(a2:Airport)-[:HAS_RUNWAY]->(w2:Runway)
          <-[:FUNDS]-(i:WorkItem)<-[:HAS_ITEM]-(g:Grant)<-[:RECEIVED]-(r:Sponsor)
WHERE a2 <> a1 AND EXISTS { (i)-[:ON_ASSET]->(:AssetType {runway_surface: true}) }
  AND NOT EXISTS { (g)-[:DESCRIBED_BY]->(:AwardRecord {pays_for: 'land acquisition'}) }
  AND (r = o OR EXISTS { (o)-[:SAME_AS]->(:Owner)<-[:SAME_AS|MAY_BE_SAME]-(r) })
RETURN w1.name AS nothing_funded_here, w2.name AS runway_money_there, g.key AS grant, i.key AS work_item,
       r.name AS recipient, length(p) AS links_walked
ORDER BY nothing_funded_here, runway_money_there, grant, work_item
""",
}

# Queries the page runs that the parity test leaves out, each for the reason given.
PAGE_ONLY = {
    # Full-text search and a graph walk in one statement. The full store holds every airport,
    # the slice holds the flagged ones, so the hits differ by design.
    "search": """
MATCH (a:Airport)
SEARCH a IN (FULLTEXT INDEX airport_text FOR $text LIMIT 8) SCORE AS score
MATCH (a)-[:HAS_RUNWAY]->(w:Runway {current: true, kind: 'runway'})
OPTIONAL MATCH (a)-[:IN_STATE]->(s:State)
RETURN a.key AS airport, w.key AS runway, a.arpt_id AS code, w.rwy_id AS rwy_id, a.facility_name AS name,
       a.city AS city, s.key AS state, score,
       [(w)<-[:ABOUT]-(:Finding)-[:FROM_RULE]->(r:Rule) | r.key] AS rules
ORDER BY score DESC, code, rwy_id
""",
    "size": """
MATCH (n) WITH count(n) AS nodes
MATCH ()-[l]->() RETURN nodes, count(l) AS links
""",
    "engine": "CALL dbms.components() YIELD name, versions WHERE name = 'Relate' RETURN versions[0] AS version",
    "rules": derive.RULES_IN_ORDER.replace("r.cypher AS cypher", "r.cypher AS cypher, r.match AS match, r.says AS says"),
    # Remove one quoted sentence, and keep what is needed to put it back: the node and the two
    # links the load wrote. The link to its work item is not kept: rule V1 derives it again.
    "sentence": """
MATCH (r:AwardRecord)-[:HAS_MENTION]->(m:Mention {key: $mention})
RETURN properties(m) AS props, r.key AS record,
       [(m)-[n:NAMES]->(w:Runway) | [m.key, w.key, properties(n)]] AS names,
       [(i:WorkItem)-[:EVIDENCED_BY]->(m) | i.key] AS items
""",
    "remove_sentence": "MATCH (m:Mention {key: $mention}) DETACH DELETE m",
}

# The verdict links inside the slice, counted the same way on both engines. A verdict rule
# makes more links on the full store than on the slice, so the count is limited to the
# airports of the slice, passed as $airports.
VERDICTS_IN_SLICE = {
    "sentences": """
MATCH (a:Airport)<-[:FOR_AIRPORT]-(:Grant)-[:HAS_ITEM]->(:WorkItem)-[l:EVIDENCED_BY]->(:Mention)
WHERE a.key IN $airports
RETURN l.rule AS rule, l.basis AS basis, count(l) AS links
ORDER BY rule, basis
""",
    "money": """
MATCH (a:Airport)-[:HAS_RUNWAY]->(w:Runway)<-[l:FUNDS|RULED_OUT]-(:WorkItem)
WHERE a.key IN $airports
RETURN l.rule AS rule, type(l) AS type, l.basis AS basis, count(l) AS links
ORDER BY rule, type, basis
""",
    "owners": """
MATCH (o:Sponsor)-[:OWNS]->(a:Airport)<-[:FOR_AIRPORT]-(:Grant)<-[:RECEIVED]-(r:Sponsor)
WHERE a.key IN $airports AND o <> r
MATCH (r)-[l:SAME_AS|MAY_BE_SAME]->(x:Owner {key: o.canon})
WITH DISTINCT r.key AS spelling, x.key AS owner, l.rule AS rule, type(l) AS type
RETURN rule, type, count(*) AS links
ORDER BY rule, type
""",
}

STORED_FINDINGS = """
MATCH (r:Rule)<-[:FROM_RULE]-(f:Finding)-[:ABOUT]->(s)
RETURN r.key AS rule, s.key AS subject, f.at AS at, f.detail AS detail, [(f)-[:BECAUSE_OF]->(e) | e.key] AS evidence
"""


class ExportError(Exception):
    """The slice cannot be exported. The message is written for a person."""


class _Recorder:
    """Stands in for a connection and keeps the statements, so the page runs the schema of
    ledger/graph.py itself and not a copy of it."""

    def __init__(self) -> None:
        self.statements: List[str] = []

    def execute(self, query: str, params=None) -> None:
        self.statements.append(" ".join(query.split()))

    def flush(self) -> None:
        pass


def _plain(value):
    """A property value as JSON can hold it. A date becomes its ISO text."""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def read_store(db) -> Tuple[Dict[str, Dict[str, dict]], List[dict], Set[Tuple[str, str]]]:
    """Every node and link of the store as plain values, and which properties are dates."""
    nodes: Dict[str, Dict[str, dict]] = {}
    dates: Set[Tuple[str, str]] = set()
    for label in graph.LABELS:
        found = {}
        for row in graph.rows(db, "MATCH (n:%s) RETURN n" % label):
            properties = {}
            for name, value in row["n"].properties.items():
                if value is None:
                    continue
                if hasattr(value, "isoformat"):
                    dates.add((label, name))
                properties[name] = _plain(value)
            found[properties["key"]] = properties
        nodes[label] = found
    links = []
    for kind in ontology.link_kinds(db):
        rows = graph.rows(
            db, "MATCH (a:%s)-[l:%s]->(b:%s) RETURN a.key AS a, b.key AS b, properties(l) AS p" % (
                kind["from"], kind["type"], kind["to"]))
        links.append({"from": kind["from"], "type": kind["type"], "to": kind["to"],
                      "rows": [[row["a"], row["b"], {name: _plain(value) for name, value in row["p"].items()
                                                     if value is not None}] for row in rows]})
    return nodes, links, dates


def choose(nodes: Dict[str, Dict[str, dict]], links: List[dict]) -> Dict[str, Set[str]]:
    """The keys of the slice, by label.

    It starts from every node a finding is about or rests on, and grows until it is closed:
    an airport brings its runways, readings, owners and grants, and every record that names
    it; a runway brings every sentence that names it (a state block grant can pay for a runway
    and name it only there); a grant brings its airport, its work items, its recipient and its
    record; a record brings its sentences and the airport it names; a sentence brings the
    airport of each runway it names. So whatever a rule reads around a flagged airport is in
    the slice whole, and the rule gives the same answer.
    """
    out: Dict[Tuple[str, str, str], Dict[str, List[str]]] = {}
    back: Dict[Tuple[str, str, str], Dict[str, List[str]]] = {}
    for kind in links:
        name = (kind["from"], kind["type"], kind["to"])
        forward = out.setdefault(name, {})
        reverse = back.setdefault(name, {})
        for start, end, _ in kind["rows"]:
            forward.setdefault(start, []).append(end)
            reverse.setdefault(end, []).append(start)

    chosen: Dict[str, Set[str]] = {label: set() for label in graph.LABELS}
    waiting: List[Tuple[str, str]] = []

    def add(label: str, keys: Iterable[str]) -> None:
        for key in keys:
            if key not in chosen[label]:
                chosen[label].add(key)
                waiting.append((label, key))

    def ahead(start: str, link: str, end: str, key: str) -> List[str]:
        return out.get((start, link, end), {}).get(key, [])

    def behind(start: str, link: str, end: str, key: str) -> List[str]:
        return back.get((start, link, end), {}).get(key, [])

    for kind in links:
        if kind["type"] in ("ABOUT", "BECAUSE_OF"):
            add(kind["to"], [end for _, end, _ in kind["rows"] if kind["to"] not in DERIVED_LABELS])
    while waiting:
        label, key = waiting.pop()
        if label == "Airport":
            add("Runway", ahead("Airport", "HAS_RUNWAY", "Runway", key))
            add("Sponsor", behind("Sponsor", "OWNS", "Airport", key))
            add("Grant", behind("Grant", "FOR_AIRPORT", "Airport", key))
            add("AwardRecord", behind("AwardRecord", "NAMES_AIRPORT", "Airport", key))
        elif label == "Runway":
            add("Airport", behind("Airport", "HAS_RUNWAY", "Runway", key))
            add("ConditionReading", ahead("Runway", "HAS_READING", "ConditionReading", key))
            add("Mention", behind("Mention", "NAMES", "Runway", key))
        elif label == "ConditionReading":
            add("Runway", behind("Runway", "HAS_READING", "ConditionReading", key))
        elif label == "Grant":
            add("Airport", ahead("Grant", "FOR_AIRPORT", "Airport", key))
            add("WorkItem", ahead("Grant", "HAS_ITEM", "WorkItem", key))
            add("Sponsor", behind("Sponsor", "RECEIVED", "Grant", key))
            add("AwardRecord", ahead("Grant", "DESCRIBED_BY", "AwardRecord", key))
        elif label == "WorkItem":
            add("Grant", behind("Grant", "HAS_ITEM", "WorkItem", key))
        elif label == "AwardRecord":
            add("Grant", behind("Grant", "DESCRIBED_BY", "AwardRecord", key))
            add("Mention", ahead("AwardRecord", "HAS_MENTION", "Mention", key))
            add("Airport", ahead("AwardRecord", "NAMES_AIRPORT", "Airport", key))
        elif label == "Mention":
            add("AwardRecord", behind("AwardRecord", "HAS_MENTION", "Mention", key))
            add("Runway", ahead("Mention", "NAMES", "Runway", key))
    for label in WHOLE_LABELS:
        chosen[label] = set(nodes[label])
    for label in DERIVED_LABELS:
        chosen[label] = set()
    return chosen


def load_steps(nodes, links, dates, chosen) -> Dict[str, list]:
    """The slice as statements with their rows, in the order they must run."""
    node_steps = []
    for label in graph.LABELS:
        rows = [nodes[label][key] for key in sorted(chosen[label])]
        if rows:
            node_steps.append({"label": label, "cypher": LOAD_NODES % label, "rows": rows})
    link_steps = []
    for kind in sorted(links, key=lambda kind: (kind["type"], kind["from"], kind["to"])):
        if kind["type"] in DERIVED_LINKS:
            continue
        rows = sorted((row for row in kind["rows"] if row[0] in chosen[kind["from"]] and row[1] in chosen[kind["to"]]),
                      key=lambda row: (row[0], row[1], json.dumps(row[2], sort_keys=True)))
        if rows:
            link_steps.append({"type": kind["type"], "from": kind["from"], "to": kind["to"],
                               "cypher": LOAD_LINKS % (kind["from"], kind["to"], kind["type"]), "rows": rows})
    after = [TO_DATE % (label, name, name, name) for label, name in sorted(dates) if label not in DERIVED_LABELS]
    return {"nodes": node_steps, "links": link_steps, "after": after}


def schema_statements() -> List[str]:
    recorder = _Recorder()
    graph.create_schema(recorder)
    return recorder.statements


def clear_statements() -> List[str]:
    """What ledger/derive.py deletes before it derives, as plain statements."""
    return (["MATCH (f:Finding) DETACH DELETE f"]
            + ["MATCH ()-[l:%s]->() DELETE l" % name for name in derive.VERDICT_LINKS]
            + ["MATCH (n:%s) DETACH DELETE n" % label for label in derive.VERDICT_NODES])


def load_into(db, data: Dict[str, object]) -> None:
    """Load an exported slice into an empty engine, as the page does."""
    for statement in data["schema"]:
        db.execute(statement)
    for step in list(data["nodes"]) + list(data["links"]):
        db.execute(step["cypher"], {"rows": step["rows"]})
    for statement in data["after"]:
        db.execute(statement)


def finding_set(db) -> Set[tuple]:
    return {(row["rule"], row["subject"], row["at"], row["detail"], tuple(sorted(row["evidence"])))
            for row in graph.rows(db, STORED_FINDINGS)}


LISTS = ("flagged", "flagged_airports", "flagged_owners")


def _cases(db, chosen) -> List[Dict[str, str]]:
    """The opening runway and the one-click examples, as keys the page can ask for.

    A case is a runway (airport and runway keys) or, for rule R12, an owner (a Sponsor key)."""
    def find(code: str, rwy: str) -> Optional[Dict[str, str]]:
        row = db.execute(
            "MATCH (a:Airport {arpt_id: $code, current: true})-[:HAS_RUNWAY]->(w:Runway {rwy_id: $rwy, current: true}) "
            "RETURN a.key AS airport, w.key AS runway, a.arpt_id + ' ' + w.rwy_id AS name ORDER BY airport LIMIT 1",
            {"code": code, "rwy": rwy}).fetchone()
        return dict(row) if row and row["runway"] in chosen["Runway"] else None

    def first(rule: str, skip: Set[str]) -> Optional[Dict[str, str]]:
        for row in graph.rows(db, QUERIES["flagged"], {"rule": rule}):
            if row["runway"] not in skip:
                return {"airport": row["airport"], "runway": row["runway"], "name": "%s %s" % (row["code"], row["rwy_id"])}
        return None

    def owner() -> Optional[Dict[str, str]]:
        """The owner of OWNER if rule R12 flags it, else the first owner the rule flags."""
        rule = graph.one(db, "MATCH (r:Rule {slug: 'one-owner-two-airports'}) RETURN r.key AS key")
        flagged = [dict(row) for row in graph.rows(db, QUERIES["flagged_owners"], {"rule": rule})]
        wanted = [row for row in flagged if (row["name"], row["state"]) == OWNER] or flagged
        return {"owner": wanted[0]["owner"], "name": wanted[0]["name"]} if wanted else None

    cases: List[Dict[str, str]] = []
    used: Set[str] = set()

    def keep(case: Optional[Dict[str, str]], role: str, label: str) -> None:
        if case and case.get("runway", case.get("owner")) not in used:
            used.add(case.get("runway", case.get("owner")))
            cases.append(dict(case, role=role, label=label))

    keep(find(*START) or first("R1", used), "start", "The money went to the runway beside it")
    keep(owner(), "owner", "One owner, two airports")
    keep(find(*COMPARE) or first("R2", used), "compare", "Compare with a certain link")
    for code, rwy, label in EXAMPLES:
        keep(find(code, rwy), "example", label)
    if not any(case["role"] == "example" for case in cases):
        keep(first("R3", used), "example", "Still unknown")
        keep(first("R4", used), "example", "Eligible, nothing funded")
    if not cases or "runway" not in cases[0]:
        raise ExportError("the store holds no finding about a runway, so the page has nothing to open on")
    return cases


def build_slice(db) -> Dict[str, object]:
    nodes, links, dates = read_store(db)
    chosen = choose(nodes, links)
    steps = load_steps(nodes, links, dates, chosen)
    queries = dict(QUERIES)
    queries.update(OWNER_QUERIES)
    queries.update(PAGE_ONLY)
    data = {
        "meta": {
            "store": paths.STORE.name,
            "relate_db": relate.__version__,
            "wasm_package": "%s %s" % (WASM_PACKAGE, relate.__version__),
            "latest_cycle": graph.one(db, "MATCH (c:DataCycle {latest: true}) RETURN c.key AS key"),
            "airports": sorted(chosen["Airport"]),
            "nodes": sum(len(step["rows"]) for step in steps["nodes"]),
            "links": sum(len(step["rows"]) for step in steps["links"]),
            "cases": _cases(db, chosen),
        },
        "schema": schema_statements(),
        "nodes": steps["nodes"],
        "links": steps["links"],
        "after": steps["after"],
        "derive": {"clear": clear_statements(), "rules": derive.RULES_IN_ORDER, "read_tail": ontology.READ_TAIL},
        "queries": {name: text.strip() for name, text in sorted(queries.items())},
        "parity": {"runway": sorted(set(QUERIES) - set(LISTS) - {"counts"}), "owner": sorted(OWNER_QUERIES),
                   "lists": list(LISTS),
                   "verdicts": {name: text.strip() for name, text in VERDICTS_IN_SLICE.items()}},
    }
    return data


def self_check(db, data: Dict[str, object]) -> Dict[str, int]:
    """Load the slice into a memory engine, derive, and compare every finding with the store."""
    memory = graph.open_store(":memory:")
    try:
        load_into(memory, data)
        derive.derive(memory)
        found = finding_set(memory)
        size = memory.execute(QUERIES_SIZE).fetchone()
    finally:
        memory.close()
    stored = finding_set(db)
    if found != stored:
        only_slice = sorted(found - stored)[:3]
        only_store = sorted(stored - found)[:3]
        raise ExportError(
            "the slice does not derive the findings of the store: %d only on the slice, %d only in the store. "
            "First ones: %s %s" % (len(found - stored), len(stored - found),
                                   [row[:3] for row in only_slice], [row[:3] for row in only_store]))
    return {"findings": len(found), "nodes_after_derive": size["nodes"], "links_after_derive": size["links"]}


QUERIES_SIZE = PAGE_ONLY["size"]


def numbers(store: Path, data: Dict[str, object], checked: Dict[str, int]) -> Dict[str, object]:
    """The headline numbers, from `ledger stats` on the full store."""
    full = why.to_plain(stats.stats(store, say=lambda line: None))
    money = full["money"]
    return {
        "store": {
            "file": data["meta"]["store"],
            "megabytes": round(full["megabytes"], 1),
            "nodes": sum(row["n"] for row in full["nodes"]),
            "links": sum(row["n"] for row in full["links"]),
            "relate_db": data["meta"]["relate_db"],
            "latest_cycle": data["meta"]["latest_cycle"],
        },
        "headline": {
            "work_items_for_runway_work": money["work_items"],
            "in_grants": money["grants"],
            "named_by_the_faa_grant_file": money["faa_file_names_the_runway"],
            "named_by_the_award_record": money["award_record_names_a_runway"],
            "share_named_by_the_award_record": stats._share(money["award_record_names_a_runway"], money["work_items"]),
        },
        "latest": full["latest"],
        "parts": full["parts"],
        "poor_paved": full["poor_paved"],
        "money": money,
        "money_links": full["money_links"],
        "rules": full["rules"],
        "findings": full["findings"],
        "slice": {
            "airports": len(data["meta"]["airports"]),
            "nodes_loaded": data["meta"]["nodes"],
            "links_loaded": data["meta"]["links"],
            "nodes_after_derive": checked["nodes_after_derive"],
            "links_after_derive": checked["links_after_derive"],
            "findings_derived": checked["findings"],
            "same_findings_as_the_store": True,
        },
    }


def _write(path: Path, value: Dict[str, object], indent: Optional[int] = None) -> int:
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, indent=indent,
                      separators=(",", ": ") if indent else (",", ":"))
    path.write_bytes((text + "\n").encode("utf-8"))
    return path.stat().st_size


def export_web(store: Path, out: Path = OUT, say: Callable[[str], None] = print) -> Dict[str, object]:
    db = graph.open_store(store, read_only=True)
    try:
        if graph.one(db, "MATCH (f:Finding) RETURN count(f) AS n") == 0:
            raise graph.StoreError("%s holds no findings yet. Run: ledger build" % paths.show(store))
        data = build_slice(db)
        checked = self_check(db, data)
    finally:
        db.close()
    report = numbers(store, data, checked)
    out.mkdir(parents=True, exist_ok=True)
    data_bytes = _write(out / "data.json", data)
    _write(out / "numbers.json", report, indent=2)
    say("Exported from %s, opened read-only." % paths.show(store))
    say("  %s  the slice: %d airports, %d nodes, %d links, %.1f MB" % (
        paths.show(out / "data.json"), report["slice"]["airports"], data["meta"]["nodes"], data["meta"]["links"],
        data_bytes / 1e6))
    say("  %s  the headline numbers, counted on the full store (%d nodes, %d links)" % (
        paths.show(out / "numbers.json"), report["store"]["nodes"], report["store"]["links"]))
    say("  Checked: the slice, loaded into a memory engine and derived, gives the same %d findings as the store." % (
        checked["findings"]))
    say("Open the page: python -m http.server -d docs/demo 8000, then http://localhost:8000")
    return report
