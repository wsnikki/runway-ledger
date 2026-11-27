"""The Relate store: how it is opened, its schema, and the Cypher that loads it.

The load writes what the sources say, read into words: airports, runways, readings, grants,
work items, award records, and each sentence that names a runway (a Mention with the designators,
verb words, asset kinds and feet it holds). It also writes two links that are look-ups, not
judgements: MAY_FUND (one candidate per runway of the airport) and NAMES (the runway of that
airport whose number a sentence writes).

Which sentence belongs to which work item (EVIDENCED_BY), which runway a work item pays for
(FUNDS, RULED_OUT), which spellings are one owner (SAME_AS, MAY_BE_SAME) and every Finding
are derived afterwards, inside the graph, by the Cypher kept on the Rule nodes
(see ledger/derive.py).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import relate

from ledger import paths

# Every kind of node carries a unique `key` and a readable `name`.
LABELS = (
    "Airport", "Runway", "ConditionReading", "DataCycle", "State", "Sponsor", "Owner", "Grant",
    "FiscalYear", "WorkItem", "WorkType", "AssetType", "AwardRecord", "Mention", "SourceFile",
    "Class", "Rule", "Finding",
)

# How the store file is kept small without any tool. A `.rl` file never shrinks: it keeps the
# most space it ever needed. Two things decide that peak, and both are set here.
#   BATCH        rows per write. Each batch is checkpointed, so the write-ahead log holds one
#                batch at a time. With 10,000 wide rows the log alone needed 10 MB.
#   SHARD_BYTES  the target size of one Parquet shard of the snapshot, passed to the engine as
#                RELATE_SHARD_TARGET_BYTES (a documented variable; its default is 256 MiB). With
#                one big shard every checkpoint rewrites the whole snapshot and the file ends
#                at twice its content. With 1 MiB shards a checkpoint rewrites what changed.
# Measured on the full graph: 28.4 MB with the defaults, 16.7 MB with these, against 14.3 MB
# for a copy made by `relate clone`, which holds the current state and nothing else.
BATCH = 2000
SHARD_BYTES = 1 << 20


class StoreError(Exception):
    """The store is missing or cannot be opened. The message is written for a person."""


def open_store(path, read_only: bool = False):
    """Open the store. Every command except `ledger build` opens it read-only."""
    if str(path) == ":memory:":
        return relate.connect(":memory:")
    path = Path(path)
    if read_only and not path.exists():
        raise StoreError("%s does not exist yet. Run: ledger build" % paths.show(path))
    if not read_only:
        os.environ.setdefault("RELATE_SHARD_TARGET_BYTES", str(SHARD_BYTES))
    try:
        return relate.connect(str(path), read_only=read_only)
    except relate.Error as error:
        if "locked" in str(error).lower():
            raise StoreError(
                "%s is in use by another program. Relate lets one program write a store, and a "
                "writer shuts out every reader. Close the other program (an agent or MCP server "
                "on this file, or a `ledger build` still running) and run this again." % paths.show(path))
        raise StoreError("cannot open %s (%s)" % (paths.show(path), error))


def rows(db, query: str, params: Optional[Dict[str, object]] = None) -> List[Dict[str, object]]:
    return db.execute(query, params or {}).fetchall()


def one(db, query: str, params: Optional[Dict[str, object]] = None):
    """The single value of a one-row, one-column answer."""
    row = db.execute(query, params or {}).fetchone()
    return None if row is None else next(iter(row.values()))


def write_batches(db, query: str, data: Sequence[Dict[str, object]], extra: Optional[Dict[str, object]] = None,
                  batch: int = BATCH) -> None:
    """Send rows in batches and checkpoint after each, so the store file stays small:
    the write-ahead log is recycled instead of growing with the whole load."""
    for start in range(0, len(data), batch):
        params: Dict[str, object] = {"rows": list(data[start:start + batch])}
        if extra:
            params.update(extra)
        db.execute(query, params)
        db.flush()


def create_schema(db) -> None:
    for label in LABELS:
        db.execute(
            "CREATE CONSTRAINT %s_key IF NOT EXISTS FOR (n:%s) REQUIRE n.key IS UNIQUE" % (label.lower(), label)
        )
    db.execute("CREATE INDEX airport_arpt_id IF NOT EXISTS FOR (a:Airport) ON (a.arpt_id)")
    db.execute("CREATE INDEX airport_icao_id IF NOT EXISTS FOR (a:Airport) ON (a.icao_id)")
    db.execute(
        "CREATE FULLTEXT INDEX airport_text IF NOT EXISTS "
        "FOR (a:Airport) ON EACH [a.facility_name, a.city, a.arpt_id]"
    )
    db.execute("CREATE FULLTEXT INDEX sponsor_text IF NOT EXISTS FOR (s:Sponsor) ON EACH [s.name]")
    db.flush()


def graph_type(links: Sequence[Dict[str, str]]) -> List[Dict[str, object]]:
    """Turn the allowed links of ontology/classes.yaml into elements of a Relate graph type.

    Relate 1.3.0 keeps one endpoint pair per link type ("duplicate identifying label" on a
    second one). So a link type with one pair is enforced at both ends. A type with several
    pairs is enforced at the end the pairs share (BECAUSE_OF always starts at a Finding;
    FROM_FILE always ends at a SourceFile), and `ledger check` verifies the other end.
    """
    by_type: Dict[str, List[Dict[str, str]]] = {}
    for link in links:
        by_type.setdefault(link["type"], []).append(link)
    elements = []
    for name in sorted(by_type):
        pairs = by_type[name]
        sources = sorted({pair["from"] for pair in pairs})
        targets = sorted({pair["to"] for pair in pairs})
        source = "(:%s)" % sources[0] if len(sources) == 1 else "()"
        target = "(:%s)" % targets[0] if len(targets) == 1 else "()"
        enforced = "both ends" if len(pairs) == 1 else (
            "the start" if len(sources) == 1 else "the end" if len(targets) == 1 else "neither end")
        elements.append({
            "type": name, "pairs": len(pairs), "enforced": enforced,
            "element": None if enforced == "neither end" else "%s-[:%s =>]->%s" % (source, name, target),
        })
    return elements


def apply_graph_type(db, links: Sequence[Dict[str, str]]) -> List[Dict[str, object]]:
    """Make the engine itself refuse a link between the wrong kinds of node.

    ADD is used, never SET: in Relate 1.3.0, SET replaces the graph type and drops the
    uniqueness constraints with it.
    """
    elements = graph_type(links)
    wanted = [element["element"] for element in elements if element["element"]]
    if wanted:
        db.execute("ALTER CURRENT GRAPH TYPE ADD { %s }" % ", ".join(wanted))
        db.flush()
    return elements


def current_graph_type(db) -> str:
    row = db.execute("SHOW CURRENT GRAPH TYPE").fetchone()
    return str(row["specification"]) if row else ""


CREATE_SOURCE_FILES = """
UNWIND $rows AS r
CREATE (:SourceFile {key: r.key, name: r.name, kind: r.kind, url: r.url, sha256: r.sha256,
                     bytes: r.bytes, fetched: r.fetched, licence: r.licence})
