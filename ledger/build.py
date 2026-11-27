"""`ledger build`: fetch the sources and write the graph into one Relate store file.

This is the only command that writes the store. It loads what the sources say, then asks the
graph to derive its own verdicts and findings (ledger/derive.py).
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from ledger import awards, derive, graph, mentions, nasr, ontology, paths, sources, vocab
from ledger import grants as grant_files

FAA_LICENCE = "Published by the US Federal Aviation Administration. No licence is stated for the file."

# A block grant record can say which airport a part of the money is for:
# "THIS GRANT INCLUDES DISCRETIONARY FUNDING FOR DALTON MUNICIPAL AIRPORT (DNN), LOCATED IN ..."
_NAMED_AIRPORT = re.compile(r"[(\[]([A-Z0-9]{3,4})[)\]]")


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
        inspected = {}
        for airport in loaded["airports"]:
            earlier = airports.get(airport["key"])
            row = dict(airport)
            row["first_cycle"] = earlier["first_cycle"] if earlier else cycle
            row["last_cycle"] = cycle
            row["ids"] = list(earlier["ids"]) if earlier else []
            if airport["arpt_id"] not in row["ids"]:
                row["ids"].append(airport["arpt_id"])
            airports[airport["key"]] = row
            inspected[airport["key"]] = airport["last_inspection"]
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
                # The inspector's own words on the grade, as the FAA file of this cycle carries them.
                "remark": runway["remark"],
                # The date the FAA record gives for the last inspection of the airport, in this cycle.
                # A grade that changes while this date stays the same is not a new observation.
                "inspected": inspected.get(runway["airport"]),
            })
            chains.setdefault(runway["key"], []).append(key)
    for row in airports.values():
        row["current"] = row["last_cycle"] == latest
        former = [code for code in row["ids"] if code != row["arpt_id"]]
        row["former_ids"] = former or None
    listed: Dict[str, List[Dict[str, object]]] = {}
    for row in runways.values():
        row["current"] = row["last_cycle"] == latest
        # The name uses the airport code of the latest cycle, also for a runway that is gone.
        row["name"] = "%s %s" % (airports[row["airport"]]["arpt_id"], row["rwy_id"])
        row["longest"] = False
        row["role"] = None
        if row["current"] and row["kind"] == "runway":
            listed.setdefault(row["airport"], []).append(row)
    # The FAA funds one runway of an airport as a rule, and a second one only when it is
    # justified. The files do not say which is which, so the longest runway is labelled.
    for rows in listed.values():
        longest = max(row["length_ft"] or 0 for row in rows)
        for row in rows:
            row["longest"] = (row["length_ft"] or 0) == longest
            if len(rows) == 1:
                row["role"] = "the only runway"
            elif row["longest"]:
                row["role"] = "the main runway (the longest)"
            else:
                row["role"] = "not the main runway"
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


def named_airport(parsed: Dict[str, object], state: str, codes: Dict[str, Dict[str, str]],
                  airports: Dict[str, Dict[str, object]]) -> Optional[Dict[str, str]]:
    """The one airport a block grant record names by its code, or None.

    Only a sentence on what the grant includes counts, the code must be an airport of the
    grant's own state, and the record must name exactly one such airport."""
    found: Dict[str, str] = {}
    for sentence in parsed["sentences"]:
        if not re.search(r"\bINCLUDES?\b.*\bFUND", sentence["text"]):
            continue
        for code in _NAMED_AIRPORT.findall(sentence["text"]):
            hit = codes.get(code)
            if hit and airports[hit["airport"]]["state"] == state:
                found[hit["airport"]] = code
    if len(found) != 1:
        return None
    airport, code = next(iter(found.items()))
    return {"airport": airport, "as_written": code}


