"""The FAA sources and how to fetch them.

Two sources, both published by the US Federal Aviation Administration (FAA):

* NASR 28-day subscription, airport CSV set. One zip per data cycle.
* FAA airport grant histories (AIP and the infrastructure-law programmes in the same file).
  One Excel file per fiscal year.

Downloads are kept in ``data/raw`` and reused. Nothing here needs a key.
The third source, USAspending.gov award records, is in ``ledger/awards.py``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import re
import struct
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

NASR_INDEX = "https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/"
APT_CSV_URL = "https://nfdc.faa.gov/webContent/28DaySub/extra/{stamp}_APT_CSV.zip"
FULL_ARCHIVE_URL = "https://nfdc.faa.gov/webContent/28DaySub/28DaySubscription_Effective_{date}.zip"

GRANT_INDEX = "https://www.faa.gov/airports/aip/grant_histories"
GRANT_URLS = {
    2024: "https://www.faa.gov/sites/faa.gov/files/2024-10/FY2024-AIP-grants.xlsx",
    2025: "https://www.faa.gov/sites/faa.gov/files/2025-11/FY_2025_AIP_Grants.xlsx",
    2026: "https://www.faa.gov/sites/faa.gov/files/2026-11/FY2026-AIP-grants.xlsx",
}

# The cycles loaded by default. The last one is "now"; the others make "what changed" real:
# the cycle before, the same month one year back, and the oldest archive on the FAA index.
DEFAULT_CYCLES = ("2024-10-31", "2025-11-27", "2026-10-29", "2026-11-26")
DEFAULT_YEARS = (2024, 2025, 2026)

# The only files of the airport set that the ledger reads. APT_RMK holds the inspector's remarks.
APT_MEMBERS = ("APT_BASE.csv", "APT_RWY.csv", "APT_CON.csv", "APT_RMK.csv")

USER_AGENT = "runway-ledger/0.2 (open data research; Python urllib)"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class SourceError(Exception):
    """A source could not be fetched. The message is written for a person."""


def cycle_stamp(cycle: str) -> str:
    """'2026-11-26' -> '26_Nov_2026', the way the FAA names its CSV files."""
    day = dt.date.fromisoformat(cycle)
    return "%02d_%s_%d" % (day.day, MONTHS[day.month - 1], day.year)


def cycle_url(cycle: str) -> str:
    return APT_CSV_URL.format(stamp=cycle_stamp(cycle))


def full_archive_url(cycle: str) -> str:
    return FULL_ARCHIVE_URL.format(date=cycle)


def cycle_file(raw_dir: Path, cycle: str) -> Path:
    return Path(raw_dir) / ("%s_APT_CSV.zip" % cycle_stamp(cycle))


def grant_file(raw_dir: Path, year: int) -> Path:
    return Path(raw_dir) / ("FY%d-AIP-grants.xlsx" % year)


def _open(url: str, byte_range: Optional[Tuple[int, int]] = None, timeout: int = 120):
    headers = {"User-Agent": USER_AGENT}
    if byte_range is not None:
        headers["Range"] = "bytes=%d-%d" % byte_range
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)


def _is_zip(path: Path) -> bool:
    """Zip and xlsx files both start with 'PK'. An error page does not."""
    try:
        with open(path, "rb") as handle:
            return handle.read(2) == b"PK"
    except OSError:
        return False


def download(url: str, dest: Path) -> Path:
    """Fetch one file. Reuses a good copy already on disk."""
    dest = Path(dest)
    if dest.exists() and _is_zip(dest):
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    try:
        with _open(url) as response, open(part, "wb") as out:
            while True:
                block = response.read(1 << 16)
                if not block:
                    break
                out.write(block)
    except (urllib.error.URLError, OSError) as error:
        part.unlink(missing_ok=True)
        raise SourceError("could not download %s (%s)" % (url, error))
    if not _is_zip(part):
        part.unlink(missing_ok=True)
        raise SourceError("%s did not return a zip or Excel file" % url)
    part.replace(dest)
    return dest


class _RangeFile(io.RawIOBase):
    """A read-only window on a remote file, fetched with HTTP range requests."""

    def __init__(self, url: str, base: int = 0, size: Optional[int] = None):
        super().__init__()
        self.url = url
        self.base = base
        self.pos = 0
        if size is None:
            with _open(url, (0, 0)) as response:
                size = int(response.headers["Content-Range"].split("/")[1])
        self.size = size

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            self.pos = offset
        elif whence == io.SEEK_CUR:
            self.pos += offset
        else:
            self.pos = self.size + offset
        return self.pos

    def readinto(self, buffer) -> int:
        count = min(len(buffer), self.size - self.pos)
        if count <= 0:
            return 0
        start = self.base + self.pos
        with _open(self.url, (start, start + count - 1)) as response:
            data = response.read()
        buffer[: len(data)] = data
        self.pos += len(data)
        return len(data)


def fetch_cycle_from_full_archive(cycle: str, dest: Path) -> Path:
    """Read the airport CSV files out of the FAA's full archive of one cycle.

    The full archive is about 250 MB. It holds ``CSV_Data/<stamp>_CSV.zip``, stored without
    compression, and that inner zip holds the same APT_*.csv files as the small airport set.
    Range requests fetch only the four files the ledger reads (a few MB).
    """
    url = full_archive_url(cycle)
    inner_name = "CSV_Data/%s_CSV.zip" % cycle_stamp(cycle)
    try:
        remote = _RangeFile(url)
        outer = zipfile.ZipFile(io.BufferedReader(remote, 1 << 16))
        info = outer.getinfo(inner_name)
        if info.compress_type != zipfile.ZIP_STORED:
            raise SourceError("%s is compressed inside %s; cannot read it by range" % (inner_name, url))
        remote.seek(info.header_offset)
        header = remote.read(30)
        name_length, extra_length = struct.unpack("<HH", header[26:30])
        start = info.header_offset + 30 + name_length + extra_length
        window = _RangeFile(url, base=start, size=info.compress_size)
        inner = zipfile.ZipFile(io.BufferedReader(window, 1 << 20))
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as out:
            for member in APT_MEMBERS:
                out.writestr(member, inner.read(member))
        part.replace(dest)
        return dest
    except (urllib.error.URLError, OSError, KeyError, zipfile.BadZipFile, ValueError, TypeError) as error:
        raise SourceError("could not read %s from the full archive %s (%s)" % (inner_name, url, error))


def fetch_cycle(cycle: str, raw_dir: Path, offline: bool = False) -> Tuple[Path, str]:
    """Return the airport CSV zip of one cycle and a word on where it came from."""
    dest = cycle_file(raw_dir, cycle)
    if dest.exists() and _is_zip(dest):
        return dest, "already in data/raw"
    if offline:
        raise SourceError("%s is not in %s and --offline was given" % (dest.name, raw_dir))
    try:
        download(cycle_url(cycle), dest)
        return dest, "downloaded %s" % cycle_url(cycle)
    except SourceError as first:
        try:
            fetch_cycle_from_full_archive(cycle, dest)
            return dest, "read from the full archive %s" % full_archive_url(cycle)
        except SourceError as second:
            raise SourceError("%s; and %s" % (first, second))


def find_grant_url(year: int) -> str:
    """Look up the Excel link of a fiscal year on the FAA grant history page."""
    page = "%s/%d" % (GRANT_INDEX, year)
    try:
        with _open(page) as response:
            html = response.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as error:
        raise SourceError("could not open %s (%s)" % (page, error))
    links = re.findall(r'href="([^"]+\.xlsx)"', html)
    if not links:
        raise SourceError("no Excel link found on %s" % page)
    link = links[0]
    return link if link.startswith("http") else "https://www.faa.gov" + link


def fetch_grants(year: int, raw_dir: Path, offline: bool = False) -> Tuple[Path, str]:
    """Return the AIP grant workbook of one fiscal year and a word on where it came from."""
    dest = grant_file(raw_dir, year)
    if dest.exists() and _is_zip(dest):
        return dest, "already in data/raw"
    if offline:
        raise SourceError("%s is not in %s and --offline was given" % (dest.name, raw_dir))
    url = GRANT_URLS.get(year) or find_grant_url(year)
    try:
        download(url, dest)
    except SourceError:
        fallback = find_grant_url(year)
        if fallback == url:
            raise
        url = fallback
        download(url, dest)
    return dest, "downloaded %s" % url


def file_facts(path: Path) -> Dict[str, object]:
    """What a SourceFile node says about one file on disk: its checksum, size and fetch time.

    The fetch time is the time the file was last written on this machine, in UTC."""
    path = Path(path)
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    stat = path.stat()
    fetched = dt.datetime.fromtimestamp(stat.st_mtime, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"sha256": digest.hexdigest(), "bytes": stat.st_size, "fetched": fetched}


def parse_cycles(text: Optional[str]) -> List[str]:
    """'2026-10-29,2026-11-26' -> sorted list of ISO dates, oldest first."""
    if not text:
        return list(DEFAULT_CYCLES)
    cycles = sorted({dt.date.fromisoformat(part.strip()).isoformat() for part in text.split(",") if part.strip()})
    if not cycles:
        raise ValueError("no cycle dates given")
    return cycles


def parse_years(text: Optional[str]) -> List[int]:
    if not text:
        return list(DEFAULT_YEARS)
    return sorted({int(part) for part in text.split(",") if part.strip()})
