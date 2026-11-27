"""`ledger stats`: the numbers of the store, read back from the graph. Read-only."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict

from ledger import graph, paths

LATEST = """
MATCH (c:DataCycle {latest: true})<-[:IN_CYCLE]-(d:ConditionReading)<-[:HAS_READING]-(w:Runway)<-[:HAS_RUNWAY]-(a:Airport)
RETURN c.key AS cycle,
       count(w) AS runways,
       count(CASE WHEN a.public_use THEN 1 END) AS public_use,
       count(CASE WHEN a.public_use AND d.grade IS NOT NULL THEN 1 END) AS public_use_graded,
       count(CASE WHEN a.public_use AND d.grade IN ['POOR', 'FAILED'] THEN 1 END) AS public_use_poor_or_failed,
       count(CASE WHEN a.public_use AND d.grade IN ['POOR', 'FAILED'] AND w.kind = 'runway' AND w.paved THEN 1 END) AS of_those_paved_runways,
       count(CASE WHEN a.public_use AND d.grade IN ['POOR', 'FAILED'] AND w.kind = 'runway' AND w.part_paved THEN 1 END) AS of_those_part_paved,
       count(CASE WHEN a.public_use AND d.grade IN ['POOR', 'FAILED'] AND w.kind = 'runway' AND w.paved AND d.remark IS NOT NULL THEN 1 END) AS of_those_with_a_remark
"""

AIRPORTS = """
MATCH (a:Airport {current: true, public_use: true})
RETURN count(a) AS public_use, count(CASE WHEN a.npias THEN 1 END) AS in_the_national_plan
"""

# The FAA's own measure: paved runways at airports in the national plan that are rated
# excellent, good or fair. FAA goal: 93 percent. FAA figure for fiscal year 2023: 97.7 percent.
NATIONAL_PLAN = """
MATCH (:DataCycle {latest: true})<-[:IN_CYCLE]-(d:ConditionReading)<-[:HAS_READING]-(w:Runway {kind: 'runway', paved: true})
      <-[:HAS_RUNWAY]-(a:Airport {public_use: true})
WHERE d.grade IS NOT NULL
RETURN a.npias AS in_plan, count(*) AS graded,
       count(CASE WHEN d.grade IN ['EXCELLENT', 'GOOD', 'FAIR'] THEN 1 END) AS fair_or_better
"""

# One row: every work item that names a runway asset, by what is known about its runway.
MONEY = """
MATCH (g:Grant)-[:HAS_ITEM]->(i:WorkItem)-[:ON_ASSET]->(t:AssetType {on_runway: true})
WITH g, i, t,
     [(i)-[c:MAY_FUND]->(:Runway) | c.candidates][0] AS candidates,
     EXISTS { (i)-[:FUNDS {basis: 'item sentence'}]->(:Runway) } AS by_item,
     EXISTS { (i)-[:FUNDS {basis: 'grant text'}]->(:Runway) } AS by_text,
     EXISTS { (i)-[:FUNDS {basis: 'only runway'}]->(:Runway) } AS only_runway,
     EXISTS { (i)-[:EVIDENCED_BY]->(:Mention) } AS has_sentence,
     EXISTS { (g)-[:DESCRIBED_BY]->(:AwardRecord) } AS has_record,
     i.name =~ '.*[0-9]{1,2}[LRC]?[/-][0-9]{1,2}[LRC]?.*' AS named_by_faa