def read_awards(grants: Sequence[Dict[str, object]], records: Dict[str, Dict[str, object]],
                grant_airport: Dict[str, str], codes: Dict[str, Dict[str, str]],
                airports: Dict[str, Dict[str, object]], runways: Dict[str, Dict[str, object]]) -> Dict[str, object]:
    """Turn the award records into rows: AwardRecord, Mention, NAMES, EVIDENCED_BY.

    Only what the text says is written. A designator is matched to a runway of the airport
    the grant is for: first to the runways listed today, then to runways listed in an earlier
    cycle. One that matches neither stays on the Mention as `unmatched`.

    A state block grant has no airport in the FAA file. When its record names exactly one
    airport by code, the designators are matched at that airport, and the basis of every match
    is 'grant text': the airport itself comes from the text.
    """
    by_airport: Dict[str, Dict[str, List[str]]] = {}
    for row in runways.values():
        if row["kind"] == "runway":
            lists = by_airport.setdefault(row["airport"], {"current": [], "former": []})
            lists["current" if row["current"] else "former"].append(row["rwy_id"])
    out: Dict[str, object] = {"records": [], "mentions": [], "names": [], "evidence": [], "named_airports": [],
                              "asked": 0, "found": 0}
    for grant in grants:
        runway_items = [item for item in grant["items"] if vocab.asset_flags(item["asset"])["on_runway"]]
        if not runway_items and not grant["block_grant"]:
            continue
        out["asked"] += 1
        record = records.get(awards.fain(grant["key"]))
        if not record or not record.get("id"):
            continue
        out["found"] += 1
        parsed = mentions.read_record(record["description"])
        airport = grant_airport.get(grant["key"])
        named = None
        if airport is None and grant["block_grant"]:
            named = named_airport(parsed, grant["state"], codes, airports)
            if named:
                airport = named["airport"]
                out["named_airports"].append({"record": record["id"], "airport": airport, "as_written": named["as_written"]})
        out["records"].append({
            "grant": grant["key"], "key": record["id"], "fain": record["fain"], "url": awards.record_url(record["id"]),
            "listing": record.get("listing"), "recipient": record.get("recipient"), "start": record.get("start"),
            "modified": record.get("modified"), "description": record["description"],
            "phases": parsed["phases"] or None, "design_only": parsed["design_only"], "fetched": record.get("fetched"),
        })
        lists = by_airport.get(airport, {"current": [], "former": []}) if airport else None
        keys = {}
        for sentence in parsed["sentences"]:
            if not sentence["designators"]:
                continue
            key = "%s#%d" % (record["id"], sentence["position"])
            keys[sentence["position"]] = key
            unmatched = []
            linked = set()
            if lists is not None:
                for written in sentence["designators"]:
                    hit = mentions.match_runway(written, lists["current"]) or mentions.match_runway(written, lists["former"])
                    if hit is None:
                        unmatched.append(written)
                    elif hit not in linked:
                        linked.add(hit)
                        out["names"].append({"mention": key, "runway": nasr.runway_key(airport, hit), "as_written": written})
            phase = sentence["text"] if sentence["is_phase"] else (parsed["phases"][0] if len(parsed["phases"]) == 1 else None)
            out["mentions"].append({
                "record": record["id"], "key": key, "position": sentence["position"],
                "name": "Runway %s" % ", ".join(sentence["designators"]),
                "quote": sentence["text"], "kind": sentence["kind"], "designators": sentence["designators"],
                "unmatched": unmatched or None, "feet": sentence["feet"], "phase": phase,
            })
        for item in runway_items:
            for match in mentions.evidence_for(item["asset"], item["verbs"], parsed["sentences"]):
                basis = mentions.GRANT_TEXT if grant["block_grant"] else match["basis"]
                out["evidence"].append({"item": item["key"], "mention": keys[match["position"]], "basis": basis})
    return out


def source_file_row(path: Path, kind: str, url: str, licence: str) -> Dict[str, object]:
    row = {"key": Path(path).name, "name": Path(path).name, "kind": kind, "url": url, "licence": licence}
    row.update(sources.file_facts(path))
    return row


