# Decisions

- **Agent timestamps (local +0800, from the session log):**
  - 11:27. Captured baseline `make demo/test/verify/audit` (`artifacts/baseline_*.txt`).
  - 11:30:50. Dispatched 6 read-only audit lanes in parallel; each finished between 11:33:25 and
    11:36:56.
  - ROADMAP and ISSUES committed as their own commit before any `src/` or `tests/` change.
  - Then the implementation, harness, tests, and this write-up. Packet reconciled 12:00 so git
    history is one thread. 12:15 polish: `complete` earned against the upload, transcripts filed
    by agent, `make audit` prints named refusal shapes. 12:18: post-ship review notes filed as
    out of scope (Copperline vs EMEA, domain unused, segments, reader one-liners). 12:28:
    second review: starter call path vs `complete` gate, plus cousins, filed as notes not
    fixes. 12:32: resolved that gate and the same-family cursor / sentinel / KeyError /
    source_row_ids residuals. Coverage is a pure function of `(plan, accounts)`.

- **How many logical companies this upload represents, and why that number and not a neighbour:**
  `target_accounts.json` = **209**. `second_list.json` = **99**.
  Identity rule: a non-empty `company_id` is the authoritative key (rows sharing it are one
  account regardless of name casing / "Inc" suffix); a row with no `company_id` is its own
  entity keyed by its row id (never merged, so 6 target rows -> 6 companies and 2 second rows ->
  2 companies); distinct `company_id`s stay distinct even when they share a domain. `domain` is
  present on every row and is deliberately not identity. Three of the four domain-twin pairs
  are parent/EMEA. The fourth is Copperline Group vs Copperline Energy on
  `copperline-group.example` (not an EMEA suffix). All four stay two targets each.
  Target: 203 distinct non-empty company_ids + 6 company-id-less rows = **209** (223 raw rows).
  Second: 97 distinct non-empty company_ids + 2 company-id-less rows ("Unresolved Import A/B") = **99**.
  Neighbouring numbers that are wrong: 223 (raw rows, ignores dupes + nulls), 204 (naive
  `str(company_id)` set, which collapses the 6 company-id-less rows into one `"None"`), 221
  (distinct names, same account across casing), 203 (drops the 6 company-id-less rows).

- **What changed between your roadmap and what you shipped:** ROADMAP slices 1-4 shipped as planned.
  Classification: the reader refuses stall, cycle, truncated-without-cursor, and `ReorderingLoader`
  (a page mixed new row ids with ids already seen). `SilentlyShortLoader` still terminates cleanly,
  so the plan is returned, but `complete` is earned only against the upload. A silent-short list is
  not marked complete. Page-mixing is not an id-order heuristic. The six
  company-id-less rows sit at indices 12/37/61/98/149/202, so sorting on row id would refuse a
  correct scrambled upload.

