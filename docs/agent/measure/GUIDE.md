# The files in this folder

All are public. They are the inputs of the Runway Ledger graph, unchanged except that the grant workbooks were saved as CSV.

| File | What |
|---|---|
| `APT_RWY.csv` | FAA airport data, cycle of 26 Nov 2026: one row per runway. `ARPT_ID` is the airport, `RWY_ID` the runway, `COND` its last reported condition grade, `RWY_LEN` its length in feet. |
| `APT_BASE.csv` | The same cycle: one row per airport, with its owner. |
| `FY2024-AIP-grants.csv`, `FY2025-AIP-grants.csv`, `FY2026-AIP-grants.csv` | FAA Airport Improvement Program grants by fiscal year: the airport (`LocID`), sponsor, grant number and the work in short words. A grant names the airport, not the runway. |
| `usaspending-awards.jsonl` | The award record on USAspending.gov of each FAA grant with runway work, and of each state block grant. `fain` is the grant number without hyphens; `description` is the text the FAA filed. The first line describes the file. |
| `state-block-grant-states.yaml` | The states in the FAA State Block Grant Program. |