def load(db, loaded: Sequence[Dict[str, object]], grants: Sequence[Dict[str, object]],
         records: Dict[str, Dict[str, object]], files: Dict[str, Dict[str, object]],
         block_states: Dict[str, object], classes, links, rules,
         say: Callable[[str], None] = print) -> Dict[str, object]:
    """Write everything into an open, empty store, then derive the verdicts and findings."""
    register = merge_cycles(loaded)
    latest = register["latest"]
    airports = register["airports"]
    runways = register["runways"]
    codes = airport_codes(airports)

    graph.create_schema(db)
    # The graph type goes in before any data, so every link of the load itself is checked.
    enforced = graph.apply_graph_type(db, links)

    graph.write_batches(db, graph.CREATE_SOURCE_FILES, [files[key] for key in sorted(files)])
    cycle_keys = [data["cycle"] for data in loaded]
    graph.write_batches(db, graph.CREATE_CYCLES, [
        {"key": data["cycle"], "name": "Cycle %s" % data["cycle"], "latest": data["cycle"] == latest,
         "airports": len(data["airports"]), "runways": len(data["runways"]), "file": data["file"]}
        for data in loaded
    ])
    graph.write_batches(db, graph.LINK_CYCLES, [
        {"earlier": cycle_keys[index], "later": cycle_keys[index + 1]} for index in range(len(cycle_keys) - 1)
    ])

    states: Dict[str, str] = {}
    for row in airports.values():
        if row["state"]:
            states[row["state"]] = row["state_name"] or row["state"]
    block = set(block_states["states"])
    graph.write_batches(db, graph.CREATE_STATES, [
        {"key": key, "name": states[key], "block_grant": key in block,
         "block_grant_source": block_states["source"] if key in block else None}
        for key in sorted(states)
    ])

    airport_rows = [airports[key] for key in sorted(airports)]
    graph.write_batches(db, graph.CREATE_AIRPORTS, airport_rows)
    graph.write_batches(db, graph.LINK_AIRPORT_STATE, [row for row in airport_rows if row["state"]])
    graph.write_batches(db, graph.CREATE_RUNWAYS, [runways[key] for key in sorted(runways)])
    say("  %d airports, %d runways" % (len(airports), len(runways)))

    def sponsor_row(name: str, state: Optional[str]) -> Dict[str, object]:
        words = grant_files.distinctive_words(name, state, states.get(state or ""))
        return {"key": grant_files.sponsor_key(name, state), "name": name, "state": state or None,
                "words": words, "canon": "%s|%s" % (" ".join(words), state or "")}

    sponsors: Dict[str, Dict[str, object]] = {}
    owns = []
    for row in airport_rows:
        if row["owner"]:
            sponsor = sponsor_row(row["owner"], row["state"])
            sponsors.setdefault(sponsor["key"], sponsor)
            owns.append({"sponsor": sponsor["key"], "airport": row["key"]})
    for grant in grants:
        if grant["sponsor_key"]:
            sponsors.setdefault(grant["sponsor_key"], sponsor_row(grant["sponsor"], grant["state"]))
    graph.write_batches(db, graph.CREATE_SPONSORS, [sponsors[key] for key in sorted(sponsors)])
    graph.write_batches(db, graph.LINK_OWNS, owns)
    say("  %d sponsors, %d own an airport on the FAA record" % (len(sponsors), len({row["sponsor"] for row in owns})))

    for cycle in cycle_keys:
        graph.write_batches(db, graph.CREATE_READINGS, register["readings"][cycle], {"cycle": cycle})
    graph.write_batches(db, graph.LINK_READINGS, register["next"])
    say("  %d condition readings in %d cycles" % (sum(len(rows) for rows in register["readings"].values()), len(cycle_keys)))

    years = sorted({grant["fiscal_year"] for grant in grants})
    graph.write_batches(db, graph.CREATE_FISCAL_YEARS, [
        {"key": "FY%d" % year, "name": "FY%d" % year, "year": year,
         "grants": sum(1 for grant in grants if grant["fiscal_year"] == year),
         "total_usd": sum(grant["total_usd"] or 0 for grant in grants if grant["fiscal_year"] == year),
         "file": files["grants %d" % year]["key"]}
        for year in years
    ])
    grant_rows = []
    grant_airport: Dict[str, str] = {}
    grant_states = []
    odd_block_grants = 0
    for grant in grants:
        hit = codes.get(grant["loc_id"])
        row = dict(grant)
        row.pop("items")
        row["joined"] = hit is not None
        row["join_note"] = hit["how"] if hit else grant_files.loc_id_note(grant["loc_id"])
        grant_rows.append(row)
        if hit:
            grant_airport[grant["key"]] = hit["airport"]
        if grant["block_grant"]:
            if grant["state"] in block and grant["state"] in states:
                grant_states.append({"key": grant["key"], "state": grant["state"]})
            else:
                odd_block_grants += 1
    graph.write_batches(db, graph.CREATE_GRANTS, grant_rows)
    graph.write_batches(db, graph.LINK_GRANT_AIRPORT, [{"key": key, "airport": airport} for key, airport in grant_airport.items()])
    graph.write_batches(db, graph.LINK_GRANT_STATE, grant_states)
    graph.write_batches(db, graph.LINK_RECEIVED, [row for row in grant_rows if row["sponsor_key"]])

    items = [dict(item, grant=grant["key"]) for grant in grants for item in grant["items"]]
    verbs = sorted({verb for item in items for verb in item["verbs"]})
    assets = sorted({item["asset"] for item in items})
    graph.write_batches(db, graph.CREATE_WORK_TYPES, [{"key": verb, "name": verb} for verb in verbs])
    graph.write_batches(db, graph.CREATE_ASSET_TYPES, [
        dict(vocab.asset_flags(asset), key=asset, name=asset) for asset in assets
    ])
    graph.write_batches(db, graph.CREATE_WORK_ITEMS, items)
    db.execute(graph.LINK_CANDIDATES)
    db.flush()
    say("  %d grants, %d joined to an airport, %d to a state as block grants, %d work items" % (
        len(grant_rows), len(grant_airport), len(grant_states), len(items)))

    text = read_awards(grants, records, grant_airport, codes, airports, runways)
    graph.write_batches(db, graph.CREATE_AWARD_RECORDS, text["records"], {"file": files["awards"]["key"]}, batch=1000)
    graph.write_batches(db, graph.CREATE_MENTIONS, text["mentions"])
    graph.write_batches(db, graph.LINK_NAMES, text["names"])
    graph.write_batches(db, graph.LINK_NAMED_AIRPORT, text["named_airports"])
    graph.write_batches(db, graph.LINK_EVIDENCE, text["evidence"])
    say("  %d award records for %d grants (runway work, or a state block grant), %d sentences that name a runway" % (
        text["found"], text["asked"], len(text["mentions"])))

    ontology.sync(db, classes, rules)
    results = derive.derive(db)
    for row in results:
        say("  %-3s %-32s %6d" % (row["key"], row["slug"], row["made"]))
    say("  %d classes, %d rules; the graph type checks %d link types" % (
        len(classes), len(rules), sum(1 for element in enforced if element["element"])))
    problems = []
    if odd_block_grants:
        problems.append("%d block grants are for a state that is not in the block grant list" % odd_block_grants)
    return {"latest": latest, "cycles": cycle_keys, "results": results, "graph_type": enforced, "problems": problems,
            "award_records": text["found"], "award_records_asked": text["asked"]}


