# Sources, file by file

All data is published by the US federal government. It covers the United States and its territories only. Nothing needs a key or an account.

Each file the build reads is also a `SourceFile` node in the graph, with its address, checksum and fetch time. `ledger stats` prints them.

| Source | What is read | Link |
|---|---|---|
| FAA NASR 28-day subscription, airport CSV set | `APT_BASE.csv`, `APT_RWY.csv`, `APT_CON.csv` (owner rows), `APT_RMK.csv` (the inspector's remarks) | Index: https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/ |
| Cycle of 26 Nov 2026 (the latest) | | https://nfdc.faa.gov/webContent/28DaySub/extra/26_Nov_2026_APT_CSV.zip |
| Cycle of 29 Oct 2026 | | https://nfdc.faa.gov/webContent/28DaySub/extra/29_Oct_2026_APT_CSV.zip |
| Cycle of 27 Nov 2025 | | https://nfdc.faa.gov/webContent/28DaySub/extra/27_Nov_2025_APT_CSV.zip |
| Cycle of 31 Oct 2024 (the oldest archive on the index) | | https://nfdc.faa.gov/webContent/28DaySub/extra/31_Oct_2024_APT_CSV.zip |
| FAA airport grant histories (the Airport Improvement Program and the infrastructure-law programmes in the same file) | One Excel file per fiscal year | Index: https://www.faa.gov/airports/aip/grant_histories |
| Fiscal year 2026 | | https://www.faa.gov/sites/faa.gov/files/2026-11/FY2026-AIP-grants.xlsx |
| Fiscal year 2025 | | https://www.faa.gov/sites/faa.gov/files/2025-11/FY_2025_AIP_Grants.xlsx |
| Fiscal year 2024 | | https://www.faa.gov/sites/faa.gov/files/2024-10/FY2024-AIP-grants.xlsx |
| Award records on USAspending.gov, the US Treasury's spending site. The FAA, as the awarding agency, files the text of each record | The description of one record per grant, looked up by Award ID: the FAA grant number without hyphens. Asked for 2,799 grants (every grant with runway work, and every state block grant); 2,758 have a record | API: https://api.usaspending.gov/ . One record: https://www.usaspending.gov/award/ASST_NON_34500230492024_069 |
| FAA State Block Grant Program | The list of the ten participating states, kept in `data/state-block-grant-states.yaml` | https://www.faa.gov/airports/aip/state_block |

## How the files are fetched

- `ledger build` downloads the four airport files and the three grant files into `data/raw/`, about 35 MB, and reuses them on the next run.
- The award records are read from the committed copy, `data/usaspending-awards.jsonl`, so the build gives the same graph with or without USAspending.gov. `ledger build --refresh-awards` fetches every record again.
- The FAA index also lists a full archive of each cycle back to October 2024, about 250 MB each. Each one holds the same airport CSV files inside `CSV_Data/<date>_CSV.zip`. If the small airport file of a cycle cannot be downloaded, `ledger build` reads the four CSV files it needs out of the full archive by range requests. If a file still cannot be fetched, the build says so and goes on with what loaded. No download failed on 27 November 2026, so this switch has not been triggered by a real failure.

## What was found out about the sources

- The small airport file of an earlier cycle exists though the FAA index does not link it. A plain `HEAD` request to these addresses returns error 503. A normal download works.
- The assistance listing of the grants changed between fiscal years on USAspending.gov. Every fiscal year 2024 and 2025 grant loaded carries 20.106; the fiscal year 2026 grants carry 20.116, 20.117 or 20.118. A search by one listing loses whole years, so records are looked up by ID only.
- Some state block grant records do name the airport and the runway (96 and 53 of 820). So a runway can be funded through a block grant and still be found, as Ennis, Texas (F41) 16/34 is.
- The sentences of a record are not in the order of the FAA work items, and a record can give more feet of work than the runway it names is long, or call an asphalt runway concrete.
- A record can say what the grant pays for: "THIS GRANT FUNDS PHASE 1, WHICH CONSISTS OF DESIGN", or "THE ACQUISITION OF 3.67 ACRES". 1,501 of the 2,758 records have such a phase sentence.

## Terms of the data

These are publications of US federal agencies: the FAA publishes the airport data and the grant histories, and the Treasury publishes USAspending.gov, where the FAA files the award records. The pages above state no licence for the files, and this project claims none beyond that. The store, the copy of the award records and the slice for the live page are derived from these sources. The MIT licence in this repository covers the code only. Please check the pages yourself before you reuse the data.

## Reports quoted in the README

| Year | Body | Report | Link |
|---|---|---|---|
| 1982 | US General Accounting Office | CED-82-104, "Runways at Small Airports Are Deteriorating Because of Deferred Maintenance" | https://www.gao.gov/products/ced-82-104 |
| 1998 | US General Accounting Office | GAO/RCED-98-226, "Airfield Pavement: Keeping Nation's Runways in Good Condition Could Require Substantially Higher Spending", executive summary | https://www.govinfo.gov/content/pkg/GAOREPORTS-RCED-98-226/pdf/GAOREPORTS-RCED-98-226.pdf |
| 2021 | US Department of Transportation, Office of Inspector General | AV2021017, 10 February 2021, "Gaps in FAA's Oversight of the AIP State Block Grant Program Contribute to Adherence Issues and Increase Risks", under "What We Found" | https://www.oig.dot.gov/sites/default/files/FAA%20Oversight%20of%20the%20AIP%20State%20Block%20Grant%20Program%20Final%20Report%20-%2002.10.2021.pdf |
| 2024 | Federal Aviation Administration | National Plan of Integrated Airport Systems 2025-2029, narrative, under Rehabilitation/Reconstruction | https://www.faa.gov/sites/faa.gov/files/airports/planning_capacity/npias/current/ARP-NPIAS-2025-2029-Narrative.pdf |

Each quotation was read at its source on 27 November 2026.
