"""The award records: the ID, the fetch in batches with a polite retry, and the committed copy.

No test here touches the network. The fetch is given a stand-in for the HTTP call.
"""

from __future__ import annotations

import json
import urllib.error

import pytest

from ledger import awards, paths


def answer(rows, more=False):
    return {"results": rows, "page_metadata": {"hasNext": more}}


def record(award_id, text="PURPOSE: X."):
    return {"Award ID": award_id, "Recipient Name": "SOMEBODY", "Description": text, "Start Date": "2026-01-01",
            "CFDA Number": "20.116", "generated_internal_id": "ASST_NON_%s_069" % award_id,
            "Last Modified Date": "2026-01-02 00:00:00"}


def test_the_award_id_is_the_grant_number_without_hyphens():
    assert awards.fain("3-35-0024-045-2026") == "33500240452026"
    assert awards.fain("3-48-SBGP-303-2026") == "348SBGP3032026"
    assert awards.record_url("ASST_NON_33500240452026_069") == "https://www.usaspending.gov/award/ASST_NON_33500240452026_069"


def test_records_are_asked_for_by_id_in_batches_of_fifty_and_never_by_listing():
    asked = []

    def post(payload):
        asked.append(payload)
        return answer([record(award_id) for award_id in payload["filters"]["award_ids"]])

    ids = ["3990001%07d" % number for number in range(120)]
    found = awards.fetch(ids, post=post, sleep=lambda seconds: None)
    assert [len(payload["filters"]["award_ids"]) for payload in asked] == [50, 50, 20]
    assert len(found) == 120 and all(row["id"] for row in found.values())
    for payload in asked:
        # The assistance listing changed between years; a filter on it would lose a whole year.
        assert set(payload["filters"]) == {"award_type_codes", "award_ids"}
        assert "Description" in payload["fields"]


def test_an_id_with_no_record_is_kept_as_not_found():
    found = awards.fetch(["A", "B"], post=lambda payload: answer([record("A")]), sleep=lambda seconds: None)
    assert found["A"]["id"] == "ASST_NON_A_069"
    assert found["B"]["id"] is None


def test_a_record_whose_id_only_contains_the_one_asked_for_is_dropped():
    found = awards.fetch(["3350024045"], post=lambda payload: answer([record("33500240452026")]), sleep=lambda seconds: None)
    assert found == {"3350024045": {"fain": "3350024045", "id": None, "fetched": found["3350024045"]["fetched"]}}


def test_the_description_is_kept_with_single_spaces():
    found = awards.fetch(["A"], post=lambda payload: answer([record("A", "PURPOSE:  X.   Y. ")]), sleep=lambda seconds: None)
    assert found["A"]["description"] == "PURPOSE: X. Y."


def test_a_busy_site_is_asked_again_with_a_longer_wait():
    calls, waits = [], []

    def post(payload):
        calls.append(1)
        if len(calls) < 3:
            raise urllib.error.HTTPError(awards.API_URL, 429, "slow down", None, None)
        return answer([record("A")])

    found = awards.fetch(["A"], post=post, sleep=waits.append)
    assert found["A"]["id"] and len(calls) == 3
    assert waits[:2] == [2.0, 4.0]


def test_a_refused_request_is_not_asked_again():
    calls = []

    def post(payload):
        calls.append(1)
        raise urllib.error.HTTPError(awards.API_URL, 400, "bad request", None, None)

    with pytest.raises(awards.AwardError, match="400"):
        awards.fetch(["A"], post=post, sleep=lambda seconds: None)
    assert len(calls) == 1


def test_a_second_page_is_read(tmp_path):
    pages = [answer([record("A")], more=True), answer([record("B")])]
    found = awards.fetch(["A", "B"], post=lambda payload: pages.pop(0), sleep=lambda seconds: None)
    assert found["A"]["id"] and found["B"]["id"]


def test_the_copy_on_disk_is_written_in_id_order_and_read_back(tmp_path):
    path = tmp_path / "awards.jsonl"
    records = {"B": {"fain": "B", "id": None, "fetched": "2026-11-27"},
               "A": {"fain": "A", "id": "ASST_NON_A_069", "description": "PURPOSE: X.", "fetched": "2026-11-27"}}
    awards.write_cache(path, records)
    lines = path.read_text().splitlines()
    header = json.loads(lines[0])
    assert header["records"] == 2 and header["found"] == 1
    assert "No licence is stated" in header["licence"]
    assert [json.loads(line)["fain"] for line in lines[1:]] == ["A", "B"]
    assert awards.read_cache(path) == records


def test_the_copy_answers_first_and_nothing_is_fetched_offline(tmp_path):
    path = tmp_path / "awards.jsonl"
    awards.write_cache(path, {"A": {"fain": "A", "id": "ASST_NON_A_069", "description": "X", "fetched": "2026-11-27"}})
    before = path.read_bytes()

    def no_network(payload):
        raise AssertionError("the network must not be used")

    found, how = awards.load(["A"], path, post=no_network, sleep=lambda seconds: None)
    assert found["A"]["id"] and how == "from the committed copy"
    # An ID the copy does not hold stays unknown when offline; the file is not touched.
    found, how = awards.load(["A", "B"], path, offline=True, post=no_network, sleep=lambda seconds: None)
    assert set(found) == {"A"} and "--offline" in how
    assert path.read_bytes() == before


def test_a_missing_id_is_fetched_and_added_to_the_copy(tmp_path):
    path = tmp_path / "awards.jsonl"
    awards.write_cache(path, {"A": {"fain": "A", "id": "ASST_NON_A_069", "description": "X", "fetched": "2026-11-27"}})
    asked = []

    def post(payload):
        asked.append(payload["filters"]["award_ids"])
        return answer([record("B")])

    found, how = awards.load(["A", "B"], path, post=post, sleep=lambda seconds: None)
    assert asked == [["B"]] and how.startswith("fetched 1 from")
    assert set(awards.read_cache(path)) == {"A", "B"}


def test_a_refresh_fetches_every_record_again(tmp_path):
    path = tmp_path / "awards.jsonl"
    awards.write_cache(path, {"A": {"fain": "A", "id": "ASST_NON_A_069", "description": "OLD", "fetched": "2026-11-27"}})
    found, how = awards.load(["A"], path, refresh=True, post=lambda payload: answer([record("A", "NEW")]), sleep=lambda seconds: None)
    assert found["A"]["description"] == "NEW"
    assert awards.read_cache(path)["A"]["description"] == "NEW"


def test_the_committed_copy_holds_the_known_examples():
    """The copy in the repository, read as a file: the three records the plan checked by hand."""
    if not paths.AWARDS.exists():
        pytest.skip("data/usaspending-awards.jsonl is not here")
    records = awards.read_cache(paths.AWARDS)
    las_cruces = records["33500240452026"]
    assert las_cruces["id"] == "ASST_NON_33500240452026_069"
    assert "RECONSTRUCTS 6,069 FEET OF EXISTING PAVED RUNWAY 8/26" in las_cruces["description"]
    assert "THIS GRANT FUNDS PHASE 1, WHICH CONSISTS OF DESIGN" in las_cruces["description"]
    assert "RUNWAY 12/30" in records["33500240402024"]["description"]
    assert "RUNWAY 18/36" in records["30600090142026"]["description"]
    # Both assistance listings are there: nothing was filtered by listing.
    assert {row.get("listing") for row in records.values() if row.get("id")} >= {"20.106", "20.116", "20.117"}
    assert paths.AWARDS.stat().st_size < 5 * 1024 * 1024
