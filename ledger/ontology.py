"""The small ontology: classes, allowed links and rules, read from YAML and kept in the graph.

The class definitions are the author's own words. This module never writes one: an empty
`definition` in ontology/classes.yaml stays empty in the graph and is reported as missing.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Tuple

import yaml

from ledger import graph

# The closing lines every rule shares. The rule itself binds subject, evidence, at and detail.
RULE_TAIL = """WITH subject, evidence, at, detail
MATCH (rule:Rule {key: $rule})
CREATE (f:Finding {key: $rule + ':' + subject.key + '@' + at, name: $rule + ' ' + subject.name + ' at ' + at,
                   rule: $rule, at: at, detail: detail})
CREATE (f)-[:BREAKS]->(rule)
CREATE (f)-[:ABOUT]->(subject)
FOREACH (e IN evidence | CREATE (f)-[:BECAUSE_OF]->(e))
"""

# Links that describe the ontology itself, not the data.
META_LINKS = ("IS_A", "CAN_LINK", "APPLIES_TO")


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
        if link["from"] not in labels or link["to"] not in labels:
            raise OntologyError("%s: link %s uses a class that is not listed" % (path, link))
        if not re.match(r"^[A-Z_]+$", link["type"]):
            raise OntologyError("%s: link type '%s' must be capitals and underscores" % (path, link["type"]))
        links.append(link)
    return classes, links


def load_rules(path: Path) -> List[Dict[str, str]]:
    data = _read(path)
    rules = []
    seen = set()
    for entry in data.get("rules") or []:
        key = str(entry.get("id", ""))
        if not re.match(r"^R\d+$", key) or key in seen:
            raise OntologyError("%s: rule id '%s' must be R and a number, used once" % (path, key))
        seen.add(key)
        body = str(entry.get("cypher") or "").strip()
        if not body:
            raise OntologyError("%s: rule %s has no cypher" % (path, key))
        rules.append({
            "key": key,
            "slug": str(entry.get("name") or key),
            "name": "%s %s" % (key, entry.get("name") or ""),
            "title": " ".join(str(entry.get("title") or "").split()),
            "says": " ".join(str(entry.get("says") or "").split()),
            "about": str(entry.get("about") or ""),
            "cypher": body + "\n" + RULE_TAIL,
        })
    return rules


def sync(db, classes: List[Dict[str, object]], links: List[Dict[str, str]], rules: List[Dict[str, str]]) -> None:
    """Make the Class and Rule nodes of the store match the YAML files."""
    labels = [entry["label"] for entry in classes]
    db.execute("MATCH (c:Class) WHERE NOT c.key IN $labels DETACH DELETE c", {"labels": labels})
    db.execute(
        "UNWIND $rows AS r MERGE (c:Class {key: r.label}) "
        "SET c.name = r.name, c.label = r.label, c.key_from = r.key, c.source = r.source, "
        "c.definition = r.definition",
        {"rows": classes},
    )
    db.execute("MATCH (:Class)-[l:CAN_LINK]->(:Class) DELETE l")
    db.execute(
        "UNWIND $rows AS r MATCH (a:Class {key: r.from}), (b:Class {key: r.to}) "
        "CREATE (a)-[:CAN_LINK {type: r.type}]->(b)",
        {"rows": links},
    )
    db.execute("MATCH (r:Rule) WHERE NOT r.key IN $keys DETACH DELETE r", {"keys": [rule["key"] for rule in rules]})
    db.execute(
        "UNWIND $rows AS r MERGE (x:Rule {key: r.key}) "
        "SET x.name = r.name, x.slug = r.slug, x.title = r.title, x.says = r.says, x.cypher = r.cypher",
        {"rows": rules},
    )
    db.execute("MATCH (:Rule)-[l:APPLIES_TO]->(:Class) DELETE l")
    db.execute(
        "UNWIND $rows AS r MATCH (x:Rule {key: r.key}), (c:Class {key: r.about}) CREATE (x)-[:APPLIES_TO]->(c)",
        {"rows": rules},
    )
    db.flush()
    link_instances(db, labels)


def link_instances(db, labels: List[str]) -> None:
    """Give every node an IS_A link to its Class node, in batches."""
    for label in labels:
        query = (
            "MATCH (c:Class {key: $label}) "
            "MATCH (n:%s) WHERE NOT EXISTS { (n)-[:IS_A]->(c) } "
            "WITH c, n LIMIT %d "
            "CREATE (n)-[:IS_A]->(c) "
            "RETURN count(*) AS made" % (label, graph.BATCH)
        )
        while graph.one(db, query, {"label": label}):
            db.flush()


def undeclared_links(db) -> List[Dict[str, object]]:
    """Kinds of link found in the data that ontology/classes.yaml does not list."""
    return graph.rows(
        db,
        "MATCH (a)-[r]->(b) WHERE NOT type(r) IN $meta "
        "WITH labels(a)[0] AS from, type(r) AS type, labels(b)[0] AS to, count(*) AS links "
        "OPTIONAL MATCH (:Class {key: from})-[l:CAN_LINK {type: type}]->(:Class {key: to}) "
        "RETURN from, type, to, links, l IS NOT NULL AS declared ORDER BY from, type, to",
        {"meta": list(META_LINKS)},
    )


def class_report(db) -> List[Dict[str, object]]:
    """Each class, how many nodes it has, and whether the author has defined it."""
    return graph.rows(
        db,
        "MATCH (c:Class) "
        "RETURN c.key AS label, c.name AS name, c.definition AS definition, "
        "COUNT { (c)<-[:IS_A]-() } AS instances ORDER BY c.name",
    )