RETURN count(i) AS work_items, count(DISTINCT g) AS grants,
       count(CASE WHEN t.runway_surface THEN 1 END) AS on_the_surface,
       count(CASE WHEN named_by_faa THEN 1 END) AS faa_file_names_the_runway,
       count(CASE WHEN has_record THEN 1 END) AS with_a_treasury_record,
       count(CASE WHEN has_sentence THEN 1 END) AS treasury_record_names_a_runway,
       count(CASE WHEN by_item OR by_text THEN 1 END) AS treasury_record_names_a_listed_runway,
       count(CASE WHEN candidates = 1 THEN 1 END) AS one_candidate,
       count(CASE WHEN candidates = 1 AND (by_item OR by_text) THEN 1 END) AS one_candidate_text_agrees,
       count(CASE WHEN candidates = 1 AND only_runway AND has_sentence THEN 1 END) AS one_candidate_text_names_another,
       count(CASE WHEN candidates = 1 AND only_runway AND NOT has_sentence THEN 1 END) AS one_candidate_text_is_silent,
       count(CASE WHEN candidates > 1 THEN 1 END) AS several_candidates,
       count(CASE WHEN candidates > 1 AND by_item THEN 1 END) AS several_by_item_sentence,
       count(CASE WHEN candidates > 1 AND by_text AND NOT by_item THEN 1 END) AS several_by_grant_text,
       count(CASE WHEN candidates > 1 AND NOT by_item AND NOT by_text THEN 1 END) AS several_still_open,
       count(CASE WHEN candidates > 1 AND NOT by_item AND NOT by_text AND NOT has_record THEN 1 END) AS open_no_record,
       count(CASE WHEN candidates > 1 AND NOT by_item AND NOT by_text AND has_record AND has_sentence THEN 1 END) AS open_unlisted_designator,
       count(CASE WHEN candidates > 1 AND NOT by_item AND NOT by_text AND has_record AND NOT has_sentence THEN 1 END) AS open_no_number,
       count(CASE WHEN candidates IS NULL AND g.block_grant THEN 1 END) AS in_a_state_block_grant,
       count(CASE WHEN candidates IS NULL AND g.block_grant AND by_text THEN 1 END) AS block_grant_text_names_the_runway,
       count(CASE WHEN candidates IS NULL AND NOT g.block_grant THEN 1 END) AS no_airport_or_no_runway
"""

LINKS = """
MATCH (:WorkItem)-[l:FUNDS|RULED_OUT|MAY_FUND]->(:Runway)
RETURN type(l) AS type, l.basis AS basis, count(*) AS links ORDER BY type, basis
"""

BLOCK_GRANTS = """
MATCH (g:Grant {block_grant: true})
OPTIONAL MATCH (g)-[:DESCRIBED_BY]->(r:AwardRecord)
RETURN count(g) AS grants, count(r) AS with_a_treasury_record,
       count(CASE WHEN EXISTS { (g)-[:FOR_STATE]->(:State) } THEN 1 END) AS linked_to_their_state,
       count(CASE WHEN EXISTS { (r)-[:NAMES_AIRPORT]->(:Airport) } THEN 1 END) AS record_names_an_airport,
       count(CASE WHEN EXISTS { (r)-[:NAMES_AIRPORT]->(:Airport) }
                   AND EXISTS { (r)-[:HAS_MENTION]->(:Mention)-[:NAMES]->(:Runway) } THEN 1 END) AS record_names_airport_and_runway
"""

# The paved public-use runways last reported POOR or FAILED, each in exactly one group.
POOR = """
MATCH (:DataCycle {latest: true})<-[:IN_CYCLE]-(d:ConditionReading)<-[:HAS_READING]-(w:Runway {kind: 'runway', paved: true})
      <-[:HAS_RUNWAY]-(a:Airport {public_use: true})
WHERE d.grade IN ['POOR', 'FAILED']
WITH w, a, [(w)<-[:ABOUT]-(:Finding)-[:FROM_RULE]->(r:Rule) WHERE r.key IN ['R1', 'R2', 'R3', 'R4', 'R5', 'R6'] | r.key] AS rules,
     a.status <> 'O' OR a.military OR w.closed AS left_out
