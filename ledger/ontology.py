"""The small ontology: classes, allowed links and rules, read from YAML and kept in the graph.

The class definitions were drafted by an AI assistant in the author's voice and reviewed and
approved by the author. This module never writes one: an empty `definition` in
ontology/classes.yaml stays empty in the graph and is reported as missing.

The allowed links become a Relate graph type (ledger/graph.py), so the engine refuses a wrong
link. The rules become Rule nodes that hold their own Cypher, so the graph can re-derive its
verdicts and findings without this package (ledger/derive.py).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Tuple

import yaml

from ledger import graph

# The closing lines every finding rule shares. The rule itself binds subject, evidence, at and detail.
RULE_TAIL = """WITH subject, evidence, at, detail
MATCH (rule:Rule {key: $rule})
CREATE (f:Finding {key: $rule + ':' + subject.key + '@' + at, name: $rule + ' ' + subject.name + ' at ' + at,
                   at: at, detail: detail})
CREATE (f)-[:FROM_RULE]->(rule)
CREATE (f)-[:ABOUT]->(subject)
FOREACH (e IN evidence | CREATE (f)-[:BECAUSE_OF]->(e))
"""

# The same rule, read only: what it would find, without writing anything. Used by `ledger check`.
READ_TAIL = """RETURN subject.key AS subject, at, detail, [e IN evidence | e.key] AS evidence
"""

VERDICT = "verdict"
FINDING = "finding"


class OntologyError(Exception):
    """A YAML file of the ontology is not usable. The message is written for a person."""


def _read(path: Path) -> Dict[str, object]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
    except (OSError, yaml.YAMLError) as error:
        raise OntologyError("cannot read %s (%s)" % (path, error))
    if not isinstance(data, dict):
        raise OntologyError("%s must hold named sections" % path)
    return data


def load_classes(path: Path) -> Tuple[List[Dict[str, object]], List[Dict[str, str]]]:
    data = _read(path)
    classes = []
    labels = set()
    for entry in data.get("classes") or []:
        label = str(entry.get("label", ""))
        if label not in graph.LABELS or label == "Class":
            raise OntologyError("%s: '%s' is not a label of the graph" % (path, label))
        if label in labels:
            raise OntologyError("%s: class %s is listed twice" % (path, label))
        labels.add(label)
        classes.append({
            "label": label,
            "name": str(entry.get("name") or label),
            "key": str(entry.get("key") or ""),
            "source": str(entry.get("source") or ""),
            # The author's words, or nothing.
            "definition": " ".join(str(entry.get("definition") or "").split()) or None,
        })
    links = []
    for entry in data.get("links") or []:
        link = {name: str(entry.get(name, "")) for name in ("from", "type", "to")}
        # A Rule points at the Class it is about, so Class may be the end of a link.
        if link["from"] not in labels | {"Class"} or link["to"] not in labels | {"Class"}:
            raise OntologyError("%s: link %s uses a class that is not listed" % (path, link))
        if not re.match(r"^[A-Z_]+$", link["type"]):
            raise OntologyError("%s: link type '%s' must be capitals and underscores" % (path, link["type"]))
        links.append(link)
    return classes, links


def load_rules(path: Path) -> List[Dict[str, object]]:
    """The verdicts (V1, V2, ...) and then the finding rules (R1, R2, ...), in the order they run."""
    data = _read(path)
    rules: List[Dict[str, object]] = []
    seen = set()
    for section, kind, letter in (("verdicts", VERDICT, "V"), ("rules", FINDING, "R")):
        for entry in data.get(section) or []:
            key = str(entry.get("id", ""))
            if not re.match(r"^%s\d+$" % letter, key) or key in seen:
                raise OntologyError("%s: id '%s' must be %s and a number, used once" % (path, key, letter))
            seen.add(key)
            body = str(entry.get("cypher") or "").strip()
            if not body:
                raise OntologyError("%s: %s has no cypher" % (path, key))
            rules.append({
                "key": key,
                "kind": kind,
                "order": len(rules) + 1,
                "slug": str(entry.get("name") or key),
                "name": "%s %s" % (key, entry.get("name") or ""),
                "title": " ".join(str(entry.get("title") or "").split()),
                "says": " ".join(str(entry.get("says") or "").split()),
                "about": str(entry.get("about") or ""),
                # `match` is the rule as written. `cypher` is what runs: a finding rule gets the
                # shared closing lines that write the Finding.
                "match": body + "\n",
                "cypher": body + "\n" + (RULE_TAIL if kind == FINDING else ""),
            })
    return rules


def sync(db, classes: List[Dict[str, object]], rules: List[Dict[str, object]]) -> None:
    """Make the Class and Rule nodes of the store match the YAML files."""
    labels = [entry["label"] for entry in classes]
    db.execute("MATCH (c:Class) WHERE NOT c.key IN $labels DETACH DELETE c", {"labels": labels})
    db.execute(
        "UNWIND $rows AS r MERGE (c:Class {key: r.label}) "
        "SET c.name = r.name, c.label = r.label, c.key_from = r.key, c.source = r.source, "
        "c.definition = r.definition",
        {"rows": classes},
    )
    db.execute("MATCH (r:Rule) WHERE NOT r.key IN $keys DETACH DELETE r", {"keys": [rule["key"] for rule in rules]})
    db.execute(
        "UNWIND $rows AS r MERGE (x:Rule {key: r.key}) "
        "SET x.name = r.name, x.slug = r.slug, x.title = r.title, x.says = r.says, x.kind = r.kind, "
        "x.order = r.order, x.match = r.match, x.cypher = r.cypher",
        {"rows": rules},
    )
    db.execute("MATCH (:Rule)-[l:APPLIES_TO]->(:Class) DELETE l")
    db.execute(
        "UNWIND $rows AS r MATCH (x:Rule {key: r.key}), (c:Class {key: r.about}) CREATE (x)-[:APPLIES_TO]->(c)",
        {"rows": [rule for rule in rules if rule["about"]]},
    )
    db.flush()


def link_kinds(db) -> List[Dict[str, object]]:
    """Every kind of link in the data: from which label, which type, to which label, how many."""
    return [dict(row) for row in graph.rows(
        db,
        "MATCH (a)-[r]->(b) "
        "RETURN labels(a)[0] AS from, type(r) AS type, labels(b)[0] AS to, count(*) AS links "
        "ORDER BY from, type, to",
    )]


def audit_links(db, links: List[Dict[str, str]]) -> Dict[str, object]:
    """Compare the links in the data with the links ontology/classes.yaml allows."""
    allowed = {(link["from"], link["type"], link["to"]) for link in links}
    found = link_kinds(db)
    undeclared = [row for row in found if (row["from"], row["type"], row["to"]) not in allowed]
    return {"kinds": len(found), "undeclared": undeclared}


def class_report(db, classes: List[Dict[str, object]]) -> List[Dict[str, object]]:
    """Each class of the YAML file: how many nodes it has in the store, whether the author has
    defined it, and whether the store holds the same definition as the file."""
    counts = {row["label"]: row["n"] for row in graph.rows(db, "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n")}
    stored = {row["label"]: row["definition"] for row in graph.rows(
        db, "MATCH (c:Class) RETURN c.key AS label, c.definition AS definition")}
    return [{
        "label": entry["label"], "name": entry["name"], "definition": entry["definition"],
        "instances": counts.get(entry["label"], 0),
        "in_store": entry["label"] in stored,
        "store_matches_file": stored.get(entry["label"]) == entry["definition"],
    } for entry in sorted(classes, key=lambda entry: entry["name"])]
