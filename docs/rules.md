# The rules, in full

Each rule is one Cypher statement in [ontology/rules.yaml](../ontology/rules.yaml). The build copies it onto a `Rule` node and runs it from there. `ledger check` runs every finding rule again, read-only, and compares the answer with the store.

The counts were printed by `ledger check` and `ledger stats --full` on 27 November 2026, for the FAA data cycle of 26 November 2026 and the grants of fiscal years 2024 to 2026.

"Poor" below means a paved runway at an open public-use airport whose last reported grade is POOR or FAILED. "The award record" is the record of a grant on USAspending.gov; the FAA files its text.

## Verdict rules: they write a link

| Rule | What it derives | Links |
|---|---|---|
| V1 sentence-of-the-work-item | `EVIDENCED_BY`: which sentence of the award record belongs to which work item. 3,160 on the basis `item sentence`, 85 on `grant text` | 3,245 |
| V2 funds-by-item-sentence | `FUNDS`: the record's sentence for this work item names the runway | 2,787 |
| V3 funds-by-grant-text | `FUNDS`, weaker: another sentence of the record names the runway | 70 |
| V4 funds-only-runway | `FUNDS`, an inference: the airport has one runway and no sentence names it | 49 |
| V5 ruled-out-by-item-sentence | `RULED_OUT`: the item's own sentence names another runway | 1,542 |
| V6 one-owner-two-spellings | `SAME_AS` or `MAY_BE_SAME` to one `Owner`, with the shared airports as evidence | 2,028 |

V1 is the match. The FAA line lists the work ("Rehabilitate Runway, Reconstruct Runway Lighting") and the record describes it in sentences, in another order. A sentence is the work item's own when it is about the same kind of runway asset and its verb is one of the item's verbs: basis `item sentence`. The rule compares the words Python read out of the sentence (on the `Mention` node) with two word lists that are in the graph: the verb stems on the item's `WorkType` and the asset kinds on its `AssetType`. When the item has no such sentence, a sentence about the same kind of asset stands in, and failing that any sentence about runway work: basis `grant text`. In a state block grant the basis is always `grant text`.

V5 is strict. It needs a sentence of the work item itself and every designator in it on today's register. Two more kinds of sentence rule nothing out: one with more feet of work than the named runways are long (plus 15 percent), and one that differs from the register on both the length and the surface of the runway it names. Otherwise the candidates stay candidates.

V6 made 1,002 `Owner` nodes: 1,018 links for the spelling on the FAA record, 465 `SAME_AS` by matching words, 545 `MAY_BE_SAME`.

## Finding rules: they write a `Finding` node

A finding is linked `FROM_RULE` to its rule, `ABOUT` its runway, airport or owner, and `BECAUSE_OF` each reading, grant, work item and sentence it rests on.

| Rule | What it finds | Findings |
|---|---|---|
| R1 money-went-to-another-runway | Poor; the airport got runway surface money; the record of every such work item names another runway | 6 |
| R2 named-by-the-record | Poor, and the record names this runway. Says what the record says the grant pays for: land acquisition, design only, or "likely design or one phase" when no grant is above $300,000 | 17 |
| R3 money-still-unknown | Poor, runway money at the airport, and nothing settles which runway it was for | 7 |
| R4 eligible-nothing-funded | Poor, at an airport in the national plan, open, paid directly, with no runway surface work in the grants loaded. Says whether it is the main runway | 45 |
| R5 outside-the-system | Poor, at an airport outside the national plan: no federal airport grant is possible | 102 |
| R6 hidden-in-state-block-grant | Poor, at a nonprimary airport in a block grant state: any money is inside a state grant that names no airport | 33 |
| R7 funded-not-yet-better | A `FUNDS` link awarded two years or more before the latest cycle, and the runway is still last reported POOR or FAILED. A grant that pays for land acquisition is not counted | 1 |
| R8 funded-and-improved | A `FUNDS` link, and the reported grade rose afterwards. A grant that pays only for design or for land is not counted | 21 |
| R9 grade-fell | The reported grade fell between two cycles and the inspection date changed | 314 |
| R10 register-changed | A runway is listed in one cycle and not in the next. Says when a runway of the same length appears under a new number | 93 |
| R11 text-and-register-disagree | A check: a record names a runway designator the airport does not have today | 35 |
| R12 one-owner-two-airports | One owner with an R4 runway at one airport and certain runway money at another. Says which owner match it walked | 5 |
| All | 679 findings about 626 different runways, airports and owners | 679 |