def read_sources(
    raw_dir: Path,
    cycles: Sequence[str],
    years: Sequence[int],
    offline: bool = False,
    awards_path: Path = paths.AWARDS,
    block_states_path: Path = paths.BLOCK_GRANT_STATES,
    refresh_awards: bool = False,
    say: Callable[[str], None] = print,
) -> Dict[str, object]:
    """Fetch and read every source. Nothing is written to a store here."""
    block_states = grant_files.read_block_grant_states(block_states_path)
    problems: List[str] = []
    files: Dict[str, Dict[str, object]] = {}

    say("Sources")
    loaded = []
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
        row = source_file_row(path, "FAA airport data, cycle %s" % data["cycle"], sources.cycle_url(cycle), FAA_LICENCE)
        files["cycle %s" % data["cycle"]] = row
        data["file"] = row["key"]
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
        files["grants %d" % year] = source_file_row(
            path, "FAA airport grants, fiscal year %d" % year, sources.GRANT_URLS.get(year, sources.GRANT_INDEX), FAA_LICENCE)
        grants.extend(rows)
        say("  grants FY%d  %d grants  (%s)" % (year, len(rows), how))

    # The records asked for: every grant with a runway work item, and every state block grant
    # (its record is the only place that may name the airport and the runway).
    wanted = [awards.fain(grant["key"]) for grant in grants
              if grant["block_grant"] or any(vocab.asset_flags(item["asset"])["on_runway"] for item in grant["items"])]
    try:
        records, how = awards.load(wanted, awards_path, refresh=refresh_awards, offline=offline, say=say)
    except awards.AwardError as error:
        # The committed copy still answers; only what is new since then is missing.
        records = {key: row for key, row in awards.read_cache(awards_path).items() if key in set(wanted)}
        how = "from the committed copy, because the fetch failed"
        problems.append("award records not fetched: %s" % error)
    if not Path(awards_path).exists():
        awards.write_cache(awards_path, records)
    files["awards"] = source_file_row(awards_path, "USAspending.gov award records, looked up by ID", awards.API_URL, awards.LICENCE)
    say("  award records  %d found for %d grants (runway work, or a state block grant)  (%s)" % (
        sum(1 for row in records.values() if row.get("id")), len(wanted), how))
    return {"loaded": loaded, "grants": grants, "records": records, "files": files,
            "block_states": block_states, "problems": problems}


