# The files in this folder

All are public. They are the inputs of the Runway Ledger graph. The FAA airport files keep only the columns named below; the grant workbooks were saved as CSV. Nothing else was changed.

| File | What |
|---|---|
| `register/<date>/APT_RWY.csv` | FAA airport data, one folder per 28-day cycle: 2024-10-31, 2025-11-27, 2026-10-29, 2026-11-26 (the latest). One row per runway. `ARPT_ID` is the airport, `RWY_ID` the runway, `COND` its last reported condition grade, `RWY_LEN` its length in feet. |
| `register/<date>/APT_BASE.csv` | The same cycle: one row per airport. `LAST_INSPECTION` is the date of the airport's last FAA inspection on that cycle's record. |
| `FY2024-AIP-grants.csv`, `FY2025-AIP-grants.csv`, `FY2026-AIP-grants.csv` | FAA Airport Improvement Program grants by fiscal year: the airport (`LocID`), sponsor, grant number, total amount in dollars (for the whole grant) and the work in short words. A grant names the airport, not the runway. A state block grant has no airport. |
| `usaspending-awards.jsonl` | The award record on USAspending.gov of each FAA grant with runway work, and of each state block grant. `fain` is the grant number without hyphens; `description` is the text the FAA filed. The first line describes the file. |
| `state-block-grant-states.yaml` | The states in the FAA State Block Grant Program. |