"""

CREATE_CYCLES = """
UNWIND $rows AS r
MATCH (f:SourceFile {key: r.file})
CREATE (c:DataCycle {key: r.key, name: r.name, effective: date(r.key), latest: r.latest,
                     airports: r.airports, runways: r.runways})
CREATE (c)-[:FROM_FILE]->(f)
"""

LINK_CYCLES = """
UNWIND $rows AS r
MATCH (a:DataCycle {key: r.earlier}), (b:DataCycle {key: r.later})
CREATE (a)-[:NEXT_CYCLE]->(b)
"""

CREATE_STATES = """
UNWIND $rows AS r
CREATE (:State {key: r.key, name: r.name, block_grant: r.block_grant, block_grant_source: r.block_grant_source})
"""

CREATE_AIRPORTS = """
UNWIND $rows AS r
CREATE (a:Airport {key: r.key, name: r.name, facility_name: r.facility_name, arpt_id: r.arpt_id,
                   icao_id: r.icao_id, site_no: r.site_no, site_type: r.site_type, city: r.city,
                   country: r.country, ownership: r.ownership, military: r.military, use: r.use,
                   public_use: r.public_use, status: r.status, nasp_code: r.nasp_code, npias: r.npias,
                   part139: r.part139, lat: r.lat, lon: r.lon, last_inspection: r.last_inspection,
                   first_cycle: r.first_cycle, last_cycle: r.last_cycle, current: r.current,
                   former_ids: r.former_ids})
