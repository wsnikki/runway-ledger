"""`ledger stats`: the numbers of the store, read back from the graph."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict

from ledger import graph, paths

HEADLINE = """
MATCH (c:DataCycle {latest: true})<-[:IN_CYCLE]-(d:ConditionReading)<-[:HAS_READING]-(w:Runway)<-[:HAS_RUNWAY]-(a:Airport)
RETURN c.key AS cycle,
       count(w) AS runways,
       count(CASE WHEN a.public_use THEN 1 END) AS public_use,
       count(CASE WHEN a.public_use AND d.grade IS NOT NULL THEN 1 END) AS public_use_graded,
       count(CASE WHEN a.public_use AND d.grade IN ['POOR', 'FAILED'] THEN 1 END) AS public_use_poor_or_failed,
       count(CASE WHEN a.public_use AND d.grade IN ['POOR', 'FAILED'] AND w.kind = 'runway' AND w.paved THEN 1 END) AS of_those_paved_runways
"""

FUNDING = """
MATCH (i:WorkItem)-[:ON_ASSET]->(t:AssetType {on_runway: true})
OPTIONAL MATCH (g:Grant)-[:HAS_ITEM]->(i) WHERE g.joined
WITH i, t, g, COUNT { (i)-[:FUNDS]->() } AS sure, COUNT { (i)-[:MAY_FUND]->() } AS maybe
RETURN count(i) AS runway_work_items,
       count(CASE WHEN t.runway_surface THEN 1 END) AS on_the_surface,
       count(CASE WHEN sure > 0 THEN 1 END) AS funds_one_runway_for_certain,
       count(CASE WHEN maybe > 0 THEN 1 END) AS may_fund_one_of_several,
       count(CASE WHEN g IS NULL THEN 1 END) AS grant_not_joined_to_an_airport,
       count(CASE WHEN g IS NOT NULL AND sure = 0 AND maybe = 0 THEN 1 END) AS airport_has_no_runway_today
"""


def stats(store: Path, say: Callable[[str], None] = print) -> Dict[str, object]:
    db = graph.open_store(store, read_only=True)
    try:
        nodes = graph.rows(db, "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY label")
        links = graph.rows(db, "MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS n ORDER BY type")
        cycles = graph.rows(db, "MATCH (c:DataCycle) RETURN c.key AS cycle, c.airports AS airports, c.runways AS runways ORDER BY cycle")
        headline = db.execute(HEADLINE).fetchone()
        grants = graph.rows(
            db,
            "MATCH (g:Grant) RETURN g.fiscal_year AS year, count(*) AS grants, "
            "count(CASE WHEN g.joined THEN 1 END) AS joined, "
            "count(CASE WHEN g.join_note = 'joined by an earlier airport code' THEN 1 END) AS by_earlier_code, "
            "sum(g.total_usd) AS usd ORDER BY year",
        )
        notes = graph.rows(
            db,
            "MATCH (g:Grant) WHERE NOT g.joined RETURN g.join_note AS why, count(*) AS grants ORDER BY grants DESC",
        )
        items = db.execute(
            "MATCH (i:WorkItem) RETURN count(i) AS items, "
            "count(CASE WHEN NOT EXISTS { (i)-[:OF_TYPE]->(:WorkType {key: 'Not stated'}) } THEN 1 END) AS with_a_verb"
        ).fetchone()
        funding = db.execute(FUNDING).fetchone()
        findings = graph.rows(
            db,
            "MATCH (r:Rule) RETURN r.key AS rule, r.slug AS name, COUNT { (r)<-[:BREAKS]-(:Finding) } AS findings ORDER BY rule",
        )
    finally:
        db.close()

    megabytes = Path(store).stat().st_size / 1e6
    say("Store %s, %.1f MB" % (paths.show(store), megabytes))
    say("Nodes: %d" % sum(row["n"] for row in nodes))
    for row in nodes:
        say("  %-18s %8d" % (row["label"], row["n"]))
    say("Links: %d" % sum(row["n"] for row in links))
    for row in links:
        say("  %-18s %8d" % (row["type"], row["n"]))
    say("Data cycles")
    for row in cycles:
        say("  %s  %6d airports  %6d runways" % (row["cycle"], row["airports"], row["runways"]))
    if headline:
        say("Latest cycle %s" % headline["cycle"])
        say("  %6d runways listed (the FAA file counts helipads and water lanes as runways)" % headline["runways"])
        say("  %6d at public-use facilities" % headline["public_use"])
        say("  %6d of those carry a grade" % headline["public_use_graded"])
        say("  %6d of those are last reported POOR or FAILED" % headline["public_use_poor_or_failed"])
        say("  %6d of those are paved runways (the ones rules R1 and R2 look at)" % headline["of_those_paved_runways"])
    say("Grants")
    for row in grants:
        say("  FY%d  %5d grants  %5d joined to an airport (%d by an earlier code)  $%s" % (
            row["year"], row["grants"], row["joined"], row["by_earlier_code"], format(row["usd"] or 0, ",d")))
    for row in notes:
        say("  not joined: %5d  %s" % (row["grants"], row["why"]))
    if items and items["items"]:
        say("  %d work items, %d (%.1f%%) start with a known verb" % (
            items["items"], items["with_a_verb"], 100.0 * items["with_a_verb"] / items["items"]))
    if funding:
        say("Money to runways. A grant never names a runway.")
        say("  %5d work items name a runway asset, %d of them the runway surface" % (funding["runway_work_items"], funding["on_the_surface"]))
        say("  %5d FUNDS: the airport has exactly one runway, so the link is certain" % funding["funds_one_runway_for_certain"])
        say("  %5d MAY_FUND: the airport has several runways, so each is only a candidate" % funding["may_fund_one_of_several"])
        say("  %5d no link: the grant is not joined to an airport" % funding["grant_not_joined_to_an_airport"])
        say("  %5d no link: the airport has no runway in the latest cycle" % funding["airport_has_no_runway_today"])
    say("Findings (run `ledger check` to refresh)")
    for row in findings:
        say("  %-3s %-22s %6d" % (row["rule"], row["name"], row["findings"]))
    return {"nodes": nodes, "links": links, "headline": dict(headline) if headline else None,
            "grants": grants, "funding": dict(funding) if funding else None, "megabytes": megabytes}
