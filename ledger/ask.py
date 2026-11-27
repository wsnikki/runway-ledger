"""`ledger ask`: run the fixed questions. No model and no key: each question is one Cypher query.

The questions are the author's own, written by hand in questions/questions.yaml.
Each entry has:
  id        a number
  question  the question in her words
  cypher    the query that answers it
  expected  the answer she expects (one value, one row, or a list of rows); optional
  path      a query that returns a path `p`, to show the walk behind the answer; optional
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Callable, Dict, List, Optional

import relate
import yaml

from ledger import graph, paths
from ledger.why import node_text, path_line

MAX_ROWS = 25
MAX_PATHS = 5


class QuestionError(Exception):
    """The questions file is not usable. The message is written for a person."""


def load_questions(path: Path) -> List[Dict[str, object]]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
    except FileNotFoundError:
        return []
    except (OSError, yaml.YAMLError) as error:
        raise QuestionError("cannot read %s (%s)" % (path, error))
    entries = data.get("questions") if isinstance(data, dict) else data
    questions = []
    seen = set()
    for entry in entries or []:
        if not isinstance(entry, dict) or "id" not in entry:
            raise QuestionError("%s: every question needs an id" % path)
        key = str(entry["id"])
        if key in seen:
            raise QuestionError("%s: question id %s is used twice" % (path, key))
        seen.add(key)
        questions.append({
            "id": key,
            "question": " ".join(str(entry.get("question") or "").split()),
            "cypher": str(entry.get("cypher") or "").strip(),
            "has_expected": "expected" in entry and entry["expected"] is not None,
            "expected": entry.get("expected"),
            "path": str(entry.get("path") or "").strip(),
        })
    return questions


def plain(value):
    """A graph value as something that can be printed and compared."""
    if isinstance(value, relate.Path):
        return path_line(value)
    if isinstance(value, relate.Node):
        return node_text(value)
    if isinstance(value, relate.Relationship):
        return "[%s]" % value.type
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    return value


def matches(expected, columns: List[str], table: List[List[object]]) -> bool:
    """Compare the answer with `expected`: one value, one row (a mapping), or rows in order."""
    if isinstance(expected, dict):
        return len(table) == 1 and dict(zip(columns, table[0])) == expected
    if isinstance(expected, list):
        if all(isinstance(row, list) for row in expected):
            return table == expected
        return [row[0] for row in table] == expected
    return len(table) == 1 and len(table[0]) >= 1 and table[0][0] == expected


def _print_table(columns: List[str], table: List[List[object]], say: Callable[[str], None]) -> None:
    if not table:
        say("  no rows")
        return
    shown = [[str(cell) for cell in row] for row in table[:MAX_ROWS]]
    widths = [max(len(columns[index]), *(len(row[index]) for row in shown)) for index in range(len(columns))]
    say("  " + "  ".join(name.ljust(width) for name, width in zip(columns, widths)).rstrip())
    for row in shown:
        say("  " + "  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip())
    if len(table) > MAX_ROWS:
        say("  ... and %d more rows" % (len(table) - MAX_ROWS))


def run_question(db, question: Dict[str, object], say: Callable[[str], None] = print) -> Optional[bool]:
    """Print one question. Returns True or False when `expected` is set, else None."""
    say("Question %s. %s" % (question["id"], question["question"] or "(the question text is not written yet)"))
    if not question["cypher"]:
        say("  No Cypher yet for this question.")
        say("")
        return None
    cursor = db.execute(question["cypher"])
    found = cursor.fetchall()
    columns = list(cursor.keys()) if found else []
    table = [[plain(row[name]) for name in columns] for row in found]
    say("Answer")
    _print_table(columns, table, say)
    verdict = None
    if question["has_expected"]:
        verdict = matches(question["expected"], columns, table)
        say("Expected: %s. %s" % (question["expected"], "The answer matches." if verdict else "THE ANSWER DOES NOT MATCH."))
    else:
        say("Expected: not set yet.")
    say("Cypher")
    for line in question["cypher"].splitlines():
        say("  " + line)
    say("Path")
    if question["path"]:
        walks = [row for row in db.execute(question["path"]).fetchall()]
        for row in walks[:MAX_PATHS]:
            for value in row.values():
                say("  " + str(plain(value)))
        if len(walks) > MAX_PATHS:
            say("  ... and %d more" % (len(walks) - MAX_PATHS))
        if not walks:
            say("  the path query returned nothing")
    else:
        say("  none given for this question")
    say("")
    return verdict


def ask(store: Path, questions_path: Path, number: Optional[str] = None, say: Callable[[str], None] = print) -> int:
    questions = load_questions(questions_path)
    if not questions:
        say("No questions yet in %s." % paths.show(questions_path))
        say("The author writes the twelve questions herself, by hand. See docs/HER-PART.md.")
        return 0
    if number is not None:
        questions = [question for question in questions if question["id"] == str(number)]
        if not questions:
            say("ledger: no question with the id %s in %s" % (number, paths.show(questions_path)))
            return 1
    db = graph.open_store(store, read_only=True)
    try:
        verdicts = []
        for question in questions:
            try:
                verdicts.append(run_question(db, question, say))
            except relate.Error as error:
                say("  The query failed: %s" % error)
                say("")
                verdicts.append(False)
    finally:
        db.close()
    wrong = sum(1 for verdict in verdicts if verdict is False)
    checked = sum(1 for verdict in verdicts if verdict is not None)
    say("%d question(s) run. %d with an expected answer, %d of those match." % (len(verdicts), checked, checked - wrong))
    return 1 if wrong else 0
