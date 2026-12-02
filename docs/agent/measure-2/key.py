"""The key of the second agent measure, worked out from the raw public files only (never from the graph).

    python docs/agent/measure-2/key.py ARM_A_FOLDER

Run in the repository folder after `ledger build` has downloaded data/raw/. It writes the folder
arm A gets (the runway and airport CSV files of all four FAA cycles, the grant workbooks saved as
CSV with their total amount, the award records, the block grant states, GUIDE.md), then prints
the facts each answer is held to.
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
KEEP = ["State", "City", "Worksite", "LocID", "Sponsor", "Grant Number", "Award Date", "Total Amount",
        "Project Summary"]
CYCLES = {"2024-10-31": "31_Oct_2024", "2025-11-27": "27_Nov_2025", "2026-10-29": "29_Oct_2026",
          "2026-11-26": "26_Nov_2026"}
BASE = ["SITE_NO", "SITE_TYPE_CODE", "STATE_CODE", "ARPT_ID", "CITY", "ARPT_NAME", "FACILITY_USE_CODE",
        "LAST_INSPECTION"]
RWY = ["SITE_NO", "SITE_TYPE_CODE", "ARPT_ID", "RWY_ID", "RWY_LEN", "RWY_WIDTH", "SURFACE_TYPE_CODE", "COND"]


def make_folder(out: Path) -> None:
    for cycle, stem in CYCLES.items():
        folder = out / "register" / cycle
        folder.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(RAW / ("%s_APT_CSV.zip" % stem)) as z:
            for name, cols in (("APT_BASE.csv", BASE), ("APT_RWY.csv", RWY)):
                rows = csv.DictReader(z.read(name).decode("latin-1").splitlines())
                with open(folder / name, "w", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(cols)
                    for r in rows:
                        w.writerow([" ".join((r.get(c) or "").split()) for c in cols])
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
    base = {c: {r["ARPT_ID"]: r for r in csv.DictReader(open(out / "register" / c / "APT_BASE.csv"))} for c in CYCLES}
    rwys = {c: list(csv.DictReader(open(out / "register" / c / "APT_RWY.csv"))) for c in CYCLES}
    grants = [r for y in (2024, 2025, 2026) for r in csv.DictReader(open(out / ("FY%d-AIP-grants.csv" % y)))]
    awards = {}
    for line in open(out / "usaspending-awards.jsonl"):
        d = json.loads(line)
        if "fain" in d:
            awards[d["fain"]] = d.get("description") or ""

    def sentences(text):
        return [s.strip() for s in re.split(r"(?<=\.) ", text) if s.strip()]

    def register(code):
        for c in CYCLES:
            b = base[c].get(code)
            print("  %s inspected %s:" % (c, b["LAST_INSPECTION"] if b else "-"),
                  [(r["RWY_ID"], r["RWY_LEN"], r["COND"]) for r in rwys[c] if r["ARPT_ID"] == code])

    def money(code=None, grep=None):
        for g in grants:
            text = awards.get(g["Grant Number"].replace("-", ""))
            if (code and g["LocID"] == code) or (grep and text and grep in text):
                print("  grant %s %s $%s | %s | record: %s" % (g["Grant Number"], g["LocID"], g["Total Amount"],
                                                             g["Project Summary"], "yes" if text else "none"))
                for s in sentences(text or ""):
                    if re.search(r"RUNWAY \d|FUNDS|INCLUDES FUNDING FOR", s):
                        print("      ", s[:220])

    for n, (code, grep) in enumerate([("BDN", None), ("K68", None), ("94K", "CASSVILLE"), ("SAT", None),
                                      ("M40", None), ("ADH", None), ("FLO", None), ("LNK", None),
                                      ("APV", None), ("TYS", None)], 1):
        print("Q%d %s" % (n, code))
        register(code)
        money(None if grep else code, grep)
    blocks = open(out / "state-block-grant-states.yaml").read()
    print("Missouri in the block grant list:", "code: MO" in blocks)
    print("94K in any FAA grant file:", any(g["LocID"] == "94K" for g in grants))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    make_folder(folder)
    facts(folder)
