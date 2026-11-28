"""The documents a reader trusts: these tests keep them true.

- docs/relate.md says where each Relate capability is used, with a file and a line. When code
  moves, a test fails and the page is corrected, so a reader who follows a reference finds the
  statement it promises.
- The README keeps the organiser's headings in their order, its headline numbers are the
  numbers of the store, and it states the real state of the author's own part.
- The sample outputs in docs/samples are what the commands print today.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from ledger import cli, graph, paths

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
RELATE = ROOT / "docs" / "relate.md"
SAMPLES = ROOT / "docs" / "samples"
NUMBERS = ROOT / "docs" / "demo" / "numbers.json"

# The documents that go public. Private working notes are not in the repository.
PUBLIC = [README, ROOT / "AGENTS.md", RELATE] + [
    ROOT / "docs" / name for name in (
        "STATUS.md", "rules.md", "limits.md", "sources.md",
        "agent/README.md", "agent/evidence-json.md", "agent/session/README.md", "agent/session/key.md")]

# (file, text that the cited line must hold)
CLAIMS = [
    ("ledger/graph.py", "return relate.connect(str(path), read_only=read_only)"),
    ("ledger/graph.py", 'os.environ.setdefault("RELATE_SHARD_TARGET_BYTES"'),
    ("ledger/graph.py", "def write_batches"),
    ("ledger/graph.py", '"CREATE CONSTRAINT %s_key IF NOT EXISTS'),
    ("ledger/graph.py", "CREATE INDEX airport_arpt_id"),
    ("ledger/graph.py", '"CREATE FULLTEXT INDEX airport_text'),
    ("ledger/graph.py", "CREATE FULLTEXT INDEX sponsor_text"),
    ("ledger/graph.py", "ALTER CURRENT GRAPH TYPE ADD"),
    ("ledger/why.py", "SEARCH a IN (FULLTEXT INDEX airport_text"),
    ("ledger/why.py", "SEARCH s IN (FULLTEXT INDEX sponsor_text"),
    ("ledger/why.py", "MATCH p = (first)-[:NEXT]->{0,40}(last:ConditionReading)"),
    ("ledger/why.py", "MATCH p = SHORTEST 2 GROUPS"),
    ("ledger/why.py", "MATCH p = ALL SHORTEST"),
    ("ledger/why.py", "def path_line"),
    ("ledger/why.py", "def search_text"),
    ("ledger/derive.py", 'db.execute(rule["cypher"], {"rule": rule["key"]})'),
    ("ledger/agent.py", 'return [relate, "serve", "--mcp"'),
    ("ledger/export_web.py", 'memory = graph.open_store(":memory:")'),
    ("docs/demo/worker.js", "db = new RelateDb();"),
    ("ontology/rules.yaml", "MERGE (x:Owner {key: o.canon})"),
    ("ontology/rules.yaml", "CALL { MATCH (y:FiscalYear)"),
    ("ontology/rules.yaml", "duration('P2Y')"),
    ("ontology/rules.yaml", "UNWIND (coalesce(m.unmatched, [])"),
    # The match of a work item to its sentence: rule V1, and where Python stops.
    ("ontology/rules.yaml", "CREATE (i)-[:EVIDENCED_BY"),
    ("ontology/rules.yaml", "any(stem IN v.stems WHERE word STARTS WITH stem)"),
    ("ledger/graph.py", "CREATE_WORK_TYPES ="),
    ("ledger/mentions.py", "def read_record"),
    ("ledger/why.py", "MATCH p = (w1)<-[:HAS_RUNWAY]-(a1:Airport)"),
    ("ledger/export_web.py", '"owner_path": """'),
    ("tests/test_match_rule.py", "def test_a_work_item_is_matched_by_asset_and_verb_not_by_position"),
    ("tests/test_graph.py", "def test_the_engine_refuses_a_money_link_that_does_not_start_at_a_work_item"),
    ("tests/test_rules.py", "def test_retracting_the_sentence_turns_ruled_out_back_into_a_candidate"),
    ("tests/test_commands.py", "def test_no_command_but_build_changes_the_store_file"),
]

# What the README cites itself, beside docs/relate.md.
README_CLAIMS = [
    ("tests/test_rules.py", "def test_retracting_the_sentence_turns_ruled_out_back_into_a_candidate"),
]

