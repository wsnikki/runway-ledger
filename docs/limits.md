# Limits, in full

The README gives the short list. This is the long one. Counts were printed by `ledger stats --full` on 27 November 2026.

## The condition grade

- **Condition is "last reported".** The grade is what the FAA file carries in each cycle. It is one of five words chosen by an inspector on a visit, and it can be old. `ledger why` prints the inspection date on the FAA record.
- **The grade is not a pavement index.** The FAA airport file (the 5010 record) holds a word, not a measured pavement condition index (PCI). Many airports have PCI surveys. None is loaded here.
- **POOR is a grade, not a statement that a runway cannot be used.** The FAA writes: "even a runway in 'poor' condition is still safe for flight operations. It simply requires more frequent inspections and often more intensive pavement maintenance" ([National Plan of Integrated Airport Systems 2025-2029](https://www.faa.gov/sites/faa.gov/files/airports/planning_capacity/npias/current/ARP-NPIAS-2025-2029-Narrative.pdf), under Rehabilitation/Reconstruction). No output here says more than the grade and the inspector's remark.
- **A closed runway is found by the words of an FAA remark** ("CLSD INDEFLY"), not by a status field. Partial and seasonal closures are not counted as closed.
- **Most readings carry no grade.** 52,715 of the 94,015 readings are blank; 50,308 of those are at private-use airfields, which no rule reads.

## What is loaded

- **United States only.** The model would fit another country's register, but only US data is loaded.
- **The whole register, of which the rules read less than half.** 97,016 of the 178,178 nodes are private-use airfields with their runways and readings. They are kept so the register is whole. The working set is the public-use part, 81,162 nodes.
- **Four cycles, not all.** 31 Oct 2024, 27 Nov 2025, 29 Oct 2026 and 26 Nov 2026. The gaps are uneven. "Fell between two cycles" means between two cycles loaded here.
- **Three fiscal years of grants.** 2024, 2025 and 2026. A runway repaired with a 2023 grant, or with state or local money, shows as "no runway work funded". The same FAA plan says major rehabilitation "may be necessary on a 15- to 25-year cycle".
- **State block grants.** 825 grants name a state and no airport. 820 have an award record; 96 of those records name one airport, and 53 of those a runway. For the rest the files cannot say where the money went, and nothing here claims they can. Sub-awards are not loaded.
- **910 of 10,160 grants are not tied to one airport.** 898 carry a state-wide or state block grant code, 8 are for new airports not yet in the airport file, 4 are area-wide planning grants.
- **Owners of privately owned airports are not loaded.** Many are private persons.
- **No passenger numbers, no airport roles.** "Nonprimary" in rule R6 is approximated by "no Part 139 certificate". The FAA's own list of airport roles is not loaded.

## What is Python and what is Cypher

- **Reading a sentence is Python.** Which words are runway numbers, verbs, asset words, surface words and feet is decided by keyword lists and patterns in [ledger/mentions.py](../ledger/mentions.py). So is the kind of asset a sentence is about: "RUNWAY END IDENTIFIER LIGHTS" is read as guidance, not lighting. A wrong reading there gives the rules wrong words to compare.
- **Looking a runway number up is Python.** "8/26" is tied to runway 08/26 of the grant's airport by the load (`NAMES`). "5/23" is not tied to 05L/23R or 05R/23L: the text is looser than the register, so nothing is claimed.
- **Matching, funding, ruling out and flagging are Cypher**, stored on `Rule` nodes: rules V1 to V6 and R1 to R12.

## The money links

- **`FUNDS` on the basis `only runway` is an inference.** It means the airport lists one runway in the latest cycle. In 25 of 1,254 such work items the record names another designator. Helipads, water lanes and balloon sites are not counted as runways.
- **A `FUNDS` link says which runway, not what was done.** The record's phase sentences say what the grant pays for: construction (600 records), design (432), environmental study (27), land acquisition (12), other (430); 1,257 records have no phase sentence. These are keyword readings. A grant that pays for land is not counted as "funded, not yet better" or "funded and improved". The amount is for the whole grant; nothing is split between work items or runways.
- **`grant text` is the weaker basis.** It ties a work item to a sentence that is not its own. In thirty resolutions read by hand, 28 rested on the item's own sentence and named the right runway; of the two on `grant text`, one could not be checked and one named a runway too many (see [rules.md](rules.md)). No full audit of the 2,857 `FUNDS` links by text was done.
- **A grant line can list the same work twice.** "Reseal/Resurface Runway, Reseal/Resurface Runway" is two work items, and the record has one sentence per runway. Each item is tied to both sentences, so to both runways. That is right for the grant and cannot be split per line.
- **`RULED_OUT` is strict.** It needs a sentence of the work item itself, every designator in it on today's register, no more feet of work than the named runways are long (plus 15 percent), and not both more feet and another surface than the register gives the named runway. So 72 work items at airports with several runways stay candidates.
- **Only the word "runway" counts.** A work item is runway work when the FAA text says "Runway". "Construct/Extend Safety Area" is not linked.
- **A renumbered runway loses its history.** When 12/30 becomes 13/31, the file lists a new runway. Rule R10 flags the old one and names the likely new one; rule R11 flags grant text that still uses the old number.

## Owners

- **Owner spellings.** Two spellings are `SAME_AS` one owner only when all their distinctive words match and they meet at an airport. 30 of 30 such pairs read by hand were the same body. Everything looser is `MAY_BE_SAME`, a candidate.

## The author's own part

- **Who wrote them.** Questions 1 and 2 were written by the author in her own words. Questions 3 to 12 and all 17 class definitions were drafted by an AI assistant in her voice, then reviewed and approved by the author. All 12 questions have an expected answer: questions 6, 9, 10 and 11 checked against the committed sample outputs; the other 8 checked by the author against the raw FAA files and award texts on 4 Dec 2026. For questions 3 and 5 a recount from the raw files leaves out the state block grants, so it differs from the ledger's count; the expected answer is the ledger's.

## What a finding is

- **A finding is a reason to look, not a verdict.** Money that went to another runway of the same airport can be the right choice. The graph shows what the records say and where they stop.
