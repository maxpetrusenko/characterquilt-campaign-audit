# Roadmap: prove campaign completeness

## Customer intent

The marketer asked for one landing page and three LinkedIn ads for every logical company in the Q3 list, using Brand Kit `brand-kit-meridian-2026` and template `template-abm-q3`. CharacterQuilt must not call that done unless it can prove four things: the full upload was read, each logical company was campaigned exactly once, every required asset exists and points at a real source row, and the selected kit and template were used. If any of those cannot be proved, the system refuses to publish a completed result.

This matches `fixtures/request.json` and `fixtures/customer_report.txt`. The starter's "complete" flag and shipped check do not.

## Evidence summary

Reproduced, not taken from an agent at face value.

| Fact | How I know |
| --- | --- |
| Upload is 223 rows | `len` of `target_accounts.json`; also 223 unique source `id`s via `TargetAccountTool` paging |
| 203 usable `company_id`s, 14 extra duplicate rows across 13 ids | Counter on non-empty ids |
| 6 rows with `company_id` None, different names and domains | `row-2401`..`row-2406` |
| Logical companies on this list: **209** | 203 + 6. Neighbours: 223 ignores dups; 214 is per-page collapse at page_size 25; 204 is `str(None)` collapsing the six into one |
| Second list is a different shape: 115 rows, 97 usable ids, 2 blank-id rows, **99** logical | `make verify` plus the same identity rule. No legacy kit overrides |
| Page size changes the published row count (214 / 214 / 211) | `make demo` |
| 36 deliverables use `brand-kit-2019-legacy` | 9 rows carry `saved_brand_kit_id`; `_make_deliverables` prefers that over the request |
| Shipped check returns True | `make demo` / `make test` |
| Check still True after deleting 40 companies if `source_row_ids` is trimmed with them | Independent audit below |
| Check still True when every brand kit is wrong, and when one company is duplicated | `make audit` section B |
| Replay doubles rows (428). Stall / cycle / truncated-no-cursor hit `PAGE_BUDGET`. Silent short publishes 116. Reorder publishes 213 rows / 161 companies and still says complete | `make audit` section A |
| Trace `t-9f21` loaded 25+25+17 = 67 rows, then published 209 complete / 836 deliverables, and the eval agreed | `failure-traces.jsonl` |
| Trace `t-77b3` repeated cursor `"25"` and timed out | matches the stalled rerun |

Web (2026): CharacterQuilt sells brand-governed campaign agents. Cursor pagination literature treats a repeated cursor, a cycle, and `has_more` with no cursor as refuse-now bugs, not "keep looping". A full last page with `truncated=False` cannot prove the list ended.

## Logical-company identity rule

- A non-empty `company_id` is the company. Same id, different names (`Inc`, casing) is one company.
- `None` or blank `company_id` is unresolved. Each such **row** is its own company, keyed by source `id`. Do not `str(None)` them together.
- Domain is not identity: every row has `domain`; the key ignores it on purpose. Four domains map to two ids. Three are parent/EMEA. The fourth is `copperline-group.example` (Copperline Group vs Copperline Energy), not an EMEA suffix. Do not merge on name or domain.
- Dedup is global, across pages, by that key.
- Unresolved rows still get the four assets. They have names and domains. The request said every company. Flag them as unresolved in the plan so a human can review.

Headline counts this rule produces (derived at runtime, never hardcoded):

- `target_accounts.json`: 209 companies, 836 deliverables if complete
- `second_list.json`: 99 companies, 396 deliverables if complete

## Exact definition of complete

A plan is complete only if all of the following hold:

1. Pagination finished without a trap (see policy). The reader did not guess.
2. The set of logical companies in the plan equals the set implied by the uploaded accounts (same identity rule).
3. Each logical company has exactly one of each of `landing_page`, `linkedin_ad_1`, `linkedin_ad_2`, `linkedin_ad_3`.
4. Every deliverable uses the request Brand Kit and request template, not a saved preference on the row.
5. Every deliverable `source_row_id` exists in the upload and belongs to that logical company.
6. Unresolved rows are present and flagged, not dropped or fused.

`plan["complete"]` is an output of that check, not an input the builder is allowed to set to True by default.

## Pagination policy

| Loader | Policy | Why |
| --- | --- | --- |
| `TargetAccountTool` | Handle | Honest offset paging. Terminal page has `truncated=False` and a cursor of None |
| `ReplayingLoader` | Handle | One extra copy of a page. Skip source `id`s already seen, continue |
| `StallingLoader` | Refuse | Cursor does not advance. This is the `t-77b3` hang |
| `CyclingLoader` | Refuse | Cursor returns to a value already used |
| `SilentlyShortLoader` | Return what was read; do not call it complete | Metadata looks like a clean end. Completeness is unprovable from the pager. Coverage against the upload must fail it |
| `TruncatedWithoutCursorLoader` | Refuse | `truncated=True` and no cursor. Malformed page |
| `ReorderingLoader` | Refuse | Totals look ordinary. Duplicate source `id`s in one scan prove the snapshot moved |

