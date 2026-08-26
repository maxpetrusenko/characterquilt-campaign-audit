# Submission

- **Transcript (file or link):** `transcripts/` split by agent. `deepseek/` is the Hermes
  implementer (parent JSONL plus six audit lanes). `cursor/` is the parallel Cursor thread and
  its subagents. `reviewer/` is Hermes DeepSeek V4 Pro plus Bugbot. Email intake is
  `transcripts/00-email-assignment.md`. No Codex session.

- **Is that the raw session log, or a summary written afterwards?** Per-lane logs are raw, untidied
  append-only tool traces. Hermes JSONL files omit the operator system prompt (host
  notes, not this screen). Session events are unmodified. The SUBMISSION/DECISIONS text
  is my write-up on top of that raw log.

- **`make demo` output:** (target list, live 2026-08-26)
  ```
  list                          : fixtures/target_accounts.json
  uploaded rows                 : 223
  logical companies in list     : 209
  brand kit selected on request : brand-kit-meridian-2026
  template selected on request  : template-abm-q3

                                    page_size=10    page_size=25   page_size=100
  rows campaigned                            209             209             209
  logical companies                          209             209             209
  deliverables                               836             836             836
  complete flag                             True            True            True

  deliverables by brand kit (page_size=25):
    brand-kit-meridian-2026             836

  shipped check returned        : True
  shipped check said            : all 209 logical companies covered exactly once, all 4 asset types on the selected kit and template
  ```

- **`make test` output:**
  ```
  Ran 32 tests in 0.022s
  OK
  ```
  (31 regression tests + the shipped smoke test. Smoke uses the starter signature,
  no `accounts=`.)

- **`make verify` output:** (second list, live 2026-08-26)
  ```
  list                          : fixtures/second_list.json
  uploaded rows                 : 115
  logical companies in list     : 99
  brand kit selected on request : brand-kit-meridian-2026
  template selected on request  : template-abm-q3

                                    page_size=10    page_size=25   page_size=100
  rows campaigned                             99              99              99
  logical companies                           99              99              99
  deliverables                               396             396             396
  complete flag                             True            True            True

  deliverables by brand kit (page_size=25):
    brand-kit-meridian-2026             396

  shipped check returned        : True
  shipped check said            : all 99 logical companies covered exactly once, all 4 asset types on the selected kit and template
  ```

- **`make audit` output:** (live 2026-08-26, also `artifacts/final_audit.txt`)
  ```
  shape                         outcome      rows  logical  deliverables  complete   coverage check
  TargetAccountTool             returned      209      209           836      True             True
  ReplayingLoader               returned      209      209           836      True             True
  StallingLoader                raised    CampaignReadUnverifiableError: non-advancing-cursor
  CyclingLoader                 raised    CampaignReadUnverifiableError: rewinding-cursor
  SilentlyShortLoader           returned      116      116           464     False            False
  TruncatedWithoutCursorLoader  raised    CampaignReadUnverifiableError: truncated-without-cursor
  ReorderingLoader              raised    CampaignReadUnverifiableError: unstable-ordering

  uploaded rows in the list: 223
  logical companies in the list: 209

  B. what the coverage check returns for a clean plan and four broken ones
    clean plan, untouched            -> [true, "all 209 logical companies covered exactly once, all 4 asset types on the selected kit and template"]
    41 companies deleted             -> [false, "coverage mismatch: 41 missing, 0 extra (e.g. ['company:company-alder-capital', 'company:company-alder-energy', 'company:company-alder-fitness'])"]
    one company campaigned twice     -> [false, "company company:company-alder-capital is campaigned 8 times, expected 4"]
    every brand kit wrong            -> [false, "deliverable row-1001 uses brand kit brand-kit-not-the-one-they-picked not the selected brand-kit-meridian-2026"]
    one company short an asset       -> [false, "company row:row-2406 has the wrong asset set (['linkedin_ad_1', 'linkedin_ad_2', 'linkedin_ad_3'])"]
  ```

- **How many companies this upload represents, and why that number:**
  target list = **209**, second list = **99** (see DECISIONS.md for the identity rule and the
  neighbourhood argument). The number is derived from the upload's `company_id` (authoritative when
  non-empty) with company-id-less rows kept distinct, then deduped once across the whole read.

- **Which paging shapes in `src/sources.py` you handle, which you refuse, and why refusing is the
  right answer for those:**
  - **Handle correctly:** `TargetAccountTool` (normal) and `ReplayingLoader` (serves each page twice;
    a whole-read dedupe recovers the exact set, 209/836, check True).
  - **Refuse (raise `CampaignReadUnverifiableError`):** `StallingLoader` (cursor never advances past
    50, `non-advancing-cursor`), `CyclingLoader` (wraps to an earlier offset, `rewinding-cursor`),
    `TruncatedWithoutCursorLoader` (says more data remains but supplies no cursor,
    `truncated-without-cursor`), and `ReorderingLoader` (a page that mixes rows already seen with
    brand-new rows, `unstable-ordering`). The page-mixing detector is not an id-order heuristic.
    Honest paging never mixes a page that way. A scrambled-but-stable upload still works.
    For these the honest answer is no result. Returning a number would certify a read that did not
    finish or cannot be trusted (exactly the "rerun that never came back").
  - **Reject via the check, not the reader:** `SilentlyShortLoader` (116/116, complete False).
    The reader cannot see a silent half-list from paging metadata, so it returns what it read.
    `complete` is earned only against the upload, so this plan is not marked complete. The
    source-grounded check also fails (coverage mismatch).