CITED = re.compile(r"\[((?:ledger|ontology|tests|docs/demo)/[\w./-]+):(\d+)\]")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def line_of(path: str, text: str) -> int:
    for number, line in enumerate(read(ROOT / path).splitlines(), start=1):
        if text in line:
            return number
    raise AssertionError("%s no longer holds: %s" % (path, text))


def thousands(number: int) -> str:
    return "{:,}".format(number)


# --- every capability, with the line where it is used ----------------------------------------------

@pytest.mark.parametrize("path, text", CLAIMS)
def test_the_relate_page_cites_the_line_where_the_code_is(path, text):
    cited = "%s:%d" % (path, line_of(path, text))
    assert cited in read(RELATE), "docs/relate.md should cite %s for: %s" % (cited, text)


@pytest.mark.parametrize("path, text", README_CLAIMS)
def test_the_readme_cites_the_line_where_the_code_is(path, text):
    cited = "%s:%d" % (path, line_of(path, text))
    assert cited in read(README), "README.md should cite %s for: %s" % (cited, text)


def test_every_file_and_line_cited_exists():
    cited = CITED.findall(read(README)) + CITED.findall(read(RELATE))
    assert len(cited) >= len(CLAIMS) + len(README_CLAIMS)
    for path, number in cited:
        lines = read(ROOT / path).splitlines()
        assert int(number) <= len(lines), "%s has no line %s" % (path, number)


def test_no_capability_is_claimed_that_the_code_does_not_use():
    code = "".join(read(path) for path in (ROOT / "ledger").glob("*.py"))
    code += read(ROOT / "ontology" / "rules.yaml")
    # Not used, and both pages say so: no vector index, no point index, no preview ontology procedures.
    assert "VECTOR INDEX" not in code and "POINT INDEX" not in code and "db.ontology" not in code
    assert "RELATE_PREVIEW" not in code
    assert "Not used, on purpose: a vector index" in read(README)
    assert "Not used, on purpose: a vector index" in read(RELATE)
    # ADD, never SET: SET would drop the uniqueness constraints.
    assert "GRAPH TYPE SET" not in code
    # Words for things this project does not do.
    for page in PUBLIC:
        text = read(page).lower()
        for words in ("graphrag", "agent memory", "vector search"):
            assert words not in text, "%s claims %s" % (page.name, words)


# --- the README: the organiser's template, the numbers, the author's part --------------------------

def test_the_readme_keeps_the_organisers_headings_in_their_order():
    text = read(README)
    template = ["\n## Use case\n", "\n## How it uses Relate\n", "- **Mode: single file.**", "- **Why this mode:**",
                "- **What the graph models:**", "\n## Setup and run\n", "\n## Where the data lives\n"]
    places = [text.find(part) for part in template]
    assert -1 not in places, "a template heading is missing: %s" % template[places.index(-1)].strip()
    assert places == sorted(places)


