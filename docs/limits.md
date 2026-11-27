# Limits, in full

The README gives the short list. This is the long one. Counts were printed by `ledger stats` on 27 November 2026.

## The condition grade

- **Condition is "last reported".** The grade is what the FAA file carries in each cycle. It is one of five words chosen by an inspector on a visit, and it can be old. `ledger why` prints the inspection date on the FAA record.
- **The grade is not a pavement index.** The FAA airport file (the 5010 record) holds a word, not a measured pavement condition index (PCI). Many airports have PCI surveys. None is loaded here.
- **POOR is a grade, not a statement that a runway cannot be used.** The FAA writes: "even a runway in 'poor' condition is still safe for flight operations. It simply requires more frequent inspections and often more intensive pavement maintenance" ([National Plan of Integrated Airport Systems 2025-2029](https://www.faa.gov/sites/faa.gov/files/airports/planning_capacity/npias/current/ARP-NPIAS-2025-2029-Narrative.pdf), under Rehabilitation/Reconstruction). No output here says more than the grade and the inspector's remark.
- **A closed runway is found by the words of an FAA remark** ("CLSD INDEFLY"), not by a status field. Partial and seasonal closures are not counted as closed.

## What is loaded

- **United States only.** The model would fit another country's register, but only US data is loaded.
- **Four cycles, not all.** 31 Oct 2024, 27 Nov 2025, 29 Oct 2026 and 26 Nov 2026. The gaps are uneven. "Fell between two cycles" means between two cycles loaded here.
- **Three fiscal years of grants.** 2024, 2025 and 2026. A runway repaired with a 2023 grant, or with state or local money, shows as "no runway work funded". The same FAA plan says major rehabilitation "may be necessary on a 15- to 25-year cycle".
- **State block grants.** 825 grants name a state and no airport. 820 have a Treasury record; 96 of those records name one airport, and 53 of those a runway. For the rest the files cannot say where the money went, and nothing here claims they can. Sub-awards are not loaded.
- **910 of 10,160 grants are not tied to one airport.** 898 carry a state-wide or state block grant code, 8 are for new airports not yet in the airport file, 4 are area-wide planning grants.
- **Owners of privately owned airports are not loaded.** Many are private persons.
- **No passenger numbers, no airport roles.** "Nonprimary" in rule R6 is approximated by "no Part 139 certificate". The FAA's own list of airport roles is not loaded.

## The money links

- **`FUNDS` on the basis `only runway` is an inference.** It means the airport lists one runway in the latest cycle. In 25 of 1,254 such work items the record names another designator. Helipads, water lanes and balloon sites are not counted as runways.
- **A `FUNDS` link is not a finished repair.** A grant can pay for design or one phase. The amount is for the whole grant; nothing is split between work items or runways.
- **The match of a work item to its sentence is a heuristic.** It goes by the kind of asset and the verb. Its basis is on the link. 30 of 30 random resolutions read by hand were right. No full audit of the 2,857 `FUNDS` links by text was done.
- **`RULED_OUT` is strict.** It needs a sentence of the work item itself, every designator in it on today's register, and no more feet of work than the named runways are long. So 72 work items at airports with several runways stay candidates.
- **Only the word "runway" counts.** A work item is runway work when the FAA text says "Runway". "Construct/Extend Safety Area" is not linked.
- **A renumbered runway loses its history.** When 12/30 becomes 13/31, the file lists a new runway. Rule R10 flags the old one and names the likely new one; rule R11 flags grant text that still uses the old number.

## Owners

- **Owner spellings.** Two spellings are `SAME_AS` one owner only when all their distinctive words match and they meet at an airport. 30 of 30 such pairs read by hand were the same body. Everything looser is `MAY_BE_SAME`, a candidate.

## What a finding is

- **A finding is a reason to look, not a verdict.** Money that went to another runway of the same airport can be the right choice. The graph shows what the records say and where they stop.