RETURN count(w) AS runways,
       count(CASE WHEN a.status <> 'O' THEN 1 END) AS airport_closed,
       count(CASE WHEN a.status = 'O' AND a.military THEN 1 END) AS military,
       count(CASE WHEN a.status = 'O' AND NOT a.military AND w.closed THEN 1 END) AS runway_closed,
       count(CASE WHEN left_out THEN 1 END) AS left_out,
       count(CASE WHEN NOT left_out AND 'R1' IN rules THEN 1 END) AS R1,
       count(CASE WHEN NOT left_out AND 'R2' IN rules THEN 1 END) AS R2,
       count(CASE WHEN NOT left_out AND 'R3' IN rules THEN 1 END) AS R3,
       count(CASE WHEN NOT left_out AND 'R4' IN rules THEN 1 END) AS R4,
       count(CASE WHEN NOT left_out AND 'R4' IN rules AND w.role <> 'not the main runway' THEN 1 END) AS R4_main_or_only,
       count(CASE WHEN NOT left_out AND 'R5' IN rules THEN 1 END) AS R5,
       count(CASE WHEN NOT left_out AND 'R6' IN rules THEN 1 END) AS R6,
       count(CASE WHEN NOT left_out AND size(rules) = 0 THEN 1 END) AS only_runway_no_sentence,
       count(CASE WHEN NOT left_out AND size(rules) > 1 THEN 1 END) AS in_two_groups
"""

MOVES = """
MATCH (:Airport {public_use: true})-[:HAS_RUNWAY]->(:Runway {kind: 'runway'})
      -[:HAS_READING]->(before:ConditionReading)-[:NEXT]->(after:ConditionReading)
WHERE after.grade_rank <> before.grade_rank
RETURN count(CASE WHEN after.grade_rank < before.grade_rank THEN 1 END) AS falls,
       count(CASE WHEN after.grade_rank < before.grade_rank AND after.inspected IS NOT NULL
                   AND (before.inspected IS NULL OR after.inspected <> before.inspected) THEN 1 END) AS falls_with_a_new_inspection,
       count(CASE WHEN after.grade_rank > before.grade_rank THEN 1 END) AS rises,
       count(CASE WHEN after.grade_rank > before.grade_rank AND after.inspected IS NOT NULL
                   AND (before.inspected IS NULL OR after.inspected <> before.inspected) THEN 1 END) AS rises_with_a_new_inspection
"""

OWNERS = """
MATCH (g:Grant)-[:FOR_AIRPORT]->(:Airport)<-[:OWNS]-(o:Sponsor), (r:Sponsor)-[:RECEIVED]->(g)
RETURN count(g) AS grants_at_an_airport_with_an_owner,
       count(CASE WHEN r = o THEN 1 END) AS recipient_is_the_owner_spelling,
       count(CASE WHEN r <> o AND EXISTS { (o)-[:SAME_AS]->(:Owner)<-[:SAME_AS]-(r) } THEN 1 END) AS recipient_same_as,
       count(CASE WHEN r <> o AND EXISTS { (o)-[:SAME_AS]->(:Owner)<-[:MAY_BE_SAME]-(r) } THEN 1 END) AS recipient_may_be_same
