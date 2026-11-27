"""One check on the real store that ships in the repository.

For the FAA cycle of 26 Nov 2026 the project plan measured, straight from APT_RWY.csv and
APT_BASE.csv: 23,215 runways, 7,480 of them at public-use facilities, 375 of those graded
POOR or FAILED. The graph must give the same three numbers.
"""

from __future__ import annotations

import pytest

from ledger import graph, paths

COUNTS = """
MATCH (:DataCycle {key: '2026-11-26'})<-[:IN_CYCLE]-(d:ConditionReading)<-[:HAS_READING]-(w:Runway)<-[:HAS_RUNWAY]-(a:Airport)
RETURN count(w) AS runways,
       count(CASE WHEN a.public_use THEN 1 END) AS public_use,
       count(CASE WHEN a.public_use AND d.grade IN ['POOR', 'FAILED'] THEN 1 END) AS poor_or_failed
"""


@pytest.fixture()
def real_store():
    if not paths.STORE.exists():
        pytest.skip("runway-ledger.rl is not here; run `ledger build` first")
    db = graph.open_store(paths.STORE, read_only=True)
    if graph.one(db, "MATCH (c:DataCycle {key: '2026-11-26'}) RETURN count(c) AS n") == 0:
        db.close()
        pytest.skip("the store does not hold the cycle of 2026-11-26")
    yield db
    db.close()


def test_the_three_numbers_of_the_26_nov_2026_cycle(real_store):
    row = real_store.execute(COUNTS).fetchone()
    assert dict(row) == {"runways": 23215, "public_use": 7480, "poor_or_failed": 375}


def test_every_runway_has_exactly_one_reading_per_cycle(real_store):
    doubled = graph.one(
        real_store,
        "MATCH (w:Runway)-[:HAS_READING]->(d:ConditionReading) "
        "WITH w, d.cycle AS cycle, count(*) AS n WHERE n > 1 RETURN count(*) AS doubled",
    )
    assert doubled == 0


def test_funding_links_never_mix_on_one_work_item(real_store):
    both = graph.one(
        real_store,
        "MATCH (i:WorkItem) WHERE EXISTS { (i)-[:FUNDS]->() } AND EXISTS { (i)-[:MAY_FUND]->() } RETURN count(i) AS n",
    )
    assert both == 0