- **What you had the coding agent do, and where you overrode it:** I used six parallel read-only
  audit lanes (requirements/complete-definition, data/logical-count, pagination-shapes,
  coverage-check-defects, tests, root-cause-vs-symptom) via delegate_task, and I did the
  implementation myself rather than delegating it, because the fixes are small and I wanted them
  tied precisely to the customer's complaints. On the "looks ordinary but is wrong" shapes I
  reconciled two views: the reader now refuses `ReorderingLoader` when a page mixes rows already
  seen with brand-new rows (the source's ordering is not stable across pages), and the
  source-grounded check rejects `SilentlyShortLoader`. That pager terminates cleanly, so the
  plan is returned, but `complete` is earned only against the upload. It is not marked complete.
  A naive id-order detector was specifically avoided: the real fixture row-ids are not globally
  increasing (the 6 company-id-less rows sit at indices 12/37/61/98/149/202), so an id-order
  heuristic would wrongly refuse a correct upload. The page-mixing detector is robust to that.

- **What your change guarantees, and what it only makes more likely:** It **guarantees** (given a
  clean pagination that terminates and a source it can compare against) that the plan covers every
  logical company in the upload exactly once, each with all four asset types, each on the selected
  brand kit and template, each traceable to a real uploaded row, and that an unverifiable read
  refuses to publish. Reordering is refused when a page mixes new and already-seen row ids.
  Silently-short reads are returned with `complete` False, and the check fails coverage against
  the upload. If an upload were so large that a page could legitimately contain a company twice,
  the uniqueness rule would flag it, which is the conservative, correct failure.

- **What you fixed at the cause, and what you only stopped from showing:**
  - Cause: the plan never built a global identity; it deduped per page and stringified `None`.
    Fix: `entity_key()` + whole-read dedupe in `build_campaign_plan`. This removes both the
    duplicate-company and the six-company-into-`"None"` defects, and makes the result page-size
    invariant.
  - Cause: stale `saved_brand_kit_id`/`saved_template_id` overrode the request. Fix: deliverables
    always use the request's selected kit/template.
  - Cause: the coverage check proved only self-consistency. Fix: it is now source-grounded.
  - Cause: the pagination loop had no termination/safety validation. Fix: monotonic-cursor +
    truncated-without-cursor checks and a specific `CampaignReadUnverifiableError`.
  - Only "stopped from showing / symptom": I did not change the account service (the loader). The
    stall/cycle/truncated shapes are *replayed*, not repaired; refusing them is the honest answer.

- **For at least one defect: the command that demonstrated it, before your fix and after.**
  Defect RC-1 / RC-3 (the plan + check both wrong):
  ```
  $ PYTHONPATH=src python3 - <<'PY'
  import sys, json, collections
  sys.path.insert(0, "src")
  from repair_lab import TargetAccountTool, build_campaign_plan, evaluate_campaign_coverage
  acc = json.load(open("fixtures/target_accounts.json")); req = json.load(open("fixtures/request.json"))
  plan = build_campaign_plan(TargetAccountTool(acc), brand_kit_id=req["brand_kit"]["id"], template_id=req["template"]["id"])
  print("plan source_row_ids:", len(plan["source_row_ids"]))
  print("company_id in deliverables =='None':", sum(1 for d in plan["deliverables"] if d["company_id"]=="None"))
  print("companies with >4 deliverables:", sum(1 for k,v in collections.Counter(d["company_id"] for d in plan["deliverables"]).items() if v>4))
  print("brand kits used:", collections.Counter(d["brand_kit_id"] for d in plan["deliverables"]))
  print("shipped check:", evaluate_campaign_coverage(plan, acc))
  PY
  ```
  Before: `plan source_row_ids: 214 / company_id =='None': 24 / companies with >4 deliverables: 6 /
  brand kits used: {'brand-kit-meridian-2026': 820, 'brand-kit-2019-legacy': 36} /
  shipped check: (True, "all 214 campaigned rows have the requested asset types")`.
  After (same list): `logical_company_count: 209 / deliverables: 836 / deliverables with
  legacy kit: 0 / shipped check: (True, "all 209 logical companies covered exactly once,
  all 4 asset types on the selected kit and template")`. The snippet is the starter
  signature (no `accounts=`). Coverage is a pure function of `(plan, accounts)`, so that
  call now checks True even though `complete` stays False until `accounts=` is passed.
  Live `make demo` (which does pass `accounts=`) is `artifacts/after_demo.txt`.

- **What you chose not to fix:** I did not rewrite the pagination loaders in `src/sources.py` (they
  are a faithful record of real incidents; the point is that the consumer copes or refuses, not that
  we "repair" the source). I did not reintroduce per-account kit/template overrides (the selected
  kit is the contract). I did not add a real model/UI/DB (out of scope, same as starter). I did not
  merge on `domain` or `segment` (see ISSUES "Out of scope"). I did not treat the nine sparse
  `saved_brand_kit_id` rows as a reader bug: that is account-service data governance. I left
  the dual page budget, `row:{id}` assuming an id exists, `_timeboxed` daemon leak on a 20s
  hang, hardcoded `CHECK_NAMES`, vacuous empty upload (0==0), and
  `TargetAccountTool(cursor="")` treating blank as offset 0. See ISSUES "Still out of scope".

- **What you are still unsure about:** (1) The "one customer or two" cases. Three pairs are
  parent vs EMEA arm on a shared domain. The fourth is Copperline Group vs Copperline Energy on
  `copperline-group.example`, which is not an EMEA suffix and looks like a rename or a
  data-entry error. I resolved all four as two targets because `company_id` is the only
  authoritative identity. Merging on domain would also fuse the three clean EMEA pairs. A
  reviewer might argue Copperline is one customer; the number is auditable either way.
  (2) Timing data is my own estimate from the agent session, not a wall-clock stopwatch.

- **Post-ship harness fix:** `_damaged_copies` in `audit.py` still grouped on `company_id` after the
  planner used `entity_key`. Blank ids share deliverable `company_id ""`, so one mutation hit every
  unresolved row. Labels then disagreed with the check. Grouping section B on `entity_key` makes
  "41 companies deleted" report 41 missing, and "one company twice" hit one logical company.
