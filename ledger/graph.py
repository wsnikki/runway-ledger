"""The Relate store: how it is opened, its schema, and the Cypher that loads it."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Sequence

import relate

from ledger import paths

# Every kind of node carries a unique `key` and a readable `name`.
LABELS = (
    "Airport", "Runway", "ConditionReading", "DataCycle", "State", "Sponsor", "Grant",
    "WorkItem", "WorkType", "AssetType", "Class", "Rule", "Finding",
)

BATCH = 10000


class StoreError(Exception):
    """The store is missing or cannot be opened. The message is written for a person."""


def open_store(path: Path, read_only: bool = False):
    path = Path(path)
    if read_only and not path.exists():
        raise StoreError("%s does not exist yet. Run: ledger build" % paths.show(path))
    try:
        return relate.connect(str(path), read_only=read_only)
    except relate.Error as error:
        raise StoreError("cannot open %s (%s)" % (paths.show(path), error))


def rows(db, query: str, params: Optional[Dict[str, object]] = None) -> List[Dict[str, object]]:
    return db.execute(query, params or {}).fetchall()


def one(db, query: str, params: Optional[Dict[str, object]] = None):
    """The single value of a one-row, one-column answer."""
    row = db.execute(query, params or {}).fetchone()
    return None if row is None else next(iter(row.values()))


def write_batches(db, query: str, data: Sequence[Dict[str, object]], extra: Optional[Dict[str, object]] = None) -> None:
    """Send rows in batches and checkpoint after each, so the store file stays small:
    the write-ahead log is recycled instead of growing with the whole load."""
    for start in range(0, len(data), BATCH):
        params: Dict[str, object] = {"rows": list(data[start:start + BATCH])}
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
    db.flush()


CREATE_CYCLES = """
UNWIND $rows AS r
CREATE (c:DataCycle {key: r.key, name: r.name, effective: date(r.key), latest: r.latest,
                     source_url: r.source_url, airports: r.airports, runways: r.runways})
"""

LINK_CYCLES = """
UNWIND $rows AS r
MATCH (a:DataCycle {key: r.earlier}), (b:DataCycle {key: r.later})
CREATE (a)-[:NEXT]->(b)
"""

CREATE_STATES = "UNWIND $rows AS r CREATE (:State {key: r.key, name: r.name})"

CREATE_AIRPORTS = """
UNWIND $rows AS r
CREATE (a:Airport {key: r.key, name: r.name, facility_name: r.facility_name, arpt_id: r.arpt_id,
                   icao_id: r.icao_id, site_no: r.site_no, site_type: r.site_type, city: r.city,
                   state: r.state, country: r.country, ownership: r.ownership, use: r.use,
                   public_use: r.public_use, status: r.status, lat: r.lat, lon: r.lon,
                   last_inspection: r.last_inspection, first_cycle: r.first_cycle,
                   last_cycle: r.last_cycle, current: r.current, former_ids: r.former_ids})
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
                                    width_ft: r.width_ft, surface: r.surface, paved: r.paved, kind: r.kind,
                                    first_cycle: r.first_cycle, last_cycle: r.last_cycle, current: r.current})
"""

CREATE_SPONSORS = "UNWIND $rows AS r CREATE (:Sponsor {key: r.key, name: r.name, state: r.state})"

LINK_OWNS = """
UNWIND $rows AS r
MATCH (s:Sponsor {key: r.sponsor}), (a:Airport {key: r.airport})
CREATE (s)-[:OWNS]->(a)
"""

CREATE_READINGS = """
MATCH (c:DataCycle {key: $cycle})
UNWIND $rows AS r
MATCH (w:Runway {key: r.runway})
CREATE (w)-[:HAS_READING]->(d:ConditionReading {key: r.key, name: r.name, grade: r.grade,
                                                grade_rank: r.grade_rank, cycle: $cycle})
CREATE (d)-[:IN_CYCLE]->(c)
"""

LINK_READINGS = """
UNWIND $rows AS r
MATCH (a:ConditionReading {key: r.earlier}), (b:ConditionReading {key: r.later})
CREATE (a)-[:NEXT]->(b)
"""

CREATE_GRANTS = """
UNWIND $rows AS r
CREATE (g:Grant {key: r.key, name: r.name, fiscal_year: r.fiscal_year, award_date: date(r.award_date),
                 total_usd: r.total_usd, summary: r.summary, loc_id: r.loc_id, worksite: r.worksite,
                 city: r.city, state: r.state, joined: r.joined, join_note: r.join_note})
"""

LINK_GRANT_AIRPORT = """
UNWIND $rows AS r
MATCH (g:Grant {key: r.key}), (a:Airport {key: r.airport})
CREATE (g)-[:FOR_AIRPORT]->(a)
"""

LINK_RECEIVED = """
UNWIND $rows AS r
MATCH (s:Sponsor {key: r.sponsor_key}), (g:Grant {key: r.key})
CREATE (s)-[:RECEIVED]->(g)
"""

CREATE_WORK_TYPES = "UNWIND $rows AS r CREATE (:WorkType {key: r.key, name: r.name})"

CREATE_ASSET_TYPES = """
UNWIND $rows AS r
CREATE (:AssetType {key: r.key, name: r.name, on_runway: r.on_runway, runway_surface: r.runway_surface})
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

# The link from money to a runway. A grant never names a runway, so:
#   the airport has exactly one runway today  -> FUNDS     (certain)
#   the airport has several runways today     -> MAY_FUND  (a candidate, one link per runway)
# Helipads, water lanes and balloon sites are not runways and are never candidates.
LINK_FUNDING = """
MATCH (g:Grant)-[:HAS_ITEM]->(i:WorkItem)-[:ON_ASSET]->(:AssetType {on_runway: true})
MATCH (g)-[:FOR_AIRPORT]->(a:Airport)
MATCH (a)-[:HAS_RUNWAY]->(w:Runway {current: true, kind: 'runway'})
WITH i, collect(w) AS candidates
FOREACH (w IN CASE WHEN size(candidates) = 1 THEN candidates ELSE [] END |
  CREATE (i)-[:FUNDS]->(w))
FOREACH (w IN CASE WHEN size(candidates) > 1 THEN candidates ELSE [] END |
  CREATE (i)-[:MAY_FUND {candidates: size(candidates)}]->(w))
"""
