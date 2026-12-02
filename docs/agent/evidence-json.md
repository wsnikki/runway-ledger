# The JSON an agent gets

Three shapes. Each has a `format` field with a name and a number. A change of shape changes
the number. Tests in `tests/test_agent.py` hold the keys listed here.

All three are read-only answers from `runway-ledger.rl`. "The award record" is the record of
a grant on USAspending.gov.

## `runway-ledger/evidence/2`

From `ledger evidence <airport> <runway> --json` and from the tool `why_flagged`.

```bash
ledger evidence APV 08/26 --json
```

| Key | What it holds |
|---|---|
| `format` | `runway-ledger/evidence/2`. Number 2 added `record_pays_for` to each entry of `money`. |
| `verdict` | One or two sentences: what the graph can say about this runway. The same first line as `ledger why`. |
| `airport` | `code`, `icao`, `name`, `city`, `state`, `key`, `public_use`, `in_national_plan`, `state_block_grant_state`, `owners`, and `runways_today`: each runway on the register today with its `last_reported` grade. |
| `runway` | `runway` (08/26), `key`, `length_ft`, `width_ft`, `surface`, `paved`, `role`, `closed`, `on_register_today`, `last_reported`. |
| `readings` | One per FAA cycle loaded, oldest first: `cycle`, `grade`, `inspected`, `remark`, `latest`. |
| `money` | Three lists, never mixed: `funds`, `may_fund`, `ruled_out`. One entry per work item. See below. |
| `counts` | `funds`, `may_fund`, `ruled_out`: the length of each list. `work_items_not_on_a_runway`, `grants_for_the_airport`. |
| `grant_years_loaded` | The fiscal years in the store. A grant outside them is not seen. |
| `findings` | One per finding about the runway, its airport or its owner: `rule`, `name`, `at`, `about`, `subject`, `detail`, `says`, `key`. |
| `may_claim` | For each of the three link kinds, the sentence you may say. |
| `limits` | Four lines to keep in mind. |

**One entry of `money`**

| Key | In | What it holds |
|---|---|---|
| `grant`, `fiscal_year`, `awarded`, `grant_usd`, `recipient`, `state_block_grant` | all | The grant. The amount is for the whole grant. |
| `work_item`, `work`, `on_runway_surface` | all | The key of the WorkItem node, its text in the FAA file, and whether it is work on the runway surface. |
| `record`, `record_url`, `record_phases`, `record_pays_for`, `design_only` | all | The award record: its id, its page on USAspending.gov, its phase sentences, and what they say the grant pays for: `design`, `environmental study`, `construction`, `land acquisition`, `other`, or null when the record has no phase sentence. `design_only` is true when that is `design`. `record` is null when no record was found. |
| `sentences` | all | The quoted sentences linked to this work item. May be empty. |
| `basis`, `rule` | `funds` | `item sentence`, `grant text` or `only runway`, and the verdict rule that made the link (V2, V3, V4). |
| `rule`, `funds_instead` | `ruled_out` | The verdict rule (V5), and the runways the work item does fund. |
| `candidates`, `why_open` | `may_fund` | How many runways are candidates, and one sentence on why none is settled. |

**One sentence: the quote and its address**

| Key | What it holds |
|---|---|
| `quote` | The sentence, as written in the award record. |
| `names` | The runways of the register it names, as the register writes them (04/22). |
| `as_written` | The designators as the sentence writes them (4/22). |
| `not_on_register` | Designators in the sentence that no cycle loaded lists for the airport. |
| `matched_to_item_by` | The basis rule V1 gave the link from the work item to this sentence. `item sentence`: the sentence is about this work. `grant text`: it is another sentence of the same record. |
| `mention` | The key of the Mention node: the record id, `#`, the position of the sentence. |
| `record`, `record_url` | The award record and its page. |

When the airport or runway is not found: `{"format": ..., "error": "..."}` and exit code 1.
The tool `why_flagged` gives `{"format": ..., "found": false, "answer": "..."}` instead.

## `runway-ledger/which-runway/2`

From the tool `which_runway`.

| Key | What it holds |
|---|---|
| `format`, `found` | The name of the shape. `found` is false when the grant number is not in the store; then `grants_that_start_the_same` lists near numbers. |
| `answer` | The answer in plain words. It starts with `FUNDS ...`, or with `The record does not say which runway.`, or says the grant pays for no runway work. |
| `grant`, `fiscal_year`, `awarded`, `grant_usd`, `project_summary`, `recipient` | The grant, from the FAA file. |
| `airport`, `airport_name` | The airport the FAA file names. Null for a state block grant. |
| `block_grant`, `state`, `record_names_airports` | For a state block grant: the state, and the airports its award record names, if any. |
| `record`, `record_url`, `phases`, `pays_for`, `design_only` | The award record, its phase sentences, and what they say the grant pays for (see above). Number 2 added `pays_for`. |
| `runway_work_items` | One per work item on a runway: `work_item`, `work`, `on_runway_surface`, `answer`, `sentences`, and three lists `funds`, `may_fund`, `ruled_out`. Each link has `airport`, `runway`, `last_reported`; a `funds` link also has `basis` and `rule`; a `ruled_out` link has `rule`. |
| `other_work` | The text of the work items that are not on a runway. |
| `may_claim` | As above. |

## `runway-ledger/ruled-out/1`

From the tool `ruled_out`.

| Key | What it holds |
|---|---|
| `format`, `found` | The name of the shape, and whether the airport was found. |
| `answer` | How many RULED_OUT links the airport has and on which runways. With none, it says that this is not a statement about money. |
| `airport` | `code`, `name`, `state`, `state_block_grant_state`. |
| `runways_today` | Each runway on the register today: `runway`, `last_reported`, `ruled_out_links`, `findings` (rule ids). |
| `ruled_out` | One per link: `runway`, `work_item`, `work`, `grant`, `fiscal_year`, `grant_usd`, `rule`, `record`, `record_url`, `funds_instead`, and `sentences` (the work item's own sentences, which name the other runway). |
| `may_claim` | The sentence you may say from a RULED_OUT link. |