"""


def _share(part: int, whole: int) -> str:
    return "%.1f%%" % (100.0 * part / whole) if whole else "n/a"


def stats(store: Path, say: Callable[[str], None] = print) -> Dict[str, object]:
    db = graph.open_store(store, read_only=True)
    try:
        nodes = [dict(row) for row in graph.rows(db, "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY label")]
        links = [dict(row) for row in graph.rows(db, "MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS n ORDER BY type")]
        files = [dict(row) for row in graph.rows(
            db, "MATCH (f:SourceFile) RETURN f.key AS file, f.kind AS kind, f.url AS url, f.fetched AS fetched, "
                "f.sha256 AS sha256, f.bytes AS bytes ORDER BY f.kind, f.key")]
        cycles = [dict(row) for row in graph.rows(
            db, "MATCH (c:DataCycle) RETURN c.key AS cycle, c.airports AS airports, c.runways AS runways ORDER BY cycle")]
        latest = db.execute(LATEST).fetchone()
        airports = db.execute(AIRPORTS).fetchone()
        plan = {bool(row["in_plan"]): dict(row) for row in graph.rows(db, NATIONAL_PLAN)}
        grants = [dict(row) for row in graph.rows(
            db,
            "MATCH (g:Grant)-[:IN_YEAR]->(y:FiscalYear) RETURN y.year AS year, count(*) AS grants, "
            "count(CASE WHEN g.joined THEN 1 END) AS joined, "
            "count(CASE WHEN g.join_note = 'joined by an earlier airport code' THEN 1 END) AS by_earlier_code, "
            "sum(g.total_usd) AS usd ORDER BY year",
        )]
        notes = [dict(row) for row in graph.rows(
            db, "MATCH (g:Grant) WHERE NOT g.joined RETURN g.join_note AS why, count(*) AS grants ORDER BY grants DESC")]
        block = db.execute(BLOCK_GRANTS).fetchone()
        items = db.execute(
            "MATCH (i:WorkItem) RETURN count(i) AS items, "
            "count(CASE WHEN NOT EXISTS { (i)-[:OF_TYPE]->(:WorkType {key: 'Not stated'}) } THEN 1 END) AS with_a_verb"
        ).fetchone()
        money = db.execute(MONEY).fetchone()
        money_links = [dict(row) for row in graph.rows(db, LINKS)]
        mentions = db.execute(
            "MATCH (m:Mention) RETURN count(m) AS sentences, count(CASE WHEN m.unmatched IS NOT NULL THEN 1 END) AS with_an_unlisted_designator, "
            "count(CASE WHEN EXISTS { (m)-[:NAMES]->(:Runway {current: false}) } THEN 1 END) AS naming_a_runway_of_an_earlier_cycle"
        ).fetchone()
        poor = db.execute(POOR).fetchone()
        moves = db.execute(MOVES).fetchone()
        owners = db.execute(OWNERS).fetchone()
        owner_links = [dict(row) for row in graph.rows(
            db, "MATCH (:Sponsor)-[l:SAME_AS|MAY_BE_SAME]->(:Owner) RETURN type(l) AS type, l.basis AS basis, count(*) AS links ORDER BY type, basis")]
        rules = [dict(row) for row in graph.rows(
            db,
            "MATCH (r:Rule) RETURN r.key AS rule, r.slug AS name, r.kind AS kind, "
            "CASE r.kind WHEN 'finding' THEN COUNT { (r)<-[:FROM_RULE]-(:Finding) } "
            "ELSE COUNT { MATCH ()-[l:FUNDS|RULED_OUT|SAME_AS|MAY_BE_SAME]->() WHERE l.rule = r.key } END AS made ORDER BY r.order",
        )]
        subjects = db.execute(
            "MATCH (f:Finding)-[:ABOUT]->(s) WITH s, count(f) AS n "
            "RETURN count(s) AS subjects, sum(n) AS findings, count(CASE WHEN n > 1 THEN 1 END) AS with_more_than_one").fetchone()
    finally:
        db.close()

    megabytes = Path(store).stat().st_size / 1e6
    say("Store %s, %.1f MB" % (paths.show(store), megabytes))
    say("Nodes: %d" % sum(row["n"] for row in nodes))
    for row in nodes:
        say("  %-18s %8d" % (row["label"], row["n"]))
    say("Links: %d" % sum(row["n"] for row in links))
    for row in links:
        say("  %-18s %8d" % (row["type"], row["n"]))
    say("Source files (each a SourceFile node with its address, checksum and fetch time)")
    for row in files:
        say("  %-28s %s  sha256 %s...  %s" % (row["file"], row["fetched"], row["sha256"][:12], row["kind"]))
    say("Data cycles")
    for row in cycles:
        say("  %s  %6d airports  %6d runways" % (row["cycle"], row["airports"], row["runways"]))
    if latest:
        say("Latest cycle %s" % latest["cycle"])
        say("  %6d runways listed (the FAA file counts helipads and water lanes as runways)" % latest["runways"])
        say("  %6d at public-use facilities" % latest["public_use"])
        say("  %6d of those carry a grade" % latest["public_use_graded"])
        say("  %6d of those are last reported POOR or FAILED" % latest["public_use_poor_or_failed"])
        say("  %6d of those are paved runways (the ones rules R1 to R6 look at); %d of them paved in part only" % (
            latest["of_those_paved_runways"], latest["of_those_part_paved"]))
        say("  %6d of those carry the inspector's remark" % latest["of_those_with_a_remark"])
    if airports:
        say("  %6d public-use facilities, %d of them in the national plan (NPIAS) and so eligible for a federal airport grant" % (
            airports["public_use"], airports["in_the_national_plan"]))
    if plan.get(True):
        row = plan[True]
        say("  Paved runways at national-plan airports rated excellent, good or fair: %d of %d graded (%s)." % (
            row["fair_or_better"], row["graded"], _share(row["fair_or_better"], row["graded"])))
        say("    The FAA's own figure is 97.7% for fiscal year 2023, against its goal of 93%.")
    if plan.get(False):
        row = plan[False]
        say("  The same share at public-use airports outside the plan: %d of %d (%s)." % (
            row["fair_or_better"], row["graded"], _share(row["fair_or_better"], row["graded"])))

    say("Grants")
    for row in grants:
        say("  FY%d  %5d grants  %5d joined to an airport (%d by an earlier code)  $%s" % (
            row["year"], row["grants"], row["joined"], row["by_earlier_code"], format(row["usd"] or 0, ",d")))
    for row in notes:
        say("  not joined: %5d  %s" % (row["grants"], row["why"]))
    if block and block["grants"]:
        say("  %d of the not joined are state block grants. %d are linked to their state (FOR_STATE)." % (
            block["grants"], block["linked_to_their_state"]))
        say("    %d have a Treasury record; %d of those records name one airport by its code, %d name the airport and a runway." % (
            block["with_a_treasury_record"], block["record_names_an_airport"], block["record_names_airport_and_runway"]))
    if items and items["items"]:
        say("  %d work items, %d (%s) start with a known verb" % (
            items["items"], items["with_a_verb"], _share(items["with_a_verb"], items["items"])))

    if money and money["work_items"]:
        say("Which runway did the money pay for?")
        say("  %5d grant lines (work items) pay for runway work, in %d grants; %d of them on the runway surface" % (
            money["work_items"], money["grants"], money["on_the_surface"]))
        say("  %5d of them: the FAA grant file names the runway" % money["faa_file_names_the_runway"])
        say("  %5d of them (%s): a sentence of the Treasury record names a runway by number" % (
            money["treasury_record_names_a_runway"], _share(money["treasury_record_names_a_runway"], money["work_items"])))
        say("  %5d of them (%s): that sentence names a runway the register lists today, so the item FUNDS it" % (
            money["treasury_record_names_a_listed_runway"],
            _share(money["treasury_record_names_a_listed_runway"], money["work_items"])))
        say("  At airports with several runways (%d work items, each a MAY_FUND candidate set):" % money["several_candidates"])
        resolved = money["several_by_item_sentence"] + money["several_by_grant_text"]
        say("    %5d resolved by the text (%s): %d by the item's own sentence, %d by the grant text" % (
            resolved, _share(resolved, money["several_candidates"]), money["several_by_item_sentence"], money["several_by_grant_text"]))
        say("    %5d still open: %d with no Treasury record, %d where the sentence names a designator the register "
            "does not list, %d where the record gives no number" % (
                money["several_still_open"], money["open_no_record"], money["open_unlisted_designator"], money["open_no_number"]))
        say("  At airports with one runway (%d work items):" % money["one_candidate"])
        spoken = money["one_candidate_text_agrees"] + money["one_candidate_text_names_another"]
        say("    %5d the text names that runway; %d the text names another designator; %d the text is silent or missing" % (
            money["one_candidate_text_agrees"], money["one_candidate_text_names_another"], money["one_candidate_text_is_silent"]))
        say("    where both sources speak they agree %d times in %d (%s). 'Only runway' is an inference, not a statement of the grant." % (
            money["one_candidate_text_agrees"], spoken, _share(money["one_candidate_text_agrees"], spoken)))
        say("  In state block grants (%d work items, no airport in the FAA file): %d where the record names the airport and the runway" % (
            money["in_a_state_block_grant"], money["block_grant_text_names_the_runway"]))
        say("  %5d with no link: the grant is for no single airport, or the airport lists no runway today" % money["no_airport_or_no_runway"])
        say("  Links from a work item to a runway:")
        for row in money_links:
            say("    %-10s %-16s %6d" % (row["type"], row["basis"] or "", row["links"]))
    if mentions:
        say("  %d quoted sentences name a runway (Mention nodes); %d name a designator the register never listed, "
            "%d a runway listed only in an earlier cycle" % (
                mentions["sentences"], mentions["with_an_unlisted_designator"], mentions["naming_a_runway_of_an_earlier_cycle"]))

    if poor and poor["runways"]:
        say("The %d paved public-use runways last reported POOR or FAILED, each counted once" % poor["runways"])
        say("  %4d  the airport got runway money and the Treasury record shows it went to another runway (R1)" % poor["R1"])
        say("  %4d  the Treasury record names this runway (R2)" % poor["R2"])
        say("  %4d  runway money at the airport, still unknown which runway (R3)" % poor["R3"])
        say("  %4d  eligible, paid directly, and no runway work funded (R4); %d of them the main or only runway" % (
            poor["R4"], poor["R4_main_or_only"]))
        say("  %4d  outside the national plan: no federal airport grant is possible (R5)" % poor["R5"])
        say("  %4d  any money is hidden inside a state block grant (R6)" % poor["R6"])
        say("  %4d  funded as the only runway, with no sentence that names it (no finding)" % poor["only_runway_no_sentence"])
        say("  %4d  left out of the rules: %d at a closed airport, %d military, %d closed by the FAA remark on the runway" % (
            poor["left_out"], poor["airport_closed"], poor["military"], poor["runway_closed"]))
        if poor["in_two_groups"]:
            say("  %4d  IN TWO GROUPS: this should be zero" % poor["in_two_groups"])
    if moves:
        say("Grade changes between two cycles loaded, runways at public-use airports")
        say("  falls: %d, %d of them with a new inspection date (rule R9 counts only these)" % (
            moves["falls"], moves["falls_with_a_new_inspection"]))
        say("  rises: %d, %d of them with a new inspection date" % (moves["rises"], moves["rises_with_a_new_inspection"]))
    if owners and owners["grants_at_an_airport_with_an_owner"]:
        say("Owners. The owner on the FAA record and the grant recipient are often two spellings.")
        whole = owners["grants_at_an_airport_with_an_owner"]
        say("  %d grants are for an airport with an owner on the FAA record" % whole)
        say("  %5d (%s) the recipient is spelled as the owner" % (
            owners["recipient_is_the_owner_spelling"], _share(owners["recipient_is_the_owner_spelling"], whole)))
        say("  %5d (%s) another spelling, SAME_AS one Owner: all distinctive words match" % (
            owners["recipient_same_as"], _share(owners["recipient_same_as"], whole)))
        say("  %5d (%s) another spelling, MAY_BE_SAME: they only meet at the airport" % (
            owners["recipient_may_be_same"], _share(owners["recipient_may_be_same"], whole)))
        for row in owner_links:
            say("    %-12s %-44s %6d" % (row["type"], row["basis"] or "", row["links"]))
    say("Rules (verdicts are links, findings are nodes; `ledger check` runs them again)")
    for row in rules:
        say("  %-3s %-30s %6d" % (row["rule"], row["name"], row["made"]))
    if subjects and subjects["findings"]:
        say("  %d findings about %d different runways, airports and owners; %d of those carry more than one" % (
            subjects["findings"], subjects["subjects"], subjects["with_more_than_one"]))
    return {
        "megabytes": megabytes, "nodes": nodes, "links": links, "source_files": files, "cycles": cycles,
        "latest": dict(latest) if latest else None, "airports": dict(airports) if airports else None,
        "national_plan": {("in_plan" if key else "outside_plan"): value for key, value in plan.items()},
        "grants": grants, "not_joined": notes, "block_grants": dict(block) if block else None,
        "work_items": dict(items) if items else None, "money": dict(money) if money else None,
        "money_links": money_links, "mentions": dict(mentions) if mentions else None,
        "poor_paved": dict(poor) if poor else None, "grade_changes": dict(moves) if moves else None,
        "owners": dict(owners) if owners else None, "owner_links": owner_links, "rules": rules,
        "findings": dict(subjects) if subjects else None,
    }