"""

LINK_AIRPORT_STATE = """
UNWIND $rows AS r
MATCH (a:Airport {key: r.key}), (s:State {key: r.state})
CREATE (a)-[:IN_STATE]->(s)
"""

CREATE_RUNWAYS = """
UNWIND $rows AS r
MATCH (a:Airport {key: r.airport})
CREATE (a)-[:HAS_RUNWAY]->(:Runway {key: r.key, name: r.name, rwy_id: r.rwy_id, length_ft: r.length_ft,
                                    width_ft: r.width_ft, surface: r.surface, paved: r.paved,
                                    part_paved: r.part_paved, kind: r.kind, longest: r.longest, role: r.role,
                                    closed: r.closed, closed_remark: r.closed_remark,
                                    first_cycle: r.first_cycle, last_cycle: r.last_cycle, current: r.current})
"""

CREATE_SPONSORS = """
UNWIND $rows AS r
CREATE (:Sponsor {key: r.key, name: r.name, state: r.state, words: r.words, canon: r.canon})
"""

LINK_OWNS = """
UNWIND $rows AS r
MATCH (s:Sponsor {key: r.sponsor}), (a:Airport {key: r.airport})
CREATE (s)-[:OWNS]->(a)
"""

# The cycle of a reading is the IN_CYCLE link, and only that: there is no `cycle` property.
CREATE_READINGS = """
MATCH (c:DataCycle {key: $cycle})
UNWIND $rows AS r
MATCH (w:Runway {key: r.runway})
CREATE (w)-[:HAS_READING]->(d:ConditionReading {key: r.key, name: r.name, grade: r.grade,
                                                grade_rank: r.grade_rank, remark: r.remark,
                                                inspected: r.inspected})
CREATE (d)-[:IN_CYCLE]->(c)
"""

LINK_READINGS = """
UNWIND $rows AS r
MATCH (a:ConditionReading {key: r.earlier}), (b:ConditionReading {key: r.later})
CREATE (a)-[:NEXT]->(b)
"""

CREATE_FISCAL_YEARS = """
UNWIND $rows AS r
MATCH (f:SourceFile {key: r.file})
CREATE (y:FiscalYear {key: r.key, name: r.name, year: r.year, grants: r.grants, total_usd: r.total_usd})
CREATE (y)-[:FROM_FILE]->(f)
"""

# The fiscal year of a grant is the IN_YEAR link, and only that.
CREATE_GRANTS = """
UNWIND $rows AS r
MATCH (y:FiscalYear {year: r.fiscal_year})
CREATE (g:Grant {key: r.key, name: r.name, award_date: date(r.award_date), total_usd: r.total_usd,
                 summary: r.summary, loc_id: r.loc_id, worksite: r.worksite, city: r.city, state: r.state,
                 joined: r.joined, join_note: r.join_note, block_grant: r.block_grant,
                 entitlement_usd: r.entitlement_usd, discretionary_usd: r.discretionary_usd,
                 discretionary_noise_usd: r.discretionary_noise_usd, discretionary_map_usd: r.discretionary_map_usd,
                 supp_discretionary_usd: r.supp_discretionary_usd, cares_usd: r.cares_usd,
                 econ_recover_usd: r.econ_recover_usd, aig_usd: r.aig_usd, fct_usd: r.fct_usd,
                 fct2_usd: r.fct2_usd, afr_usd: r.afr_usd, atrm_usd: r.atrm_usd})
CREATE (g)-[:IN_YEAR]->(y)
"""

LINK_GRANT_AIRPORT = """
UNWIND $rows AS r
MATCH (g:Grant {key: r.key}), (a:Airport {key: r.airport})
CREATE (g)-[:FOR_AIRPORT]->(a)
"""

# A state block grant names its state and no airport. This is the only link it gets.
# Which airport or runway the money reached is asked at query time, never stored.
LINK_GRANT_STATE = """
UNWIND $rows AS r
MATCH (g:Grant {key: r.key}), (s:State {key: r.state})
CREATE (g)-[:FOR_STATE]->(s)
"""

LINK_RECEIVED = """
UNWIND $rows AS r
MATCH (s:Sponsor {key: r.sponsor_key}), (g:Grant {key: r.key})
CREATE (s)-[:RECEIVED]->(g)
"""

# `stems`: the verb stems a sentence of an award record uses for this FAA verb (ledger/vocab.py).
# Rule V1 compares them with the verb words of each sentence.
CREATE_WORK_TYPES = "UNWIND $rows AS r CREATE (:WorkType {key: r.key, name: r.name, stems: r.stems})"

# `kinds`: the kinds of sentence that describe this asset (surface, lighting, guidance, ...).
# Rule V1 compares them with the kinds of each sentence.
CREATE_ASSET_TYPES = """
UNWIND $rows AS r
CREATE (:AssetType {key: r.key, name: r.name, on_runway: r.on_runway, runway_surface: r.runway_surface,
                    kinds: r.kinds})
