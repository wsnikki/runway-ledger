"""`ledger check`: run every rule again, read-only, and compare with what the store holds.

Nothing is written. The store file is the same after this command as before it. Each finding
rule of ontology/rules.yaml is run as a plain query and its answer is compared with the
Finding nodes that `ledger build` wrote. The verdicts are checked against their evidence.
The command also reports on the ontology: the graph type, the links, and in one line how many
class definitions the author has written.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Dict, List

from ledger import derive, graph, ontology, paths

STORED_FINDINGS = """
MATCH (:Rule {key: $rule})<-[:FROM_RULE]-(f:Finding)-[:ABOUT]->(s)
RETURN s.key AS subject, f.at AS at, f.detail AS detail, [(f)-[:BECAUSE_OF]->(e) | e.key] AS evidence
"""

# Each must count zero: a verdict that lost its evidence, or two verdicts that contradict.
INVARIANTS = (
    ("every link from a work item to its sentence stays inside the record of its own grant",
     "MATCH (i:WorkItem)-[:EVIDENCED_BY]->(m:Mention) "
     "WHERE NOT EXISTS { (i)<-[:HAS_ITEM]-(:Grant)-[:DESCRIBED_BY]->(:AwardRecord)-[:HAS_MENTION]->(m) } RETURN count(*) AS n"),
    ("no runway is both funded and ruled out by one work item",
     "MATCH (i:WorkItem)-[:FUNDS]->(w:Runway)<-[:RULED_OUT]-(i) RETURN count(*) AS n"),
    ("every RULED_OUT link stands on a candidate (MAY_FUND) link",
     "MATCH (i:WorkItem)-[:RULED_OUT]->(w:Runway) WHERE NOT EXISTS { (i)-[:MAY_FUND]->(w) } RETURN count(*) AS n"),
    ("every FUNDS link by text has a quoted sentence that names its runway",
     "MATCH (i:WorkItem)-[f:FUNDS]->(w:Runway) WHERE f.basis IN ['item sentence', 'grant text'] "
     "AND NOT EXISTS { (i)-[:EVIDENCED_BY]->(:Mention)-[:NAMES]->(w) } RETURN count(*) AS n"),
    ("every FUNDS link on the basis 'only runway' has a candidate set of one",
     "MATCH (i:WorkItem)-[f:FUNDS {basis: 'only runway'}]->(w:Runway) "
     "WHERE NOT EXISTS { (i)-[:MAY_FUND {candidates: 1}]->(w) } RETURN count(*) AS n"),
    ("every RULED_OUT link has a sentence of the work item that names another runway",
     "MATCH (i:WorkItem)-[:RULED_OUT]->(w:Runway) "
     "WHERE NOT EXISTS { (i)-[:EVIDENCED_BY {basis: 'item sentence'}]->(:Mention)-[:NAMES]->(other:Runway) WHERE other <> w } "
     "RETURN count(*) AS n"),
    ("every finding has a rule, a subject and at least one piece of evidence",
     "MATCH (f:Finding) WHERE NOT EXISTS { (f)-[:FROM_RULE]->(:Rule) } OR NOT EXISTS { (f)-[:ABOUT]->() } "
     "OR NOT EXISTS { (f)-[:BECAUSE_OF]->() } RETURN count(*) AS n"),
)


def years_text(db) -> str:
    row = db.execute("MATCH (y:FiscalYear) RETURN min(y.year) AS first, max(y.year) AS last").fetchone()
    if row is None or row["first"] is None:
        return "no fiscal year (no grants loaded)"
    if row["first"] == row["last"]:
        return "fiscal year %d" % row["first"]
    return "fiscal years %d to %d" % (row["first"], row["last"])


def _as_set(rows) -> set:
    return {(row["subject"], row["at"], row["detail"], tuple(sorted(row["evidence"]))) for row in rows}


def _plain(spec: str) -> str:
    return re.sub(r"[`\s]", "", spec)


def compare_rules(db, rules: List[Dict[str, object]]) -> List[Dict[str, object]]:
    """One row per rule: what the store holds, and for a finding rule what it finds when run now."""
    stored_text = {row["key"]: row["match"] for row in graph.rows(db, "MATCH (r:Rule) RETURN r.key AS key, r.match AS match")}
    results = []
    for rule in rules:
        row = {"key": rule["key"], "slug": rule["slug"], "kind": rule["kind"], "title": rule["title"],
               "in_store": derive.made_by(db, rule["key"], rule["kind"]),
               "rule_text_same": stored_text.get(rule["key"]) == rule["match"]}
        if rule["kind"] == ontology.FINDING:
            now = _as_set(graph.rows(db, rule["match"] + ontology.READ_TAIL, {"rule": rule["key"]}))
            stored = _as_set(graph.rows(db, STORED_FINDINGS, {"rule": rule["key"]}))
            row.update({"found_now": len(now), "same": now == stored,
                        "only_now": len(now - stored), "only_in_store": len(stored - now)})
        else:
            row.update({"found_now": None, "same": row["rule_text_same"]})
        results.append(row)
    return results


def check(store: Path, classes_path: Path, rules_path: Path, say: Callable[[str], None] = print) -> Dict[str, object]:
    classes, links = ontology.load_classes(classes_path)
    rules = ontology.load_rules(rules_path)
    db = graph.open_store(store, read_only=True)
    try:
        if graph.one(db, "MATCH (c:DataCycle) RETURN count(c) AS n") == 0:
            raise graph.StoreError("%s holds no data yet. Run: ledger build" % paths.show(store))
        latest = graph.one(db, "MATCH (c:DataCycle {latest: true}) RETURN c.key AS key")
        years = years_text(db)
        results = compare_rules(db, rules)
        invariants = [{"says": says, "breaks": graph.one(db, query)} for says, query in INVARIANTS]
        flagged = db.execute(
            "MATCH (f:Finding)-[:ABOUT]->(s) RETURN count(f) AS findings, count(DISTINCT s) AS subjects").fetchone()
        audit = ontology.audit_links(db, links)
        elements = graph.graph_type(links)
        spec = _plain(graph.current_graph_type(db))
        missing_types = [element["type"] for element in elements
                         if element["element"] and _plain(element["element"]) not in spec]
        report = ontology.class_report(db, classes)
    finally:
        db.close()

    finding_rows = [row for row in results if row["kind"] == ontology.FINDING]
    verdict_rows = [row for row in results if row["kind"] == ontology.VERDICT]
    width = max([len(row["slug"]) for row in results] or [0])
    say("Rules. Latest data cycle %s, grants of %s. Nothing is written: the store is opened read-only." % (latest, years))
    say("  Verdicts: links the graph derived from the sources.")
    for row in verdict_rows:
        say("  %-3s %-*s %6d  %s" % (row["key"], width, row["slug"], row["in_store"], row["title"]))
    say("  Findings: each rule was run again just now and compared with the store.")
    for row in finding_rows:
        verdict = "same as the store" if row["same"] else "DIFFERS: %d only now, %d only in the store" % (
            row["only_now"], row["only_in_store"])
        say("  %-3s %-*s %6d  %-18s %s" % (row["key"], width, row["slug"], row["found_now"], verdict, row["title"]))
    say("  findings in the store: %d, about %d different runways, airports and owners" % (
        flagged["findings"], flagged["subjects"]))
    stale = [row["key"] for row in results if not row["rule_text_same"]]
    if stale:
        say("  ontology/rules.yaml changed since the build (%s). Run: ledger build" % ", ".join(stale))
    say("  A finding is a reason to look, not a verdict. Grades are last reported values.")

    say("Evidence")
    broken = [row for row in invariants if row["breaks"]]
    for row in invariants:
        say("  %-4s %s" % ("yes" if not row["breaks"] else "NO", row["says"]) + (
            "" if not row["breaks"] else " (%d do not)" % row["breaks"]))

    say("Ontology")
    both = sum(1 for element in elements if element["enforced"] == "both ends")
    one_end = sum(1 for element in elements if element["enforced"] in ("the start", "the end"))
    say("  the Relate graph type checks %d link types at both ends and %d at one end%s" % (
        both, one_end, "" if not missing_types else "; MISSING from the store: %s" % ", ".join(missing_types)))
    if audit["undeclared"]:
        say("  link kinds in the data that ontology/classes.yaml does not list: %d" % len(audit["undeclared"]))
        for row in audit["undeclared"]:
            say("    (%s)-[%s]->(%s): %d links" % (row["from"], row["type"], row["to"], row["links"]))
    else:
        say("  link kinds in the data: %d, all listed in ontology/classes.yaml" % audit["kinds"])
    missing = [row["name"] for row in report if not row["definition"]]
    say("  class definitions written by the author, by hand: %d of %d (ontology/classes.yaml)" % (
        len(report) - len(missing), len(report)))
    behind = [row["name"] for row in report if not row["store_matches_file"]]
    if behind:
        say("  the store holds an older copy of: %s. Run `ledger build` to copy the file into the graph." % ", ".join(behind))

    ok = (all(row["same"] for row in results) and not broken and not audit["undeclared"] and not missing_types)
    say("Check passed." if ok else "Check found differences. Run: ledger build")
    return {
        "ok": ok, "latest": latest, "years": years, "rules": results, "invariants": invariants,
        "findings": flagged["findings"], "subjects": flagged["subjects"],
        "graph_type": {"both_ends": both, "one_end": one_end, "missing": missing_types,
                       "elements": [element for element in elements]},
        "link_kinds": audit["kinds"], "undeclared": audit["undeclared"],
        "missing_definitions": missing, "definitions_behind": behind,
    }
