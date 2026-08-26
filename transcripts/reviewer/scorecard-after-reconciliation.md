# Scorecard after reconciliation

Rescored 2026-08-26 12:17 +08 against a live `make demo/test/verify/audit` run after the honesty + transcript polish.

Original Hermes DeepSeek V4 Pro table (terminal 7) scored the collided tree: SUBMISSION said ReorderingLoader returned 164, SilentlyShort was complete True, git told the reviewer to reset to 9a35b95. Those minuses are gone.

Live proof this pass:

- `make test`: 25 tests, OK
- `make demo`: 209 / 836, all Meridian, check True
- `make verify`: 99 / 396, check True
- `make audit`: stall/cycle/trunc/reorder raise with named shapes; SilentlyShort 116 complete False, check False; section B 41 deleted = 41 missing

Git on `master`: five commits, import then ROADMAP then fix then tests then docs. `backup/master-collision` holds the old interleaved history.

| Category | Before | After | Went well | Minus |
| --- | --- | --- | --- | --- |
| 1 Evidence-first debugging | 9 | 10 | Before/after command in DECISIONS; synced-delete and scrambled None-id rows; write-up re-pasted from live audit | None material |
| 2 Logical-company counting | 10 | 10 | 209 / 99, identity rule, neighbourhood, page-size invariant | Parent-vs-EMEA still documented as a judgment call |
| 3 Pagination + duplicate detection | 9 | 9 | Global entity_key dedup; replay handled; invariance test | ROADMAP still flags replay handle-vs-refuse as the least-sure paging call |
| 4 Missing / reordered / stalled / short | 8 | 10 | Five shapes match code, tests, and SUBMISSION. Reorder raises `unstable-ordering`. Silent short is returned and not marked complete | None material |
| 5 Exact deliverable coverage | 10 | 10 | Asset set and count == 4; 8x and 3 both fail | None |
| 6 Brand Kit + template | 10 | 10 | Request wins; 836 all Meridian; every-kit-wrong fails | None |
| 7 Cannot-publish honesty | 9 | 10 | `CampaignReadUnverifiableError` with a named shape. `complete` is earned against the upload. Silent short is False / False | None material |
| 8 Agent collaboration | 7 | 9 | Overrides documented (98 to 99, replay handled, EMEA as two). History is one thread. Transcripts split `deepseek/` `cursor/` `reviewer/`. No "reset to 9a35b95". Honesty slice committed with the packet | None material |

Average before: 9.0. Average after: 9.8.

What moved: #4 (write-up matches live audit), #7 (silent short does not claim complete), #1 (same re-verify), #8 (collision reconciled and this slice is in git).