def test_the_headline_numbers_in_the_readme_are_the_numbers_of_the_store():
    text = read(README)
    numbers = json.loads(read(NUMBERS))
    headline, poor, store = numbers["headline"], numbers["poor_paved"], numbers["store"]
    assert "**%s** federal grant lines pay for runway work" % thousands(headline["work_items_for_runway_work"]) in text
    assert "Named by the FAA grant file: **%d**." % headline["named_by_the_faa_grant_file"] in text
    assert "**%s (%s)**" % (thousands(headline["named_by_the_award_record"]),
                             headline["share_named_by_the_award_record"]) in text
    assert "- **%d** runways last reported POOR where that record shows" % poor["R1"] in text
    assert "%s nodes and %s links" % (thousands(store["nodes"]), thousands(store["links"])) in text
    assert "%s MB" % store["megabytes"] in text
    for rule in ("R1", "R2", "R3", "R4", "R5", "R6"):
        assert re.search(r"\| %s \| [^|]+ \| %d \|" % (rule, poor[rule]), text), "the count of %s" % rule
    made = {row["rule"]: row["made"] for row in numbers["rules"]}
    assert "| R7 to R12 |" in text and "| %d |" % sum(made["R%d" % n] for n in range(7, 13)) in text
    assert "there are %d" % poor["runways"] in text and "%d of the %d are left out" % (poor["left_out"], poor["runways"]) in text
    assert "%d findings in all" % numbers["findings"]["findings"] in text
    links = {(row["type"], row["basis"]): row["links"] for row in numbers["money_links"]}
    funds = sum(count for (kind, _), count in links.items() if kind == "FUNDS")
    for count in (links[("MAY_FUND", None)], funds, links[("RULED_OUT", "item sentence")],
                  links[("FUNDS", "item sentence")]):
        assert "%s" % thousands(count) in text
    assert "the %d airports a finding touches, %s nodes after deriving" % (
        numbers["slice"]["airports"], thousands(numbers["slice"]["nodes_after_derive"])) in text
    # The size of the graph is said with the part the rules read: most of it is private-use airfields.
    parts = numbers["parts"]
    assert parts["private_use_nodes"] > parts["working_set_nodes"]
    assert "%s nodes are %s private-use airfields" % (
        thousands(parts["private_use_nodes"]), thousands(parts["private_use"]["airports"])) in text
    assert "the public-use part, %s nodes" % thousands(parts["working_set_nodes"]) in text
    # The rule counts and the phases of the runways the record names.
    assert "the %d rules" % len(numbers["rules"]) in text and "| %s |" % thousands(made["V5"]) in text
    assert "`EVIDENCED_BY` with its basis: %s links" % thousands(made["V1"]) in text
    assert "(%d of them design only, %d land only)" % (poor["R2_design_only"], poor["R2_land_only"]) in text


def cypher_blocks(text: str):
    return [block.split("```")[0] for block in text.split("```cypher\n")[1:]]


def test_the_cypher_shown_in_the_readme_is_the_rule_in_the_graph_and_the_walk_runs(real_store_is_here):
    """The README shows two statements: rule V1 as the Rule node holds it, and the walk of rule R12."""
    match, walk = cypher_blocks(read(README))
    db = graph.open_store(paths.STORE, read_only=True)
    try:
        stored = graph.one(db, "MATCH (r:Rule {slug: 'sentence-of-the-work-item'}) RETURN r.match AS match")
        assert match.split() == stored.split()
        rows = graph.rows(db, walk)
        assert {row["links_walked"] for row in rows} == {7}
        said = re.search(r"It returns (\d+) walks of 7 links, to ([^.]+)\.", read(README))
        assert said and int(said.group(1)) == len(rows)
        named = set(re.findall(r"[A-Z0-9]{3} \d\d/\d\d", said.group(2)))
        assert named == {row["runway_money_there"] for row in rows}
        owners = graph.one(db, "MATCH (:Rule {slug: 'one-owner-two-airports'})<-[:FROM_RULE]-(f:Finding) RETURN count(f) AS n")
        assert "The rule flags %d owners." % owners in read(README)
    finally:
        db.close()


def words_outside_code_and_tables(text: str) -> int:
    count, in_code = 0, False
    for line in text.splitlines():
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code or line.startswith("|"):
            continue
        count += len(line.split())
    return count


def test_the_readme_stays_short():
    """About 1,200 words outside code and tables. Long tables and long lists go to docs/."""
    assert words_outside_code_and_tables(read(README)) <= 1300


def test_the_documents_state_the_real_state_of_the_authors_own_part():
    """The documents say how many questions and definitions exist today, and who wrote them:
    questions 1 and 2 by the author in her own words; questions 3 to 12 and all 17 definitions
    drafted by an AI assistant in her voice and reviewed and approved by the author."""
    text = read(README)
    questions = yaml.safe_load(read(paths.QUESTIONS)).get("questions") or []
    classes = yaml.safe_load(read(paths.CLASSES))["classes"]
    written = [entry for entry in classes if str(entry.get("definition") or "").strip()]
    assert "holds %d questions" % len(questions) in text
    assert "%d of %d definitions" % (len(written), len(classes)) in text
    who = ("Questions 1 and 2 were written by the author in her own words. Questions 3 to 12 and all 17 "
           "class definitions were drafted by an AI assistant in her voice, then reviewed and approved by the author.")
    for page in (README, ROOT / "docs" / "limits.md", ROOT / "docs" / "STATUS.md"):
        page_text = read(page)
        assert who in page_text, "%s should say: %s" % (page.name, who)
        assert "writes them by hand" not in page_text and "Not written yet" not in page_text
    # docs/relate.md does not say every Class node holds a definition: it says how many do.
    relate_page = read(RELATE)
    assert "Each `Class` node holds a definition" not in relate_page
    assert ("today none of the %d is written" % len(classes) if not written
            else "today %d of the %d are written" % (len(written), len(classes))) in relate_page


