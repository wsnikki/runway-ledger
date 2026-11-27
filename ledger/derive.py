"""Derive the verdicts and the findings, inside the graph.

The load writes what the sources say, read into words. Everything that is a judgement is made
here, by Cypher that the graph itself holds on its Rule nodes:

    verdicts   EVIDENCED_BY {basis}    this sentence of the award record belongs to this work item
               FUNDS {basis}           this work item pays for this runway
               RULED_OUT               the record's sentence names another runway, not this one
               SAME_AS / MAY_BE_SAME   two spellings point at one Owner
    findings   one Finding node per thing a rule flags, linked to its rule and its evidence

`derive` deletes all of these and makes them again from what is left. It needs nothing but an
open connection: the statements are read from the Rule nodes, in their stored order, and each
takes one parameter, its own key. So the same call works on the store file, on a copy in
memory, and on a copy loaded in another Relate engine.

This is what makes a verdict retractable. Remove a Mention (the quoted sentence), call
`derive`, and the runway it ruled out is a candidate again.
"""

from __future__ import annotations

from typing import Dict, List

VERDICT_LINKS = ("EVIDENCED_BY", "FUNDS", "RULED_OUT", "SAME_AS", "MAY_BE_SAME")
VERDICT_NODES = ("Owner",)

RULES_IN_ORDER = "MATCH (r:Rule) RETURN r.key AS key, r.slug AS slug, r.kind AS kind, r.title AS title, r.cypher AS cypher ORDER BY r.order"


def _flush(db) -> None:
    try:
        db.flush()
    except Exception:  # a memory store has nothing to checkpoint
        pass


def clear(db) -> None:
    """Delete every verdict and every finding. The sources and the candidates stay."""
    while db.execute("MATCH (f:Finding) WITH f LIMIT 5000 DETACH DELETE f RETURN count(*) AS gone").fetchone()["gone"]:
        _flush(db)
    for name in VERDICT_LINKS:
        db.execute("MATCH ()-[l:%s]->() DELETE l" % name)
    for label in VERDICT_NODES:
        db.execute("MATCH (n:%s) DETACH DELETE n" % label)
    _flush(db)


def derive(db) -> List[Dict[str, object]]:
    """Delete and re-derive all verdicts and findings. Returns one row per rule with what it made."""
    clear(db)
    results = []
    for rule in db.execute(RULES_IN_ORDER).fetchall():
        db.execute(rule["cypher"], {"rule": rule["key"]})
        _flush(db)
        results.append({"key": rule["key"], "slug": rule["slug"], "kind": rule["kind"], "title": rule["title"],
                        "made": made_by(db, rule["key"], rule["kind"])})
    return results


def made_by(db, key: str, kind: str) -> int:
    """How many links a verdict rule made, or how many findings a finding rule made."""
    if kind == "verdict":
        query = "MATCH ()-[l:%s]->() WHERE l.rule = $rule RETURN count(l) AS n" % "|".join(VERDICT_LINKS)
    else:
        query = "MATCH (:Finding)-[:FROM_RULE]->(:Rule {key: $rule}) RETURN count(*) AS n"
    return db.execute(query, {"rule": key}).fetchone()["n"]
