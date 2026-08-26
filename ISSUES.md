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
- Distinct `company_id`s stay distinct even when they share a domain (Northwind Energy vs
  Northwind Energy EMEA; Sable Fitness vs Sable Fitness EMEA; Tessellate Capital vs
  Tessellate Capital EMEA; Copperline Group vs Copperline Energy). The upload's `company_id`
  is the contract, so a parent and its EMEA arm are two targets. This is the genuine
  one-or-two ambiguity; we resolve it in favour of distinct accounts rather than inventing a
  merge the data does not support.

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
