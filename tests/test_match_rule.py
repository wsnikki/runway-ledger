"""Rule V1, which decides which sentence belongs to which work item, run in the engine.

The reading of a sentence into words is Python (tests/test_mentions.py). The match is Cypher.
Each test here builds a tiny graph in memory with the load statements of ledger/graph.py,
runs the Cypher of rule V1 as ontology/rules.yaml holds it, and reads the EVIDENCED_BY links.
No other code takes part.
"""

from __future__ import annotations

from ledger import graph, mentions, ontology, paths, vocab

V1 = [rule for rule in ontology.load_rules(paths.RULES) if rule["slug"] == "sentence-of-the-work-item"][0]

LINKS = """
MATCH (i:WorkItem)-[e:EVIDENCED_BY]->(m:Mention)
RETURN i.key AS item, m.position AS sentence, e.basis AS basis, e.rule AS rule ORDER BY item, sentence
"""


def world(items, texts, block_grant: bool = False):
    """One grant with these work items, each (asset, verbs), and one award record with these sentences."""
    db = graph.open_store(":memory:")
    db.execute("CREATE (:Grant {key: 'G', block_grant: $block})-[:DESCRIBED_BY]->(:AwardRecord {key: 'R'})", {"block": block_grant})
    verbs = sorted({verb for _, item_verbs in items for verb in item_verbs})
    assets = sorted({asset for asset, _ in items})
    db.execute(graph.CREATE_WORK_TYPES, {"rows": [{"key": verb, "name": verb, "stems": vocab.verb_stems(verb)} for verb in verbs]})
    db.execute(graph.CREATE_ASSET_TYPES, {"rows": [
        dict(vocab.asset_flags(asset), key=asset, name=asset, kinds=vocab.asset_kinds(asset)) for asset in assets]})
    db.execute(graph.CREATE_WORK_ITEMS, {"rows": [
        {"grant": "G", "asset": asset, "key": "G#%d" % number, "name": asset, "position": number, "verbs": item_verbs}
        for number, (asset, item_verbs) in enumerate(items, start=1)]})
    record = mentions.read_record(
        "ACTIVITIES TO BE PERFORMED/EXPECTED OUTCOMES: " + ". ".join(texts) + ". INTENDED BENEFICIARY: NOBODY.")
    db.execute(graph.CREATE_MENTIONS, {"rows": [
        {"record": "R", "key": "R#%d" % sentence["position"], "name": "Runway", "position": sentence["position"],
         "quote": sentence["text"], "designators": sentence["designators"], "unmatched": None,
         "verbs": sentence["verbs"], "kinds": sentence["kinds"], "surfaces": sentence["surfaces"],
         "feet": sentence["feet"], "phase": None}
        for sentence in record["sentences"] if sentence["designators"]]})
    return db


def matched(db):
    db.execute("MATCH ()-[e:EVIDENCED_BY]->() DELETE e")
    db.execute(V1["cypher"], {"rule": "V1"})
    return [(row["item"], row["sentence"], row["basis"]) for row in db.execute(LINKS).fetchall()]


def test_the_rule_is_one_statement_that_reads_the_two_word_lists_in_the_graph():
    assert V1["key"] == "V1" and V1["kind"] == "verdict"
    assert "t.kinds" in V1["cypher"] and "v.stems" in V1["cypher"] and "STARTS WITH" in V1["cypher"]
    assert "CREATE (i)-[:EVIDENCED_BY" in V1["cypher"]


def test_a_work_item_is_matched_by_asset_and_verb_not_by_position():
    # The FAA line lists the runway first; the record lists the lighting first.
    db = world(
        [("Runway", ["Rehabilitate"]), ("Runway Lighting", ["Reconstruct"]), ("Taxiway", ["Rehabilitate"])],
        ["THIS PROJECT RECONSTRUCTS EXISTING RUNWAY 12/30 LIGHTING THAT HAS REACHED THE END OF ITS USEFUL LIFE",
         "THIS PROJECT REHABILITATES 3,000 FEET OF EXISTING PAVED RUNWAY 8/26 TO MAINTAIN THE STRUCTURAL INTEGRITY"])
    assert matched(db) == [("G#1", 2, "item sentence"), ("G#2", 1, "item sentence")]
    assert db.execute(LINKS).fetchall()[0]["rule"] == "V1"


