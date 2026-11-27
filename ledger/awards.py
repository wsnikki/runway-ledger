"""The second source: one USAspending.gov award record per FAA grant, looked up by ID.

The FAA grant file says "Rehabilitate Runway" and never names the runway. USAspending.gov, the
US Treasury's spending site, holds one award record for the same grant. The FAA files its text,
and that text is written in sentences: "THIS PROJECT REHABILITATES 6,502 FEET OF EXISTING PAVED
RUNWAY 9/27 ...".

How the two join: the FAA grant number without its hyphens is the record's Award ID
(3-35-0024-045-2026 -> 33500240452026). Records are fetched by that ID, 50 at a time, from the
public API. No key and no account. The records are never filtered by assistance listing: the
listing number changed between fiscal years (20.106, then 20.116, 20.117 and 20.118), and a filter on
one of them silently loses a whole year.

Which records: one for every grant that holds a runway work item, and one for every state
block grant, because the record of a block grant is the only place that may name the airport
and the runway the money was for.

The answers are kept in one small file, data/usaspending-awards.jsonl, which is committed. So
`ledger build` gives the same graph with no network. `ledger build --refresh-awards` fetches
every record again.

Licence of the data: USAspending.gov publishes US federal spending data for public use. Its
pages state no licence for the data beyond that, and this project claims none.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

API_URL = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
API_HOME = "https://api.usaspending.gov/"
RECORD_URL = "https://www.usaspending.gov/award/%s"
LICENCE = ("US federal spending data published by the US Treasury on USAspending.gov. "
           "No licence is stated for the data beyond US federal publication.")

# Grants are assistance awards: block grants, formula grants, project grants, cooperative agreements.
AWARD_TYPES = ["02", "03", "04", "05"]
FIELDS = ["Award ID", "Recipient Name", "Description", "Start Date", "CFDA Number",
          "generated_internal_id", "Last Modified Date"]
BATCH = 50
PAUSE_SECONDS = 0.4
TRIES = 5
USER_AGENT = "runway-ledger/0.2 (open data research; Python urllib)"


class AwardError(Exception):
    """The award records could not be fetched or read. The message is written for a person."""


def fain(grant_number: str) -> str:
    """'3-35-0024-045-2026' -> '33500240452026', the Award ID on USAspending.gov."""
    return (grant_number or "").replace("-", "").strip().upper()


def record_url(record_id: str) -> str:
    """The public page of one record."""
    return RECORD_URL % record_id


def _post(payload: Dict[str, object], timeout: int = 60) -> Dict[str, object]:
    request = urllib.request.Request(
        API_URL, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _post_politely(payload: Dict[str, object], post=_post, sleep=time.sleep) -> Dict[str, object]:
    """One request, tried again with a longer wait each time the site is busy or the line drops."""
    wait = 2.0
    for attempt in range(1, TRIES + 1):
        try:
            return post(payload)
        except urllib.error.HTTPError as error:
            # 4xx other than "slow down" is our mistake; trying again cannot help.
            if error.code not in (429, 500, 502, 503, 504) or attempt == TRIES:
                raise AwardError("USAspending answered %s for %s" % (error.code, API_URL))
        except (urllib.error.URLError, OSError, ValueError) as error:
            if attempt == TRIES:
                raise AwardError("could not reach %s (%s)" % (API_URL, error))
        sleep(wait)
        wait *= 2
    raise AwardError("could not reach %s" % API_URL)


def fetch(fains: Iterable[str], say: Callable[[str], None] = lambda line: None,
          post=_post, sleep=time.sleep) -> Dict[str, Dict[str, object]]:
    """Look up award records by ID. Returns one entry per ID asked for, found or not."""
    wanted = sorted(set(fains))
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    found: Dict[str, Dict[str, object]] = {}
    for start in range(0, len(wanted), BATCH):
        batch = wanted[start:start + BATCH]
        page = 1
        while True:
            answer = _post_politely({
                "filters": {"award_type_codes": AWARD_TYPES, "award_ids": batch},
                "fields": FIELDS, "limit": 100, "page": page,
            }, post=post, sleep=sleep)
            for row in answer.get("results") or []:
                award_id = str(row.get("Award ID") or "").strip().upper()
                # The search can return a record whose ID only contains the one asked for.
                if award_id in batch and row.get("generated_internal_id"):
                    found[award_id] = {
                        "fain": award_id,
                        "id": row["generated_internal_id"],
                        "recipient": row.get("Recipient Name"),
                        "listing": row.get("CFDA Number"),
                        "start": row.get("Start Date"),
                        "modified": row.get("Last Modified Date"),
                        "description": " ".join(str(row.get("Description") or "").split()),
                        "fetched": today,
                    }
            if not (answer.get("page_metadata") or {}).get("hasNext"):
                break
            page += 1
            sleep(PAUSE_SECONDS)
        say("    award records: asked %d of %d" % (min(start + BATCH, len(wanted)), len(wanted)))
        sleep(PAUSE_SECONDS)
    for award_id in wanted:
        found.setdefault(award_id, {"fain": award_id, "id": None, "fetched": today})
    return found


def read_cache(path: Path) -> Dict[str, Dict[str, object]]:
    """The cache file as {Award ID: record}. A missing file is an empty cache."""
    path = Path(path)
    if not path.exists():
        return {}
    records: Dict[str, Dict[str, object]] = {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                row = json.loads(line)
                if number == 1 and "fain" not in row:
                    continue  # the header line
                records[row["fain"]] = row
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise AwardError("cannot read %s (%s)" % (path, error))
    return records


def write_cache(path: Path, records: Dict[str, Dict[str, object]]) -> None:
    """One header line, then one record per line in ID order, so a refresh gives a small diff."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = {
        "about": "USAspending.gov award records for the FAA grants that hold a runway work item, and for "
                 "every state block grant, looked up by Award ID (the FAA grant number without hyphens).",
        "source": API_URL,
        "record_page": RECORD_URL % "<id>",
        "licence": LICENCE,
        "records": len(records),
        "found": sum(1 for row in records.values() if row.get("id")),
    }
    part = path.with_name(path.name + ".part")
    with open(part, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(header, sort_keys=True) + "\n")
        for key in sorted(records):
            handle.write(json.dumps(records[key], sort_keys=True) + "\n")
    part.replace(path)


def load(fains: Iterable[str], cache_path: Path, refresh: bool = False, offline: bool = False,
         say: Callable[[str], None] = lambda line: None, post=_post, sleep=time.sleep):
    """Return ({Award ID: record} for the IDs asked for, a word on where they came from).

    The cache answers first. IDs it does not hold are fetched unless `offline` is set.
    `refresh` fetches every ID again.
    """
    wanted = sorted(set(fains))
    cache = read_cache(cache_path)
    missing = wanted if refresh else [award_id for award_id in wanted if award_id not in cache]
    how = "from the committed copy"
    if missing and offline:
        how = "from the committed copy; %d not in it and --offline was given" % len(missing)
    elif missing:
        fetched = fetch(missing, say=say, post=post, sleep=sleep)
        cache.update(fetched)
        # Keep only what the grants loaded ask for, so the file does not grow with old IDs.
        cache = {award_id: cache[award_id] for award_id in wanted}
        write_cache(cache_path, cache)
        how = "fetched %d from %s" % (len(missing), API_HOME)
    return {award_id: cache[award_id] for award_id in wanted if award_id in cache}, how


def checksum(path: Path) -> Optional[str]:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None