The six of R1: APV 08/26, FLO 01/19, GRN 11/29, LWT 03/21, OQU 05/23, SJT 09/27. Each was read by hand against its sentences. At five of the airports each sentence gives the full length of the runway it names, to within two feet of the register; at OQU it gives 6,000 of the 7,000 feet of runway 16/34. The same list with each verdict is in [samples/flagged-R1.txt](samples/flagged-R1.txt).

The seven of R3 include LHX 12/30 at La Junta. Its record says "7,000 FEET OF EXISTING CONCRETE RUNWAY 8/26"; the register lists 08/26 with 6,849 feet of asphalt. V5 rules nothing out there, and the finding says "Check".

Of the 17 of R2, the record says design only for 5 and land acquisition only for 1: K68 01/19 at Garnett, where four grants name the runway and pay for acres and easements.

The five of R12: County of San Bernardino, Lander County, Navajo Nation, Nye County, State of Vermont. The list is in [samples/flagged-R12.txt](samples/flagged-R12.txt). For Vermont the rule walked 12 paths of 7 links from CDA 02/20; [samples/why-CDA-02-20-full.txt](samples/why-CDA-02-20-full.txt) prints them. Two of its four other airports (FSO, MVL) rest on `only runway`: no award record was found for those two grants.

## The 232 paved public-use runways last reported POOR or FAILED, each counted once

| Where the runway stands | Rule | Count |
|---|---|---|
| The airport got runway money, and the award record shows it went to another runway | R1 | 6 |
| The award record names this runway | R2 | 17 (5 design only, 1 land only) |
| Runway money at the airport, still unknown which runway | R3 | 7 |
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
| Of those, a sentence of the award record names a runway | 2,721 (88.5%) |
| Of those, the sentence names a runway on today's register, so the item `FUNDS` it | 2,629 (85.5%) |
| At airports with several runways | 1,417 work items |
| Resolved by the text | 1,345 (94.9%): 1,338 by the item's own sentence, 7 by the grant text |
| Still open | 72: 26 with no record, 42 where the sentence names a designator the register does not list, 4 where the record gives no number |
| At airports with one runway | 1,278 work items |
| The text names that runway, where both sources speak | 1,229 of 1,254 (98.0%) |
| In state block grants | 349 work items, 55 where the record names the airport and the runway |
| What the 2,758 award records say the grant pays for | construction 600, design 432, environmental study 27, land acquisition 12, other 430, no phase sentence 1,257 |

## Thirty resolutions, read by hand

Thirty of the 1,345 resolved work items were drawn at random (Python's `random.sample` on the sorted work item keys, seed 20261127) and read on 27 November 2026 against the FAA line, the sentence and the register.

| Reading | Work items |
|---|---|
| Rest on the item's own sentence, and the sentence names the runway the link names | 28 |
| Of those: one of two identical lines of the same grant (for example "Rehabilitate Runway Markings" twice, one per runway). Each is tied to both sentences, so to both runways. Right for the grant, not separable per line | 4 |
| Of those: a second sentence, about a taxiway turnaround at the same runway end, is tied to the item too. The runway is the same | 1 |
| Rest on `grant text`. BAF, 3-25-0052-073-2026: a markings item tied to the runway that the lighting sentences name. It cannot be checked from the text | 1 |
| Rest on `grant text`. ORD, 3-17-0022-194-2024: "Construct Runway" is tied to 09C/27C and also to 09R/27L, the runway of the grant's other item, "Extend Runway". One runway too many | 1 |

So no link on the basis `item sentence` named a wrong runway in this sample. Of the two on the weaker basis `grant text`, one cannot be checked and one names a runway too many. `grant text` carries 70 of the 2,906 `FUNDS` links and never rules a runway out.
