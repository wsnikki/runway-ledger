"""`ledger check`: run the rules, store every breach as a Finding, and report on the ontology."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List

from ledger import graph, ontology, paths


def years_text(db) -> str:
    row = db.execute("MATCH (g:Grant) RETURN min(g.fiscal_year) AS first, max(g.fiscal_year) AS last").fetchone()
    if row is None or row["first"] is None:
        return "no fiscal year (no grants loaded)"
    if row["first"] == row["last"]:
        return "fiscal year %d" % row["first"]
    return "fiscal years %d to %d" % (row["first"], row["last"])


def clear_findings(db) -> None:
    query = "MATCH (f:Finding) WITH f LIMIT %d DETACH DELETE f RETURN count(*) AS gone" % graph.BATCH
    while graph.one(db, query):
        db.flush()


def run_rules(db, rules: List[Dict[str, str]]) -> List[Dict[str, object]]:
    """Run each rule in order. Returns one row per rule with its number of findings."""
    clear_findings(db)
    years = years_text(db)
    results = []
    for rule in rules:
        db.execute(rule["cypher"], {"rule": rule["key"], "years": years})
        db.flush()
        count = graph.one(db, "MATCH (:Finding)-[:BREAKS]->(:Rule {key: $rule}) RETURN count(*) AS n", {"rule": rule["key"]})
        results.append({"key": rule["key"], "slug": rule["slug"], "title": rule["title"], "findings": count})
    ontology.link_instances(db, ["Finding"])
    return results


def check(store: Path, classes_path: Path, rules_path: Path, say: Callable[[str], None] = print) -> Dict[str, object]:
    classes, links = ontology.load_classes(classes_path)
    rules = ontology.load_rules(rules_path)
    db = graph.open_store(store)
    try:
        if graph.one(db, "MATCH (c:DataCycle) RETURN count(c) AS n") == 0:
            raise graph.StoreError("%s holds no data yet. Run: ledger build" % paths.show(store))
        ontology.sync(db, classes, links, rules)
        latest = graph.one(db, "MATCH (c:DataCycle {latest: true}) RETURN c.key AS key")
        years = years_text(db)
        results = run_rules(db, rules)
        undeclared = [row for row in ontology.undeclared_links(db) if not row["declared"]]
        link_kinds = len(ontology.undeclared_links(db))
        report = ontology.class_report(db)
        db.flush()
    finally:
        db.close()

    say("Rules. Latest data cycle %s, grants of %s." % (latest, years))
    width = max(len(row["slug"]) for row in results) if results else 0
    for row in results:
        say("  %-3s %-*s %6d  %s" % (row["key"], width, row["slug"], row["findings"], row["title"]))
    say("  findings in total: %d" % sum(row["findings"] for row in results))
    say("  A finding is a reason to look, not a verdict. Grades are last reported values.")

    say("Ontology")
    if undeclared:
        say("  link kinds in the data that ontology/classes.yaml does not list: %d" % len(undeclared))
        for row in undeclared:
            say("    (%s)-[%s]->(%s): %d links" % (row["from"], row["type"], row["to"], row["links"]))
    else:
        say("  link kinds in the data: %d, all listed in ontology/classes.yaml" % link_kinds)
    missing = [row["name"] for row in report if not row["definition"]]
    say("  classes with a definition written by the author: %d of %d" % (len(report) - len(missing), len(report)))
    if missing:
        say("  no definition yet: %s" % ", ".join(missing))
        say("  The definitions are the author's to write, in ontology/classes.yaml. Then run this again.")
    return {"rules": results, "undeclared": undeclared, "missing_definitions": missing}
