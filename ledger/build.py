"""`ledger build`: fetch the FAA files and write the graph into one Relate store file."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from ledger import grants as grant_files
from ledger import graph, nasr, ontology, paths, sources, vocab


class BuildError(Exception):
    """The build cannot go on. The message is written for a person."""


def merge_cycles(cycles: Sequence[Dict[str, object]]) -> Dict[str, object]:
    """Fold the cycles, oldest first, into one register.

    An airport or runway keeps the facts of the latest cycle it appears in, plus the first
    and last cycle it was listed. Each runway gets one reading per cycle it is listed in.
    """
    latest = cycles[-1]["cycle"]
    airports: Dict[str, Dict[str, object]] = {}
    runways: Dict[str, Dict[str, object]] = {}
    readings: Dict[str, List[Dict[str, object]]] = {}
    chains: Dict[str, List[str]] = {}
    for loaded in cycles:
        cycle = loaded["cycle"]
        for airport in loaded["airports"]:
            earlier = airports.get(airport["key"])
            row = dict(airport)
            row["first_cycle"] = earlier["first_cycle"] if earlier else cycle
            row["last_cycle"] = cycle
            row["ids"] = list(earlier["ids"]) if earlier else []
            if airport["arpt_id"] not in row["ids"]:
                row["ids"].append(airport["arpt_id"])
            airports[airport["key"]] = row
        readings[cycle] = []
        for runway in loaded["runways"]:
            earlier = runways.get(runway["key"])
            row = dict(runway)
            row["first_cycle"] = earlier["first_cycle"] if earlier else cycle
            row["last_cycle"] = cycle
            runways[runway["key"]] = row
            key = nasr.reading_key(runway["key"], cycle)
            readings[cycle].append({
                "key": key,
                "runway": runway["key"],
                "name": "%s %s" % (runway["grade"] or "NOT REPORTED", cycle),
                "grade": runway["grade"],
                "grade_rank": runway["grade_rank"],
            })
            chains.setdefault(runway["key"], []).append(key)
    for row in airports.values():
        row["current"] = row["last_cycle"] == latest
        former = [code for code in row["ids"] if code != row["arpt_id"]]
        row["former_ids"] = former or None
    for row in runways.values():
        row["current"] = row["last_cycle"] == latest
        # The name uses the airport code of the latest cycle, also for a runway that is gone.
        row["name"] = "%s %s" % (airports[row["airport"]]["arpt_id"], row["rwy_id"])
    next_links = [
        {"earlier": chain[index], "later": chain[index + 1]}
        for chain in chains.values()
        for index in range(len(chain) - 1)
    ]
    return {"latest": latest, "airports": airports, "runways": runways, "readings": readings, "next": next_links}


def airport_codes(airports: Dict[str, Dict[str, object]]) -> Dict[str, Dict[str, str]]:
    """Location code -> airport key. A code of the latest cycle wins over an earlier code."""
    codes: Dict[str, Dict[str, str]] = {}
    for row in airports.values():
        if row["current"]:
            codes[row["arpt_id"]] = {"airport": row["key"], "how": "joined by the current airport code"}
    for row in airports.values():
        for code in row["ids"]:
            codes.setdefault(code, {"airport": row["key"], "how": "joined by an earlier airport code"})
    return codes


def build(
    store: Path,
    raw_dir: Path,
    cycles: Sequence[str],
    years: Sequence[int],
    classes_path: Path,
    rules_path: Path,
    offline: bool = False,
    say: Callable[[str], None] = print,
) -> Dict[str, object]:
    started = time.time()
    classes, links = ontology.load_classes(classes_path)
    rules = ontology.load_rules(rules_path)
    problems: List[str] = []

    say("Sources")
    loaded = []
    cycle_urls = {}
    for cycle in cycles:
        try:
            path, how = sources.fetch_cycle(cycle, raw_dir, offline=offline)
            data = nasr.read_cycle(path)
        except (sources.SourceError, nasr.NasrError) as error:
            problems.append("cycle %s not loaded: %s" % (cycle, error))
            say("  cycle %s  NOT LOADED: %s" % (cycle, error))
            continue
        if data["cycle"] != cycle:
            problems.append("file for cycle %s carries effective date %s; loaded under that date" % (cycle, data["cycle"]))
        cycle_urls[data["cycle"]] = sources.cycle_url(cycle)
        loaded.append(data)
        say("  cycle %s  %d airports, %d runways  (%s)" % (data["cycle"], len(data["airports"]), len(data["runways"]), how))
    if not loaded:
        raise BuildError("no airport data cycle could be loaded, so there is nothing to build")
    loaded.sort(key=lambda data: data["cycle"])

    grants: List[Dict[str, object]] = []
    for year in years:
        try:
            path, how = sources.fetch_grants(year, raw_dir, offline=offline)
            rows = grant_files.read_grants(path, year)
        except (sources.SourceError, grant_files.GrantError) as error:
            problems.append("grants of fiscal year %d not loaded: %s" % (year, error))
            say("  grants FY%d  NOT LOADED: %s" % (year, error))
            continue
        grants.extend(rows)
        say("  grants FY%d  %d grants  (%s)" % (year, len(rows), how))

    register = merge_cycles(loaded)
    latest = register["latest"]
    airports = register["airports"]
    runways = register["runways"]
    codes = airport_codes(airports)

    store = Path(store)
    store.parent.mkdir(parents=True, exist_ok=True)
    building = store.with_name(store.stem + ".building.rl")
    if building.exists():
        building.unlink()

    say("Graph")
    db = graph.open_store(building)
    try:
        graph.create_schema(db)

        cycle_keys = [data["cycle"] for data in loaded]
        graph.write_batches(db, graph.CREATE_CYCLES, [
            {
                "key": data["cycle"], "name": "Cycle %s" % data["cycle"], "latest": data["cycle"] == latest,
                "source_url": cycle_urls[data["cycle"]], "airports": len(data["airports"]),
                "runways": len(data["runways"]),
            }
            for data in loaded
        ])
        graph.write_batches(db, graph.LINK_CYCLES, [
            {"earlier": cycle_keys[index], "later": cycle_keys[index + 1]} for index in range(len(cycle_keys) - 1)
        ])

        states = {}
        for row in airports.values():
            if row["state"]:
                states[row["state"]] = row["state_name"] or row["state"]
        graph.write_batches(db, graph.CREATE_STATES, [{"key": key, "name": states[key]} for key in sorted(states)])

        airport_rows = [airports[key] for key in sorted(airports)]
        graph.write_batches(db, graph.CREATE_AIRPORTS, airport_rows)
        graph.write_batches(db, graph.LINK_AIRPORT_STATE, [row for row in airport_rows if row["state"]])
        graph.write_batches(db, graph.CREATE_RUNWAYS, [runways[key] for key in sorted(runways)])
        say("  %d airports, %d runways" % (len(airports), len(runways)))

        sponsors: Dict[str, Dict[str, object]] = {}
        owns = []
        for row in airport_rows:
            if row["owner"]:
                key = grant_files.sponsor_key(row["owner"], row["state"])
                sponsors.setdefault(key, {"key": key, "name": row["owner"], "state": row["state"]})
                owns.append({"sponsor": key, "airport": row["key"]})
        for grant in grants:
            if grant["sponsor_key"]:
                sponsors.setdefault(
                    grant["sponsor_key"],
                    {"key": grant["sponsor_key"], "name": grant["sponsor"], "state": grant["state"] or None},
                )
        graph.write_batches(db, graph.CREATE_SPONSORS, [sponsors[key] for key in sorted(sponsors)])
        graph.write_batches(db, graph.LINK_OWNS, owns)
        say("  %d sponsors, %d own an airport on the FAA record" % (len(sponsors), len({row["sponsor"] for row in owns})))

        for cycle in cycle_keys:
            graph.write_batches(db, graph.CREATE_READINGS, register["readings"][cycle], {"cycle": cycle})
        graph.write_batches(db, graph.LINK_READINGS, register["next"])
        say("  %d condition readings in %d cycles" % (sum(len(rows) for rows in register["readings"].values()), len(cycle_keys)))

        grant_rows = []
        grant_airports = []
        for grant in grants:
            hit = codes.get(grant["loc_id"])
            row = dict(grant)
            row.pop("items")
            row["joined"] = hit is not None
            row["join_note"] = hit["how"] if hit else grant_files.loc_id_note(grant["loc_id"])
            grant_rows.append(row)
            if hit:
                grant_airports.append({"key": grant["key"], "airport": hit["airport"]})
        graph.write_batches(db, graph.CREATE_GRANTS, grant_rows)
        graph.write_batches(db, graph.LINK_GRANT_AIRPORT, grant_airports)
        graph.write_batches(db, graph.LINK_RECEIVED, [row for row in grant_rows if row["sponsor_key"]])

        items = [dict(item, grant=grant["key"]) for grant in grants for item in grant["items"]]
        verbs = sorted({verb for item in items for verb in item["verbs"]})
        assets = sorted({item["asset"] for item in items})
        graph.write_batches(db, graph.CREATE_WORK_TYPES, [{"key": verb, "name": verb} for verb in verbs])
        graph.write_batches(db, graph.CREATE_ASSET_TYPES, [
            dict(vocab.asset_flags(asset), key=asset, name=asset) for asset in assets
        ])
        graph.write_batches(db, graph.CREATE_WORK_ITEMS, items)
        db.execute(graph.LINK_FUNDING)
        db.flush()
        say("  %d grants, %d joined to an airport, %d work items" % (len(grant_rows), len(grant_airports), len(items)))

        ontology.sync(db, classes, links, rules)
        say("  %d classes, %d rules" % (len(classes), len(rules)))
        db.flush()
    finally:
        db.close()

    os.replace(building, store)
    seconds = time.time() - started
    megabytes = store.stat().st_size / 1e6
    say("Wrote %s (%.1f MB) in %.0f s" % (paths.show(store), megabytes, seconds))
    if problems:
        say("Not loaded or odd:")
        for problem in problems:
            say("  " + problem)
    return {"store": str(store), "megabytes": megabytes, "seconds": seconds, "latest": latest,
            "cycles": cycle_keys, "problems": problems}