Consumer guards (not loader `PAGE_BUDGET`):

- Seen-cursor set; repeated next cursor after a real advance is a cycle or stall
- `truncated` with a missing cursor is refuse
- Duplicate source `id` after the cursor has moved (not a same-page retry) is refuse
- Page budget in the reader; hitting it is refuse, not an uncaught `RuntimeError` as the product result

## Coverage policy

`evaluate_campaign_coverage(plan, accounts)` must use `accounts`. Today it ignores them.

It computes expected logical companies from that list, compares them to the plan, and returns `(False, reason)` for missing companies, duplicate campaigning, wrong kit, wrong template, missing or duplicate asset types, broken traceability, incomplete pagination, and `complete=True` on an incomplete plan.

`make audit` must keep resolving this function name.

After the fix, section B should move:

| Case | Today | Target |
| --- | --- | --- |
| Clean plan | True | True |
| ~40 companies deleted | False, but only if `source_row_ids` still names them | False, reason: missing companies, even if ids were trimmed |
| One company twice | True | False |
| Every brand kit wrong | True | False |
| One company short an asset | False | False, still |

## Issue IDs in scope

ISS-01 identity collapse. ISS-02 page-local dedup. ISS-03 blind pagination. ISS-04 saved kit/template override. ISS-05 self-referential coverage check. ISS-06 unconditional `complete=True`. ISS-07 unresolved rows not surfaced.

Details in `ISSUES.md`.

## Implementation slices

Tests first, synthetic lists preferred over fixture literals. One writer at a time.

1. Identity: global resolve; null/blank stay distinct; page_size invariant.
2. Guarded pagination: handle / refuse per table.
3. Brand and template: request wins.
4. Coverage check uses the upload; damaged plans fail for the named reason.
5. Proof: four `make` targets, `DECISIONS.md`, `SUBMISSION.md`, transcripts.

## Test matrix

See ISSUES.md "Regression test" on each issue. Minimum:

- Cross-page duplicate `company_id`
- Null and blank ids not fused
- Page size 10 / 25 / 100 same logical count on both lists
- Wrong saved kit and template ignored
- Missing company, duplicate campaign, missing asset, duplicate asset, bad traceability
- Repeated cursor, cycle, truncated without cursor, silent short vs coverage, reorder dups
- False `complete=True` rejected
- No hardcoded 209 / 223 / row ids in `src/`

## Proof commands

```bash
make demo
make test
make verify
make audit
git log --oneline --decorate
git show --stat --oneline HEAD
```

`ROADMAP.md` is committed before any `src/` or `tests/` edit.

## Out of scope

- Merging companies that look similar but have different `company_id`s. Report them; do not guess. Four domain-twin pairs: three parent/EMEA, plus Copperline Group vs Copperline Energy on `copperline-group.example` (not EMEA). Domain is deliberately not identity.
- Using `segment` as identity or as a fixture special case. Target vs second list share only 7 segments; target has singleton `education` / `real_estate`. The next list will not look like this one.
- Why 9 of 223 rows carry a stale `saved_brand_kit_id`. Account-service data governance. The reader ignores the field.
- Editing `src/sources.py` loaders. They are incidents to cope with.
- Trace `t-4c08` image timeout / cache warning. Deliverables are generated assets; Brand Kit fidelity is also the generation pipeline, upstream of the plan. Not the customer complaint this reader owns.
- Detecting a silent short from paging metadata alone. Residual risk; the coverage check is the mitigation.
- Reader notes still open: vacuous empty upload (0==0); `TargetAccountTool(cursor="")` is offset 0; dual `PAGE_BUDGET`; `entity_key` assumes every row has an id; `_timeboxed` daemon leak after 20s; hardcoded `CHECK_NAMES`.
- Not bugs (re-checked): page-mixing detector has no false positive on honest/replay; replay allows one extra page then refuses a stall; `logical_company_count` stays in lockstep with `rows`.

## Risks and uncertainties

- Exact-multiple-of-page-size lists look like a full last page. We do not refuse those at read time solely for that. Coverage against the upload still applies.
- I am least sure that ReplayingLoader should be handled rather than refused. Handling matches "service retried a page". If skip-dup handling ever masks a reorder, the duplicate-after-advance rule must still refuse.
- TASK.md asks to stop at 2.5 hours. This session has no clock cap. Time spent still goes in `DECISIONS.md`.
