"""The key of the agent measure, worked out from the raw public files only (never from the graph).

    python docs/agent/measure/key.py ARM_A_FOLDER

Run in the repository folder after `ledger build` has downloaded data/raw/. It writes the folder
arm A gets (the runway and airport CSV files of 26 Nov 2026, the grant workbooks saved as CSV,
the award records, the block grant states, GUIDE.md), then prints the facts each answer is held to.
"""
import csv
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "data" / "raw"
KEEP = ["State", "City", "Worksite", "LocID", "Sponsor", "Grant Number", "Award Date", "Project Summary"]


def make_folder(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(RAW / "26_Nov_2026_APT_CSV.zip") as z:
        for name in ("APT_RWY.csv", "APT_BASE.csv"):
            (out / name).write_bytes(z.read(name))
    for year in (2024, 2025, 2026):
        rows = list(openpyxl.load_workbook(RAW / ("FY%d-AIP-grants.xlsx" % year), read_only=True,
                                           data_only=True).worksheets[0].iter_rows(values_only=True))
        head = next(i for i, r in enumerate(rows) if r and r[0] == "State")
        names = [str(c).strip() if c else "" for c in rows[head]]
        idx = [names.index(k) for k in KEEP]
        with open(out / ("FY%d-AIP-grants.csv" % year), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(KEEP)
            for r in rows[head + 1:]:
                if r and r[idx[5]]:
                    w.writerow(["" if r[i] is None else (r[i].date().isoformat() if hasattr(r[i], "date") else r[i])
                                for i in idx])
    for name in ("usaspending-awards.jsonl", "state-block-grant-states.yaml"):
        shutil.copy(ROOT / "data" / name, out / name)
    shutil.copy(Path(__file__).with_name("GUIDE.md"), out / "GUIDE.md")


def facts(out: Path) -> None:
    runways = [r for r in csv.DictReader(open(out / "APT_RWY.csv"))]
    grants = [r for y in (2024, 2025, 2026) for r in csv.DictReader(open(out / ("FY%d-AIP-grants.csv" % y)))]
    awards = {}
    for line in open(out / "usaspending-awards.jsonl"):
        d = json.loads(line)
        if "fain" in d:
            awards[d["fain"]] = d.get("description") or ""
    blocks = open(out / "state-block-grant-states.yaml").read()

    def airport(code):
        print("  runways today:", [(r["RWY_ID"], r["RWY_LEN"], r["COND"]) for r in runways if r["ARPT_ID"] == code])
        for g in grants:
            if g["LocID"] == code:
                text = awards.get(g["Grant Number"].replace("-", ""), "")
                print("  grant", g["Grant Number"], "|", g["Project Summary"], "| runways named:",
                      sorted(set(re.findall(r"RUNWAY (\d+/\d+)", text))) if text else "no award record")
                for s in re.split(r"(?<=\.) ", text):
                    if re.search(r"RUNWAY \d+/\d+", s):
                        print("     ", s)

    for n, code in enumerate(["LRU", "APV", "LNK", "ARM", "RDD", "CDA", "GRN"], 1):
        print("Q%d %s" % (n, code))
        airport(code)
    print("Q4 Texas in the block grant list:", "code: TX" in blocks)
    print("Q6 Vermont in the block grant list:", "code: VT" in blocks)
    for g in grants:
        if g["State"] == "VT" and g["LocID"].startswith("*"):
            text = awards.get(g["Grant Number"].replace("-", ""), "")
            print("Q6 statewide grant", g["Grant Number"], "runways named:", sorted(set(re.findall(r"RUNWAY (\d+/\d+)", text))),
                  "| 3,302 FEET:", "3,302 FEET" in text, "| LYNDONVILLE:", "LYNDONVILLE" in text)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    make_folder(folder)
    facts(folder)