def build(
    store: Path,
    raw_dir: Path,
    cycles: Sequence[str],
    years: Sequence[int],
    classes_path: Path,
    rules_path: Path,
    offline: bool = False,
    awards_path: Path = paths.AWARDS,
    block_states_path: Path = paths.BLOCK_GRANT_STATES,
    refresh_awards: bool = False,
    say: Callable[[str], None] = print,
) -> Dict[str, object]:
    started = time.time()
    classes, links = ontology.load_classes(classes_path)
    rules = ontology.load_rules(rules_path)
    read = read_sources(raw_dir, cycles, years, offline=offline, awards_path=awards_path,
                        block_states_path=block_states_path, refresh_awards=refresh_awards, say=say)

    store = Path(store)
    store.parent.mkdir(parents=True, exist_ok=True)
    building = store.with_name(store.stem + ".building.rl")
    if building.exists():
        building.unlink()

    say("Graph")
    db = graph.open_store(building)
    try:
        report = load(db, read["loaded"], read["grants"], read["records"], read["files"], read["block_states"],
                      classes, links, rules, say=say)
        db.flush()
    finally:
        db.close()

    # The file is written beside the store and moved over it in one step, so a reader never
    # sees a half-built store. It is made readable like any other file of the repository.
    os.chmod(building, 0o644)
    os.replace(building, store)
    seconds = time.time() - started
    megabytes = store.stat().st_size / 1e6
    say("Wrote %s (%.1f MB) in %.0f s" % (paths.show(store), megabytes, seconds))
    problems = read["problems"] + report["problems"]
    if problems:
        say("Not loaded or odd:")
        for problem in problems:
            say("  " + problem)
    report.update({"store": str(store), "megabytes": megabytes, "seconds": seconds, "problems": problems})
    return report
