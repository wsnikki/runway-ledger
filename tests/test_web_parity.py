"""Parity: the store file and the engine of the live page give the same answers.

One side is a `.rl` file opened read-only with the Python engine (relate-db). The other side is
Relate's browser build (@relate/relate-wasm, vendored in docs/demo/vendor), run under Node by
tests/web_parity.mjs with the same worker.js the page uses, on a data.json written by
`ledger export-web`.

Compared, row for row:
  every finding rule, run as a plain query on both sides
  the Finding nodes the file holds, against the ones the page engine derives
  the verdict links of the six verdict rules, inside the airports of the slice: the links from a
    work item to its sentence, the money links, the owner links
  every query the page draws a runway with, for each runway case of the page
  every query the page draws the path of one owner with, for the owner case (rule R12)
  the rule counts and, for each rule, the list of runways, airports or owners it flags
  one sentence removed and put back: the links and findings before, without and after

Node is needed. Without it these tests are skipped, and say so.

    python -m tests.test_web_parity      prints the result line for the real store
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, Optional

import pytest

from ledger import derive, export_web, graph, paths
from tests.conftest import quiet

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "docs" / "demo"
RUNNER = Path(__file__).resolve().parent / "web_parity.mjs"
NO_NODE = ("Node.js is not installed, so the page engine cannot run here. Install Node 20 or newer to run "
           "the parity test. The export itself is tested without Node in tests/test_export_web.py.")


def canon(value):
    """A value in a form that compares equal across the two engines: whole floats as integers,
    dates as text, and every list sorted, because neither engine promises an order inside one."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, dict):
        return {name: canon(item) for name, item in value.items()}
    if isinstance(value, (list, tuple)):
        return sorted((canon(item) for item in value), key=lambda item: json.dumps(item, sort_keys=True))
    return value


def ask(db, cypher: str, params: Optional[Dict[str, object]] = None):
    return [dict(row) for row in graph.rows(db, cypher, params or {})]


def draw(db, data, case) -> Dict[str, object]:
    """The queries that draw one case, as tests/web_parity.mjs runs them: a runway, or for rule
    R12 the path of one owner."""
    queries = data["queries"]
    if case.get("owner"):
        return {name: ask(db, queries[name], {"owner": case["owner"]}) for name in data["parity"]["owner"]}
    params = {"airport": case["airport"], "runway": case["runway"]}
    answers = {"grants": ask(db, queries["grants"], params), "owners": ask(db, queries["owners"], params)}
    params["grants"] = [row["grant"] for row in answers["grants"]]
    params["subjects"] = [case["runway"], case["airport"]] + [row["key"] for row in answers["owners"]]
    for name in data["parity"]["runway"]:
        if name not in answers:
            answers[name] = ask(db, queries[name], params)
    return answers


def store_answers(db, data) -> Dict[str, object]:
    """What the store file answers, in the shape of the runner's output."""
    rules = {}
    for rule in ask(db, data["queries"]["rules"]):
        rules[rule["key"]] = (ask(db, rule["match"] + data["derive"]["read_tail"], {"rule": rule["key"]})
                              if rule["kind"] == "finding" else None)
    counts = ask(db, data["queries"]["counts"])
    lists = {"counts": counts}
    for name in data["parity"]["lists"]:
        lists[name] = {row["rule"]: ask(db, data["queries"][name], {"rule": row["rule"]}) for row in counts}
    return {
        "rules": rules,
        "stored": ask(db, export_web.STORED_FINDINGS),
        "verdicts": {name: ask(db, cypher, {"airports": data["meta"]["airports"]})
                     for name, cypher in data["parity"]["verdicts"].items()},
        "cases": {case["name"]: draw(db, data, case) for case in data["meta"]["cases"]},
        "lists": lists,
    }


def retraction_on_the_python_engine(data, mention: str) -> Dict[str, object]:
    """The same removal and return, on the slice in the Python engine in memory."""
    memory = graph.open_store(":memory:")
    try:
        export_web.load_into(memory, data)
        derive.derive(memory)
        first = data["meta"]["cases"][0]

        def look():
            drawn = draw(memory, data, first)
            return {"links": drawn["links"], "findings": drawn["findings"]}

        before = look()
        saved = ask(memory, data["queries"]["sentence"], {"mention": mention})[0]
        memory.execute(data["queries"]["remove_sentence"], {"mention": mention})
        derive.derive(memory)
        without = look()
        # Put back what the load wrote: the node and its two links. Rule V1 ties it to its work item.
        nodes = {step["label"]: step["cypher"] for step in data["nodes"]}
        links = {step["type"]: step["cypher"] for step in data["links"]}
        memory.execute(nodes["Mention"], {"rows": [saved["props"]]})
        memory.execute(links["HAS_MENTION"], {"rows": [[saved["record"], saved["props"]["key"], {}]]})
        if saved["names"]:
            memory.execute(links["NAMES"], {"rows": [list(row) for row in saved["names"]]})
        derive.derive(memory)
        return {"before": before, "without": without, "after": look()}
    finally:
        memory.close()


