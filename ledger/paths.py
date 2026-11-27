"""Where things live. Every path can be overridden on the command line."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

STORE = ROOT / "runway-ledger.rl"
RAW = ROOT / "data" / "raw"
CLASSES = ROOT / "ontology" / "classes.yaml"
RULES = ROOT / "ontology" / "rules.yaml"
QUESTIONS = ROOT / "questions" / "questions.yaml"
PICTURES = ROOT / "docs" / "pictures"