def test_the_verb_of_the_sentence_is_compared_with_the_stems_on_the_work_type():
    # "RESEALS" stands for the FAA's Reseal, Seal and Resurface. "REHABILITATES" does not.
    texts = ["THIS PROJECT RESEALS 4,000 FEET OF EXISTING RUNWAY 4/22 PAVEMENT AT A NONPRIMARY AIRPORT"]
    assert matched(world([("Runway", ["Resurface"])], texts)) == [("G#1", 1, "item sentence")]
    assert matched(world([("Runway", ["Rehabilitate"])], texts)) == [("G#1", 1, "grant text")]
    # Take the stems off the work type, and the same sentence is no longer the item's own.
    db = world([("Runway", ["Resurface"])], texts)
    db.execute("MATCH (v:WorkType {key: 'Resurface'}) SET v.stems = []")
    assert matched(db) == [("G#1", 1, "grant text")]


def test_two_sentences_for_one_kind_of_work_both_count():
    db = world(
        [("Runway", ["Reseal", "Resurface"])],
        ["THIS PROJECT RESEALS 4,000 FEET OF EXISTING RUNWAY 4/22 PAVEMENT AT A NONPRIMARY AIRPORT",
         "THIS PROJECT RESEALS 5,000 FEET OF EXISTING RUNWAY 13/31 PAVEMENT AT A NONPRIMARY AIRPORT"])
    assert matched(db) == [("G#1", 1, "item sentence"), ("G#1", 2, "item sentence")]


def test_without_a_sentence_of_its_own_the_item_falls_back_to_the_grant_text():
    surface = ["THIS PROJECT REHABILITATES 3,000 FEET OF EXISTING PAVED RUNWAY 8/26 TO MAINTAIN THE STRUCTURAL INTEGRITY"]
    assert matched(world([("Runway Lighting", ["Install"])], surface)) == [("G#1", 1, "grant text")]
    # A sentence about the same kind of asset is taken before one about another kind.
    both = surface + ["THIS PROJECT RECONSTRUCTS EXISTING RUNWAY 12/30 LIGHTING THAT HAS REACHED THE END OF ITS USEFUL LIFE"]
    assert matched(world([("Runway Lighting", ["Install"])], both)) == [("G#1", 2, "grant text")]
    # A sentence about a taxiway never names the runway of a runway work item.
    taxiway = ["THIS PROJECT RECONFIGURES TAXIWAY A TO PROVIDE ACCESS TO THE RELOCATED RUNWAY 6 THRESHOLD"]
    assert matched(world([("Runway", ["Rehabilitate"])], taxiway)) == []


def test_a_sentence_with_no_number_is_no_evidence():
    db = world([("Runway", ["Rehabilitate"])], ["THIS PROJECT REHABILITATES THE EXISTING RUNWAY PAVEMENT TO EXTEND ITS USEFUL LIFE"])
    assert matched(db) == []


def test_in_a_state_block_grant_the_basis_is_always_the_grant_text():
    texts = ["THIS PROJECT REHABILITATES 3,000 FEET OF EXISTING PAVED RUNWAY 8/26 TO MAINTAIN THE STRUCTURAL INTEGRITY"]
    assert matched(world([("Runway", ["Rehabilitate"])], texts)) == [("G#1", 1, "item sentence")]
    assert matched(world([("Runway", ["Rehabilitate"])], texts, block_grant=True)) == [("G#1", 1, "grant text")]


def test_take_the_items_own_sentence_away_and_it_falls_back_on_the_other_one():
    db = world(
        [("Runway", ["Rehabilitate"])],
        ["THIS PROJECT REHABILITATES 3,000 FEET OF EXISTING PAVED RUNWAY 8/26 TO MAINTAIN THE STRUCTURAL INTEGRITY",
         "THIS PROJECT RECONSTRUCTS EXISTING RUNWAY 12/30 LIGHTING THAT HAS REACHED THE END OF ITS USEFUL LIFE"])
    assert matched(db) == [("G#1", 1, "item sentence")]
    db.execute("MATCH (m:Mention {key: 'R#1'}) DETACH DELETE m")
    assert matched(db) == [("G#1", 2, "grant text")]