def run_page_engine(data_path: Path) -> Dict[str, object]:
    node = shutil.which("node")
    if node is None:
        raise RuntimeError(NO_NODE)
    done = subprocess.run([node, str(RUNNER), str(DEMO), str(data_path)], capture_output=True, text=True, timeout=300)
    if done.returncode != 0:
        raise AssertionError("the page engine failed under Node:\n%s" % done.stderr.strip()[-2000:])
    return json.loads(done.stdout)


def parity(store: Path, data_path: Path) -> Dict[str, object]:
    """Compare the two sides. Returns the differences (empty when all is the same) and the result line."""
    data = json.loads(data_path.read_text(encoding="utf-8"))
    page = run_page_engine(data_path)
    db = graph.open_store(store, read_only=True)
    try:
        file = store_answers(db, data)
    finally:
        db.close()

    differences = []
    compared = 0

    def same(what: str, left, right) -> None:
        nonlocal compared
        compared += 1
        if canon(left) != canon(right):
            differences.append(what)

    finding_rules = [key for key, rows in file["rules"].items() if rows is not None]
    for key in finding_rules:
        same("rule %s" % key, file["rules"][key], page["rules"][key])
    same("the findings held by the file and the findings derived by the page engine", file["stored"], page["stored"])
    for name in file["verdicts"]:
        same("verdict links (%s)" % name, file["verdicts"][name], page["verdicts"][name])
    queries = 0
    for case, answers in file["cases"].items():
        for name, rows in answers.items():
            queries += 1
            same("query %s for %s" % (name, case), rows, page["cases"][case][name])
    same("the rule counts", file["lists"]["counts"], page["lists"]["counts"])
    for name in data["parity"]["lists"]:
        for key, rows in file["lists"][name].items():
            queries += 1
            same("%s list of %s" % (name, key), rows, page["lists"][name][key])

    retraction = page["retraction"]
    if retraction:
        native = retraction_on_the_python_engine(data, retraction["mention"])
        for moment in ("before", "without", "after"):
            same("one sentence removed and put back, %s" % moment, native[moment], retraction[moment])
        if canon(retraction["before"]) != canon(retraction["after"]):
            differences.append("putting the sentence back did not restore the links and findings")
        if canon(retraction["before"]) == canon(retraction["without"]):
            differences.append("removing the sentence changed nothing")

    verdict_rules = len(file["rules"]) - len(finding_rules)
    owners = sum(1 for case in data["meta"]["cases"] if case.get("owner"))
    line = ("Parity: %d finding rules (%d findings), %d verdict rules and %d page queries on %d runways and %d owner "
            "give the same rows on %s (relate-db %s) and on %s loaded from %s; one sentence removed and put back gives "
            "the same links and findings on both. %d comparisons, %d different." % (
                len(finding_rules), len(file["stored"]), verdict_rules, queries, len(file["cases"]) - owners, owners,
                Path(store).name, data["meta"]["relate_db"], "@relate/relate-wasm %s" % page["engine"],
                data_path.name, compared, len(differences)))
    return {"differences": differences, "line": line, "page": page, "compared": compared}


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason=NO_NODE)


@needs_node
def test_the_page_engine_and_the_store_file_agree_on_the_fixture_world(store, tmp_path):
    export_web.export_web(store, tmp_path, say=quiet)
    result = parity(store, tmp_path / "data.json")
    assert result["differences"] == [], result["differences"]
    assert result["page"]["retraction"] is not None
    assert result["compared"] > 40


@needs_node
def test_the_page_engine_and_the_real_store_agree(tmp_path, capsys):
    if not paths.STORE.exists():
        pytest.skip("runway-ledger.rl is not here; run `ledger build` first")
    if not (DEMO / "data.json").exists():
        pytest.skip("docs/demo/data.json is not here; run `ledger export-web` first")
    # The committed data files are what the committed store exports, byte for byte.
    export_web.export_web(paths.STORE, tmp_path, say=quiet)
    for name in ("data.json", "numbers.json"):
        assert (tmp_path / name).read_bytes() == (DEMO / name).read_bytes(), (
            "docs/demo/%s is older than the store. Run: ledger export-web" % name)
    result = parity(paths.STORE, DEMO / "data.json")
    with capsys.disabled():
        print("\n" + result["line"])
    assert result["differences"] == [], result["differences"]


if __name__ == "__main__":
    if shutil.which("node") is None:
        sys.exit(NO_NODE)
    outcome = parity(paths.STORE, DEMO / "data.json")
    print(outcome["line"])
    for difference in outcome["differences"]:
        print("  different: %s" % difference)
    sys.exit(1 if outcome["differences"] else 0)