def test_public_documents_keep_to_last_reported_and_avoid_four_words():
    for page in PUBLIC:
        text = read(page).lower()
        for word in ("unsafe", "dangerous", "neglected", "ignored"):
            assert not re.search(r"\b%s\b" % word, text), "%s uses the word %s" % (page.name, word)
    assert "last reported" in read(README)


def test_env_example_sets_nothing_and_names_the_provider_and_the_model():
    lines = read(ROOT / ".env.example").splitlines()
    assert all(line.startswith("#") or not line.strip() for line in lines), ".env.example must hold comments only"
    text = "\n".join(lines)
    assert "no key" in text.lower() and "Anthropic" in text and "claude-haiku-5-5" in text


def test_the_workflow_runs_the_first_commands_of_the_readme():
    workflow = read(ROOT / ".github" / "workflows" / "tests.yml")
    readme = read(README)
    for command in ("python -m pip install --upgrade pip", "pip install -r requirements.lock -e .",
                    "ledger why FLO 01/19", "ledger check", "python -m pytest"):
        assert command in readme and command in workflow, command
    assert "secrets." not in workflow


# --- the sample outputs are what the commands print ------------------------------------------------

SAMPLE_COMMANDS = [
    ("why-FLO-01-19.txt", ["why", "FLO", "01/19"]),
    ("why-CDA-02-20-full.txt", ["why", "CDA", "02/20", "--full"]),
    ("evidence-FLO-01-19.json", ["evidence", "FLO", "01/19", "--json"]),
    ("flagged-R1.txt", ["flagged", "R1"]),
    ("flagged-R12.txt", ["flagged", "R12"]),
    ("brief-MT.md", ["brief", "MT"]),
    ("stats.txt", ["stats"]),
    ("stats-full.txt", ["stats", "--full"]),
]


@pytest.fixture(scope="module")
def real_store_is_here():
    if not paths.STORE.exists():
        pytest.skip("runway-ledger.rl is not here; run `ledger build` first")
    db = graph.open_store(paths.STORE, read_only=True)
    try:
        if graph.one(db, "MATCH (a:Airport {arpt_id: 'FLO'}) RETURN count(a) AS n") == 0:
            pytest.skip("the store does not hold Florence (FLO)")
    finally:
        db.close()


@pytest.mark.parametrize("name, command", SAMPLE_COMMANDS)
def test_a_sample_output_is_what_the_command_prints(name, command, real_store_is_here, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    assert cli.main(command) == 0
    printed = capsys.readouterr().out
    assert printed == read(SAMPLES / name), "docs/samples/%s is stale. Run: ledger %s > docs/samples/%s" % (
        name, " ".join(command), name)


def test_the_verdict_line_in_the_readme_is_the_first_line_the_command_prints():
    first = read(SAMPLES / "why-FLO-01-19.txt").splitlines()[0]
    assert first.startswith("FLO 01/19: POOR") and first in read(README)


# --- every link in a public document leads somewhere -----------------------------------------------

LINK = re.compile(r"\]\(([^)\s]+)\)")


def slug(heading: str) -> str:
    """The anchor GitHub gives a heading: lower case, punctuation dropped, spaces to hyphens."""
    kept = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return kept.replace(" ", "-")


@pytest.mark.parametrize("page", PUBLIC, ids=lambda page: str(page.relative_to(ROOT)))
def test_every_link_in_a_public_document_leads_somewhere(page):
    text = read(page)
    anchors = {slug(line.lstrip("#")) for line in text.splitlines() if line.startswith("#")}
    for target in LINK.findall(text):
        if target.startswith(("http://", "https://")):
            continue
        if target.startswith("#"):
            assert target[1:] in anchors, "%s links to a heading it does not have: %s" % (page.name, target)
            continue
        path = (page.parent / target.split("#")[0]).resolve()
        assert path.exists(), "%s links to a file that is not there: %s" % (page.name, target)
        assert ROOT in path.parents or path == ROOT, "%s links outside the repository: %s" % (page.name, target)