- **What your coverage check returns for each of the four damaged plans in `make audit`, and what you
  changed to make it move:** clean = True; 41 companies deleted = False ("41 missing"); one company
  campaigned twice = False ("campaigned 8 times, expected 4"); every brand kit wrong = False ("brand
  kit ... not the selected ..."); one company short an asset = False ("has the wrong asset set").
  I changed the check from proving self-consistency (only that each listed source_row_id has the four
  asset types) to being source-grounded: it derives the expected logical-company set from the
  upload and asserts exact coverage, uniqueness, asset completeness, brand/template fidelity, and
  traceability. That is what makes duplicates and a wrong kit visible. Section B originally grouped
  damaged copies on `company_id`, so blank ids fused into one bucket and the labels lied (40 deleted
  vs 45 missing). The harness now groups on `entity_key`, matching the check.

- **The one thing you found yourself rather than took from the agent:** I wrote a small script that
  inspected the raw fixture and found the 6 company-id-less rows are interleaved through the list
  (indices 12/37/61/98/149/202), i.e. the upload's row-ids are not globally increasing. That kills
  the tempting "id-order" unstable-ordering detector (it would wrongly refuse a correct but scrambled
  upload) and led me to the page-mixing detector (a page that mixes already-seen and new rows) plus a
  source-grounded check as the only reliable mechanisms. That step (run, not inferred) is in the
  transcript.

- **The claim in this submission you are least sure of, and how you checked it:** the "one customer or
  two" cases. I listed every domain that maps to more than one non-empty `company_id`: exactly four
  in the target list. Three are parent/EMEA (northwind-energy, sable-fitness, tessellate-capital).
  The fourth is `copperline-group.example`: Copperline Group vs Copperline Energy, no EMEA suffix.
  That one looks like a rename or a data-entry error, not a parent/child. I still treat all four as
  two targets each because `company_id` is the identity and `domain` is deliberately unused. A
  reviewer could merge Copperline, or merge the EMEA arms; the rule is in ISSUES so the number is
  auditable either way. `segment` is also unused (target vs second list share only 7 values).

- **Time you actually spent:** agent timestamps, local +0800 (see DECISIONS.md). Baseline 11:27.
  Six audit lanes dispatched 11:30:50 (finished 11:33:25 to 11:36:56). ROADMAP and ISSUES committed
  before any source change. Fix, harness, and tests followed. Packet reconciled 12:00. Polish
  12:15: `complete` earned against the upload, transcripts filed by agent, refusal shapes named.
  12:32: coverage no longer gates on `complete`; starter signature restored.

- **Anything a reviewer should know before opening the repository:**
  1. Git history is one thread: import starter, ROADMAP/ISSUES, implementation, then this write-up.
     This HEAD is the submission. There is no "reset to another commit."
  2. `make audit` is a reporting harness. It never goes green/red. It prints so you can decide. Read
     section A (which shapes are handled / refused / rejected-by-check) and section B (the check now
     distinguishes all four damaged plans).
  3. `ReorderingLoader` is refused by the reader because a page mixed new and already-seen row ids.
     `SilentlyShortLoader` is returned but not marked complete. The check also fails it. Those are
     different shapes.
  4. Coverage is a pure function of `(plan, accounts)`. `build_campaign_plan` without
     `accounts=` still builds 209 / 836 with `complete` False; the check now returns True.
     `make demo` / `make audit` still pass `accounts=` so the printed `complete` flag is
     earned against the upload. Silent short stays False / False.

## Benchmark (measured on this machine, real runtimes)

Single-run `time.perf_counter()` against the real fixtures:

| operation | list | page_size | build | check | result |
|---|---|---|---|---|---|
| build + check | target_accounts | 10 | 0.43ms | 0.26ms | 209 / 836 True |
| build + check | target_accounts | 25 | 0.32ms | 0.23ms | 209 / 836 True |
| build + check | target_accounts | 100 | 0.29ms | 0.25ms | 209 / 836 True |
| build + check | second_list | 25 | 0.18ms | 0.13ms | 99 / 396 True |
| dedupe-only (ReplayingLoader) | target | 25 | 0.40ms | 0.26ms | 209 / 836 True |
| silently-short read (check rejects) | target | 25 | 0.17ms | 0.09ms | 116 / 464 False |
| refuse: Stalling / Cycling / TruncatedWithoutCursor / Reordering | target | 25 | 0.01 to 0.07ms | n/a | raises (fail-closed) |

Key: the result is page_size-invariant for the honest loader, refusal paths fail-closed in
microseconds (never hang / hit the 400-page budget), and the `_timeboxed` 20s audit guard is
never exercised because every shape resolves in well under a millisecond.
