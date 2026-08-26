# Issues: CharacterQuilt campaign completeness audit

Customer (from `fixtures/customer_report.txt`): CharacterQuilt reported the campaign
"finished"; the customer does not believe the number and does not trust the check that
agreed with it. By hand they see (a) companies coming back twice, (b) creative not in the
brand they picked, (c) entries they cannot tell apart as one customer or two, and (d) a
rerun that never returned.

The starter's own tools agree with the customer's suspicion once you read them:

- `make demo` says `rows campaigned = 214` (page_size 10/25) but `211` at page_size 100.
  The answer is not invariant under paging.
- `make demo` says `distinct company_id in plan = 204`, but 6 of the uploaded rows have
  **no** `company_id` at all, so the plan can only reach 204 by collapsing six different
  companies into one `"None"` entity.
- `make demo` shows `deliverables by brand kit` splitting between `brand-kit-meridian-2026`
  (820) and `brand-kit-2019-legacy` (36) even though the request explicitly selected
  `brand-kit-meridian-2026`.
- `make audit` section B returns `true` for a plan where **one company is campaigned twice**
  and for a plan where **every brand kit is wrong**. The shipped check cannot see either.
- `make audit` section A shows three paging shapes (`StallingLoader`, `CyclingLoader`,
  `TruncatedWithoutCursorLoader`) only failing because they hit a page-budget `RuntimeError`,
  and two (`SilentlyShortLoader`, `ReorderingLoader`) returning a plausible-looking plan on
  data that is wrong.

## Root causes (each tied to a named complaint)

### RC-1. The plan never builds a global company identity; it dedupes per page and stringifies `None`.
`src/repair_lab.py::_collapse_page` collapses duplicate rows **within one page** only, and
keys on `str(row["company_id"])`. Consequences:

- A company that spans two pages is delivered twice (its two rows each survive their own
  page's collapse). This is `companies came back twice`.
- `str(None)` is the literal `"None"`. Six genuinely distinct companies with no
  `company_id` (Halverson Freight, Pell & Sons Ironworks, Cobalt Ridge Dental, Northgate
  Tutoring, Riverbend Cold Storage, Aster Point Realty) all collapse into one `"None"`
  entity. The second list's two `""`-id rows ("Unresolved Import A/B") do the same. This is
  `entries I cannot tell apart`.
- Because dedupe is per-page, the result depends on `page_size` (214 vs 211): the plan is
  not a stable function of the upload.

### RC-2. The plan honors stale account-level overrides over the request's selected kit.
`src/repair_lab.py::_make_deliverables` picks `account.get("saved_brand_kit_id",
brand_kit_id)` and `account.get("saved_template_id", template_id)`. Nine accounts carry
`saved_brand_kit_id = "brand-kit-2019-legacy"` / `saved_template_id = "template-legacy-blast"`,
so 36 deliverables (9 companies x 4 assets) are built with the legacy kit and template
instead of the selected `brand-kit-meridian-2026` / `template-abm-q3`. This is `creative is
not in the brand we picked`. The request is the contract; the saved values are stale.

### RC-3. The coverage check proves internal consistency, not correspondence to the upload.
`src/repair_lab.py::evaluate_campaign_coverage` only asserts that every `source_row_id`
already listed in the plan has the four asset types, and that `plan["complete"] is True`.
It never:

- compares the campaigned set of companies against the uploaded list's logical companies,
- checks for a company campaigned more than once,
- checks `brand_kit_id` / `template_id`,
- checks whether the read was actually complete.

So a plan that silently skipped ~a fifth of the companies (page_size=100, or
`SilentlyShortLoader`) still passes; a duplicated company passes; a wrong brand kit passes.
This is `I do not trust the check that agreed with it`.

### RC-4. The pagination loop validates neither termination nor safety.
`build_campaign_plan` loops `while page.truncated` and blindly follows `next_cursor`. A
stall (`StallingLoader`), a wrap (`CyclingLoader`), or truncated-with-no-cursor
(`TruncatedWithoutCursorLoader`) runs to page-budget exhaustion and raises a generic
`RuntimeError`. There is no monotonic-cursor check, no "truncated but no cursor" refusal,
and no distinction between "read cleanly" and "this looks finished but is wrong." The
stall is `a rerun that never came back`.

## The thing that looks like a bug but is not the bug

`ReorderingLoader` returns a real page of real rows on every call, terminates, and reports
`complete: True` with ordinary-looking totals (213 rows, 161 companies). It is not broken.
It faithfully replays **offset pagination over a result set with no stable total ordering**.
The defect is the plan and the check assuming offset pagination is stable: when the ordering
shifts between pages, you get silent duplicates **and** silent omissions, and (as the pagination
consensus states) client-side deduplication cannot recover an omitted row. The honest outcome
is to refuse to publish a "complete" result for it, not to "fix" the loader.

## What "complete" must mean (precise, so a check can enforce it)

A campaign is COMPLETE for an uploaded list iff all six hold:

1. **Verifiable read.** Pagination terminated via a strictly-advancing monotonic cursor and
   no truncated-without-cursor condition. Otherwise the campaign refuses to publish.
2. **Exact coverage.** The set of logical companies in the plan equals the set derived from
   the upload. No missing, no extra.
3. **Uniqueness.** Each logical company is campaigned exactly once (exactly one deliverable
   per required asset type). No company repeated.
4. **Asset completeness.** Every company has all four required asset types.
5. **Brand/template fidelity.** Every deliverable uses the request's selected brand kit and
   template (never a stale saved_* override).
6. **Traceability.** Every deliverable's `source_row_id` maps to a real uploaded row.

### Identity rule for "logical company" (decided and defended)

- A non-empty `company_id` is the authoritative entity key. Rows sharing it are **one**
  logical company regardless of name casing or "Inc" suffix.
- A row with no/empty `company_id` is its **own** entity, keyed by its own row id. It is
  never merged with anything else. (6 target rows -> 6 companies; 2 second-list rows -> 2.)
- Distinct `company_id`s stay distinct even when they share a domain. `domain` is present
  on every row and is **deliberately not identity**. Four target domains map to two
  non-empty ids: three are parent/EMEA (Northwind Energy, Sable Fitness, Tessellate
  Capital). The fourth is `copperline-group.example` (Copperline Group vs Copperline
  Energy), which is not an EMEA suffix. That pair looks like a rename or a data-entry
  error. The rule still treats them as two customers. Do not invent a merge.

**Result:**

| List | raw rows | distinct non-empty company_id | company-id-less rows | LOGICAL companies |
|---|---|---|---|---|
| `target_accounts.json` | 223 | 203 | 6 | **209** |
| `second_list.json` | 115 | 97 | 2 | **99** |

Why not a neighbour: 223 (raw rows, ignores duplicates and nulls); 204 (naive
`str(company_id)` set, which wrongly merges the 6 company-id-less rows into `"None"`); 221
(distinct names, so "Alder Health" / "ALDER HEALTH" are the same account); 203 (drops the 6
company-id-less rows entirely). 209 and 99 are the counts that follow from the identity rule
above.

## Fix plan (root-cause, not symptom)

- **F1 (RC-1)** introduce `entity_key(row)`; dedupe globally across the whole read so the
  result is page_size-invariant and the 6 company-id-less rows stay distinct.
- **F2 (RC-2)** deliver against the request's selected `brand_kit_id` / `template_id` only.
- **F3 (RC-3)** rewrite `evaluate_campaign_coverage` to be source-grounded (coverage,
  uniqueness, asset completeness, brand/template fidelity, traceability).
- **F4 (RC-4)** validate cursor monotonicity + termination; raise a specific
  `CampaignReadUnverifiableError` (refuse) for stall / cycle / truncated-without-cursor /
  page-mixing reorder; keep `ReplayingLoader` (exact duplicate pages, dedupe recovers the true
  set). Silently-short reads return a plan with `complete` False.
- **F5** extend `audit.py` section A to show the coverage-check verdict for every shape, so a
  "looks ordinary but is wrong" plan is visibly rejected; keep the harness reporting-only.
- **F6** add regression tests covering the logical counts, page-size invariance, exact
  coverage, per-shape refuse/handle verdicts, and full check discrimination of the four
  damaged plans.
- **F7** `_damaged_copies` still grouped on `company_id`. Blank ids share deliverable
  `company_id ""`, so one mutation hit every unresolved row. Labels then disagreed with the
  check (40 deleted vs 45 missing; one company twice vs eight copies of `row:row-2401` and the
  other five blanks). Group section B on `entity_key`.

## Shipped

- 209 / 99 logical companies, page-size invariant, request Brand Kit only
- Stall / cycle / truncated-without-cursor / reorder: refuse with a named shape
- Silent short: returned, `complete` False, coverage check False
- `make audit` section B: 41 deleted = 41 missing
- Coverage is a pure function of `(plan, accounts)`. Starter signature without
  `accounts=` still checks True on 209 / 836. `test_visible.py` restored to that
  call path.
- Empty / whitespace continuation cursor is `truncated-without-cursor`. Negative
  offset is `negative-cursor`. Missing `entity_key` returns False. `company_id`
  `0` / `False` are not identity. Deliverables must appear in `source_row_ids`.

## Out of scope (post-ship review)

Review of the fixtures and shipped reader. Data notes are not a fix. Do not
special-case fixture values; `second_list.json` is a different shape on purpose.

### Data

- **Domain is not identity.** See the identity rule above. The four domain-twin pairs are
  not the same shape. A reviewer probing one-or-two will land on Copperline Group vs
  Copperline Energy, not only on the EMEA arms.
- **`segment` is unused.** Target singletons: `education` 1, `real_estate` 1 (everything
  else 12-30). Vocabulary is inconsistent (`real_estate` vs `financial services`). The two
  lists share only 7 segments. Target-only: construction, financial services, fitness,
  software, transportation. Second-only: fintech, hospitality, media. The next list will
  not look like this one.
- **Stale saved kit/template.** 9 of 223 target rows carry `brand-kit-2019-legacy` /
  `template-legacy-blast`. None on the second list. The reader ignores them. Why nine
  accounts carry a stale override is account-service data governance, not this reader.

### Code (note only)

Resolved 12:32 (was the post-ship zero-day plus cousins):

- Coverage no longer gates on `plan["complete"]`. Starter
  `build_campaign_plan(tool, brand_kit_id, template_id)` then
  `evaluate_campaign_coverage(plan, accounts)` returns True for a correct 209 /
  836 plan. `complete` is still earned against the upload when `accounts=` is
  passed (silent short stays False). `tests/test_visible.py` uses the starter
  signature again.
- Empty-string and whitespace continuation cursors are `truncated-without-cursor`.
- Missing `entity_key` returns False, it does not KeyError.
- `company_id` `0` and `False` are unresolved rows, not `company:0`.
- Deliverable `source_row_id` must be in `plan["source_row_ids"]` when that key
  is present.
- Negative continuation is `negative-cursor`. Unreachable `_next_offset` `-1`
  branch removed.

Still out of scope:

- `TargetAccountTool.load_page(cursor="")` still treats `""` as offset 0
  (`int(cursor or "0")`). The reader does not emit a blank cursor.
- Empty upload `accounts=[]` is complete True, "all 0 logical companies…". 0==0.
  Empty kit fields on both sides also check True.
- Dual `PAGE_BUDGET` (both fire on the 401st call; built-in loaders raise first).
- `entity_key` assumes every row has an `id`.
- `audit.py` `_timeboxed` daemon leak after 20s; hardcoded `CHECK_NAMES`.
- `audit.py` `_describe` still uses `.get("entity_key")` (missing keys fuse in
  the printed table only; the check now rejects them).
- String `"None"` is `company:None`, distinct from a missing id.

### Checked, not a bug

- Page-mixing `unstable-ordering`: no false positive on honest or replay
  loaders. Catches `ReorderingLoader` when a page mixes seen and new row ids.
  Refuses before publishing.
- Replay allowance `requested_offsets[offset] > 2`: each offset may appear
  twice; a third is a stall.
- `logical_company_count == len(rows)`: `seen` and `rows` stay in lockstep.

### Traces

- `failure-traces.jsonl` `t-4c08` (image_search timeout, template_cache cold start) is
  already out of scope. Framing: deliverables are generated assets, so "creative not in
  the brand we picked" is also the generation pipeline honoring the kit, upstream of the
  plan. Not a reader fix.
