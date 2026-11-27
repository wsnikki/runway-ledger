"""Where things live. Every path can be overridden on the command line."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

STORE = ROOT / "runway-ledger.rl"
RAW = ROOT / "data" / "raw"
AWARDS = ROOT / "data" / "usaspending-awards.jsonl"
BLOCK_GRANT_STATES = ROOT / "data" / "state-block-grant-states.yaml"
CLASSES = ROOT / "ontology" / "classes.yaml"
RULES = ROOT / "ontology" / "rules.yaml"
QUESTIONS = ROOT / "questions" / "questions.yaml"
PICTURES = ROOT / "docs" / "pictures"


def show(path) -> str:
    """A path as a person would type it: relative to the current folder when it is inside it."""
    path = Path(path)
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path)