"""

CREATE_WORK_ITEMS = """
UNWIND $rows AS r
MATCH (g:Grant {key: r.grant}), (t:AssetType {key: r.asset})
CREATE (g)-[:HAS_ITEM]->(i:WorkItem {key: r.key, name: r.name, position: r.position})
CREATE (i)-[:ON_ASSET]->(t)
WITH i, r
UNWIND r.verbs AS verb
MATCH (w:WorkType {key: verb})
CREATE (i)-[:OF_TYPE]->(w)
"""

# MAY_FUND is the candidate set, straight from the FAA files: the grant names an airport and
# runway work, never the runway, so the work item points at every runway that airport has
# today. `candidates` is the size of the set. These links are never edited afterwards.
# Helipads, water lanes and balloon sites are not runways and are never candidates.
LINK_CANDIDATES = """
MATCH (g:Grant)-[:HAS_ITEM]->(i:WorkItem)-[:ON_ASSET]->(:AssetType {on_runway: true})
MATCH (g)-[:FOR_AIRPORT]->(a:Airport)
MATCH (a)-[:HAS_RUNWAY]->(w:Runway {current: true, kind: 'runway'})
WITH i, collect(w) AS candidates
FOREACH (w IN candidates | CREATE (i)-[:MAY_FUND {candidates: size(candidates)}]->(w))
"""

CREATE_AWARD_RECORDS = """
UNWIND $rows AS r
MATCH (g:Grant {key: r.grant}), (f:SourceFile {key: $file})
CREATE (g)-[:DESCRIBED_BY]->(a:AwardRecord {key: r.key, name: r.key, fain: r.fain, url: r.url,
                                             listing: r.listing, recipient: r.recipient, start: r.start,
                                             modified: r.modified, description: r.description,
                                             phases: r.phases, pays_for: r.pays_for, fetched: r.fetched})
CREATE (a)-[:FROM_FILE]->(f)
"""

# One Mention per sentence that names a runway by number. It holds the sentence as written and
# what was read out of it: the designators, the verb words, the kinds of runway asset its
# words point to, the surface words, the feet. No Mention is tied to a work item here.
CREATE_MENTIONS = """
UNWIND $rows AS r
MATCH (a:AwardRecord {key: r.record})
CREATE (a)-[:HAS_MENTION]->(:Mention {key: r.key, name: r.name, position: r.position, quote: r.quote,
                                      designators: r.designators, unmatched: r.unmatched,
                                      verbs: r.verbs, kinds: r.kinds, surfaces: r.surfaces,
                                      feet: r.feet, phase: r.phase})
"""

# The runway of the grant's airport whose number the sentence writes: '8/26' is 08/26. A
# look-up on the numbers (ledger/mentions.py, match_runway), kept with the text as written.
LINK_NAMES = """
UNWIND $rows AS r
MATCH (m:Mention {key: r.mention}), (w:Runway {key: r.runway})
CREATE (m)-[:NAMES {as_written: r.as_written}]->(w)
"""

# A state block grant names no airport in the FAA file. Its award record sometimes does:
# "THIS GRANT INCLUDES FUNDING FOR DALTON MUNICIPAL AIRPORT (DNN)". That is a statement of the
# second source, so the link starts at the AwardRecord, not at the Grant.
LINK_NAMED_AIRPORT = """
UNWIND $rows AS r
MATCH (a:AwardRecord {key: r.record}), (p:Airport {key: r.airport})
CREATE (a)-[:NAMES_AIRPORT {as_written: r.as_written}]->(p)
"""
