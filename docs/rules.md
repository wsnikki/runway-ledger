# The rules, in full

Each rule is one Cypher statement in [ontology/rules.yaml](../ontology/rules.yaml). The build copies it onto a `Rule` node and runs it from there. `ledger check` runs every finding rule again, read-only, and compares the answer with the store.

The counts were printed by `ledger check` and `ledger stats` on 27 November 2026, for the FAA data cycle of 26 November 2026 and the grants of fiscal years 2024 to 2026.

"Poor" below means a paved runway at an open public-use airport whose last reported grade is POOR or FAILED.

## Verdict rules: they write a link

| Rule | What it derives | Links |
|---|---|---|
| V1 funds-by-item-sentence | `FUNDS`: the record's sentence for this work item names the runway | 2,787 |
| V2 funds-by-grant-text | `FUNDS`, weaker: another sentence of the record names the runway | 70 |
| V3 funds-only-runway | `FUNDS`, an inference: the airport has one runway and no sentence names it | 49 |
| V4 ruled-out-by-item-sentence | `RULED_OUT`: the item's own sentence names another runway | 1,546 |
| V5 one-owner-two-spellings | `SAME_AS` or `MAY_BE_SAME` to one `Owner`, with the shared airports as evidence | 2,028 |

V4 is strict. It needs a sentence of the work item itself, every designator in it on today's register, and no more feet of work than the named runways are long (plus 15 percent). Otherwise the candidates stay candidates.

V5 made 1,002 `Owner` nodes: 1,018 links for the spelling on the FAA record, 465 `SAME_AS` by matching words, 545 `MAY_BE_SAME`.

## Finding rules: they write a `Finding` node

A finding is linked `FROM_RULE` to its rule, `ABOUT` its runway, airport or owner, and `BECAUSE_OF` each reading, grant, work item and sentence it rests on.

| Rule | What it finds | Findings |
|---|---|---|
| R1 money-went-to-another-runway | Poor; the airport got runway surface money; the record of every such work item names another runway | 7 |
| R2 named-by-the-record | Poor, and the record names this runway. Says "likely design or one phase" when the record speaks only of design or no grant is above $300,000 | 17 |
| R3 money-still-unknown | Poor, runway money at the airport, and nothing settles which runway it was for | 6 |
| R4 eligible-nothing-funded | Poor, at an airport in the national plan, open, paid directly, with no runway surface work in the grants loaded. Says whether it is the main runway | 45 |
| R5 outside-the-system | Poor, at an airport outside the national plan: no federal airport grant is possible | 102 |
| R6 hidden-in-state-block-grant | Poor, at a nonprimary airport in a block grant state: any money is inside a state grant that names no airport | 33 |
| R7 funded-not-yet-better | A `FUNDS` link awarded two years or more before the latest cycle, and the runway is still last reported POOR or FAILED | 2 |
| R8 funded-and-improved | A `FUNDS` link, and the reported grade rose afterwards | 23 |
| R9 grade-fell | The reported grade fell between two cycles and the inspection date changed | 314 |
| R10 register-changed | A runway is listed in one cycle and not in the next. Says when a runway of the same length appears under a new number | 93 |
| R11 text-and-register-disagree | A check: a record names a runway designator the airport does not have today | 35 |
| R12 one-owner-two-airports | One owner with an R4 runway at one airport and certain runway money at another. Says which owner match it walked | 5 |
| All | 682 findings about 628 different runways, airports and owners | 682 |

The seven of R1: APV 08/26, FLO 01/19, GRN 11/29, LHX 12/30, LWT 03/21, OQU 05/23, SJT 09/27. Each was read by hand against its sentences. The same list with each verdict is in [samples/flagged-R1.txt](samples/flagged-R1.txt).

## The 232 paved public-use runways last reported POOR or FAILED, each counted once

| Where the runway stands | Rule | Count |
|---|---|---|
| The airport got runway money, and the Treasury record shows it went to another runway | R1 | 7 |
| The Treasury record names this runway | R2 | 17 |
| Runway money at the airport, still unknown which runway | R3 | 6 |
| Eligible, paid directly by the FAA, and no runway work funded | R4 | 45 (17 of them the main or only runway) |
| The airport is outside the national plan, so no federal airport grant is possible | R5 | 102 |
| Any federal money is hidden inside a state block grant | R6 | 33 |
| Left out of these rules: 7 at a closed airport, 3 military, 12 closed by an FAA remark on the runway | | 22 |

R1 to R6 have no overlap: each of the 210 runways they look at is in exactly one. A finding is a reason to look. It is not a verdict on anyone.

## Which runway did the money pay for

| Fact | Count |
|---|---|
| Grant lines (work items) that pay for runway work | 3,074, in 2,206 grants |
| Of those, the FAA grant file names the runway | 0 |
| Of those, a sentence of the Treasury record names a runway | 2,721 (88.5%) |
| Of those, the sentence names a runway on today's register, so the item `FUNDS` it | 2,629 (85.5%) |
| At airports with several runways | 1,417 work items |
| Resolved by the text | 1,345 (94.9%): 1,338 by the item's own sentence, 7 by the grant text |
| Still open | 72: 26 with no record, 42 where the sentence names a designator the register does not list, 4 where the record gives no number |
| At airports with one runway | 1,278 work items |
| The text names that runway, where both sources speak | 1,229 of 1,254 (98.0%) |
| In state block grants | 349 work items, 55 where the record names the airport and the runway |
