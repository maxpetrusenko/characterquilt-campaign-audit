from __future__ import annotations

import json
import unittest
from pathlib import Path

import sources
from repair_lab import (
    CampaignReadUnverifiableError,
    TargetAccountTool,
    ToolPage,
    build_campaign_plan,
    entity_key,
    evaluate_campaign_coverage,
    logical_company_count,
    _next_offset,
)

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str) -> list[dict]:
    return json.loads((ROOT / "fixtures" / name).read_text())


def _request() -> dict:
    return json.loads((ROOT / "fixtures" / "request.json").read_text())


TARGET = _load("target_accounts.json")
SECOND = _load("second_list.json")
REQUEST = _request()


def _plan(
    accounts: list[dict],
    loader: type = TargetAccountTool,
    page_size: int = 25,
) -> dict:
    return build_campaign_plan(
        loader(accounts),
        brand_kit_id=REQUEST["brand_kit"]["id"],
        template_id=REQUEST["template"]["id"],
        page_size=page_size,
        accounts=accounts,
    )


class LogicalCompanyCountTests(unittest.TestCase):
    """The number each list logically represents, and the identity rules."""

    def test_target_is_209(self) -> None:
        self.assertEqual(logical_company_count(TARGET), 209)

    def test_second_is_99(self) -> None:
        self.assertEqual(logical_company_count(SECOND), 99)

    def test_null_company_id_rows_stay_distinct(self) -> None:
        null_rows = [a for a in TARGET if not a.get("company_id")]
        self.assertEqual(len(null_rows), 6)
        self.assertEqual(len({entity_key(a) for a in null_rows}), 6)

    def test_same_company_id_is_one_company(self) -> None:
        rows = [a for a in TARGET if a.get("company_id") == "company-alder-health"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(len({entity_key(a) for a in rows}), 1)


class SentinelIdentityTests(unittest.TestCase):
    def test_numeric_zero_and_false_stay_distinct_rows(self) -> None:
        rows = [
            {"id": "a", "company_id": 0, "company_name": "A"},
            {"id": "b", "company_id": False, "company_name": "B"},
            {"id": "c", "company_id": None, "company_name": "C"},
        ]
        self.assertEqual(
            {entity_key(row) for row in rows},
            {"row:a", "row:b", "row:c"},
        )


class BuildAndCheckTests(unittest.TestCase):
    def test_target_plan_is_covered_and_complete(self) -> None:
        plan = _plan(TARGET)
        self.assertEqual(plan["logical_company_count"], 209)
        self.assertEqual(len(plan["deliverables"]), 836)
        self.assertTrue(plan["complete"])
        passed, detail = evaluate_campaign_coverage(plan, TARGET)
        self.assertTrue(passed, detail)

    def test_second_plan_is_covered_and_complete(self) -> None:
        plan = _plan(SECOND)
        self.assertEqual(plan["logical_company_count"], 99)
        self.assertEqual(len(plan["deliverables"]), 396)
        self.assertTrue(plan["complete"])
        passed, detail = evaluate_campaign_coverage(plan, SECOND)
        self.assertTrue(passed, detail)

    def test_brand_and_template_fidelity(self) -> None:
        plan = _plan(TARGET)
        self.assertEqual(
            {d["brand_kit_id"] for d in plan["deliverables"]},
            {"brand-kit-meridian-2026"},
        )
        self.assertEqual(
            {d["template_id"] for d in plan["deliverables"]},
            {"template-abm-q3"},
        )

    def test_no_company_campaigned_more_than_once(self) -> None:
        plan = _plan(TARGET)
        by_key: dict[str, list[dict]] = {}
        for d in plan["deliverables"]:
            by_key.setdefault(d["entity_key"], []).append(d)
        for key, items in by_key.items():
            self.assertEqual(len(items), 4, f"{key} campaigned {len(items)} times")

    def test_every_deliverable_traces_to_an_uploaded_row(self) -> None:
        plan = _plan(TARGET)
        ids = {str(a["id"]) for a in TARGET}
        for d in plan["deliverables"]:
            self.assertIn(str(d["source_row_id"]), ids)


class PageSizeInvarianceTests(unittest.TestCase):
    def test_target_answers_do_not_depend_on_page_size(self) -> None:
        signature: list[tuple[int, int, frozenset]] = []
        for page_size in (10, 25, 100):
            plan = _plan(TARGET, page_size=page_size)
            deliverable_set = frozenset(
                (d["entity_key"], d["asset_type"]) for d in plan["deliverables"]
            )
            signature.append(
                (plan["logical_company_count"], len(plan["deliverables"]), deliverable_set)
            )
            self.assertEqual(plan["logical_company_count"], 209, f"page_size={page_size}")
        self.assertEqual(signature[0], signature[1])
        self.assertEqual(signature[1], signature[2])


class CheckDiscriminationTests(unittest.TestCase):
    """The check must tell a clean plan from four broken ones."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.plan = _plan(TARGET)
        cls.deliv = cls.plan["deliverables"]
        cls.companies = sorted({d["entity_key"] for d in cls.deliv})

    def test_clean_passes(self) -> None:
        passed, _ = evaluate_campaign_coverage(self.plan, TARGET)
        self.assertTrue(passed)

    def test_deleted_companies_rejected(self) -> None:
        dropped = set(self.companies[: max(len(self.companies) // 5, 1)])
        damaged = [d for d in self.deliv if d["entity_key"] not in dropped]
        passed, detail = evaluate_campaign_coverage(
            {**self.plan, "deliverables": damaged}, TARGET
        )
        self.assertFalse(passed, detail)

    def test_duplicate_company_rejected(self) -> None:
        first = self.companies[0]
        damaged = list(self.deliv) + [
            dict(d) for d in self.deliv if d["entity_key"] == first
        ]
        passed, detail = evaluate_campaign_coverage(
            {**self.plan, "deliverables": damaged}, TARGET
        )
        self.assertFalse(passed, detail)

    def test_wrong_brand_kit_rejected(self) -> None:
        damaged = [dict(d) for d in self.deliv]
        for item in damaged:
            item["brand_kit_id"] = "brand-kit-not-the-one-they-picked"
        passed, detail = evaluate_campaign_coverage(
            {**self.plan, "deliverables": damaged}, TARGET
        )
        self.assertFalse(passed, detail)

    def test_company_short_an_asset_rejected(self) -> None:
        target_key = self.companies[-1]
        damaged = list(self.deliv)
        for index, item in enumerate(damaged):
            if item["entity_key"] == target_key:
                damaged = damaged[:index] + damaged[index + 1 :]
                break
        passed, detail = evaluate_campaign_coverage(
            {**self.plan, "deliverables": damaged}, TARGET
        )
        self.assertFalse(passed, detail)

    def test_coverage_is_independent_of_complete_flag(self) -> None:
        passed, detail = evaluate_campaign_coverage(
            {**self.plan, "complete": False}, TARGET
        )
        self.assertTrue(passed, detail)

    def test_starter_signature_without_accounts_still_checks_true(self) -> None:
        plan = build_campaign_plan(
            TargetAccountTool(TARGET),
            brand_kit_id=REQUEST["brand_kit"]["id"],
            template_id=REQUEST["template"]["id"],
        )
        self.assertFalse(plan["complete"])
        self.assertEqual(plan["logical_company_count"], 209)
        passed, detail = evaluate_campaign_coverage(plan, TARGET)
        self.assertTrue(passed, detail)

    def test_missing_entity_key_is_rejected_not_thrown(self) -> None:
        damaged = [dict(item) for item in self.deliv]
        del damaged[0]["entity_key"]
        passed, detail = evaluate_campaign_coverage(
            {**self.plan, "deliverables": damaged}, TARGET
        )
        self.assertFalse(passed, detail)
        self.assertIn("entity_key", detail)

    def test_empty_source_row_ids_rejected(self) -> None:
        passed, detail = evaluate_campaign_coverage(
            {**self.plan, "source_row_ids": []}, TARGET
        )
        self.assertFalse(passed, detail)
        self.assertIn("source_row_ids", detail)

    def test_audit_harness_mutates_one_logical_company_not_blank_id_bucket(self) -> None:
        """Section B must group on entity_key. company_id '' is six companies."""
        import sys

        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from audit import _damaged_copies

        labeled = dict(_damaged_copies(self.plan))
        clean_keys = {d["entity_key"] for d in self.deliv}

        deleted_label = next(key for key in labeled if key.endswith("companies deleted"))
        dropped_count = int(deleted_label.split()[0])
        remaining = {
            d["entity_key"] for d in labeled[deleted_label]["deliverables"]
        }
        self.assertEqual(len(clean_keys - remaining), dropped_count)

        twice = labeled["one company campaigned twice"]
        counts: dict[str, int] = {}
        for item in twice["deliverables"]:
            counts[item["entity_key"]] = counts.get(item["entity_key"], 0) + 1
        over = [key for key, count in counts.items() if count > 4]
        self.assertEqual(over, [self.companies[0]])
        self.assertEqual(counts[over[0]], 8)

        short = labeled["one company short an asset"]
        short_counts: dict[str, int] = {}
        for item in short["deliverables"]:
            short_counts[item["entity_key"]] = (
                short_counts.get(item["entity_key"], 0) + 1
            )
        under = [key for key, count in short_counts.items() if count < 4]
        self.assertEqual(under, [self.companies[-1]])
        self.assertEqual(short_counts[under[0]], 3)


class PagingShapeVerdictTests(unittest.TestCase):
    """Which paging shapes the reader handles, refuses, or the check rejects."""

    def test_normal_pager_handled(self) -> None:
        self.assertEqual(_plan(TARGET, TargetAccountTool)["logical_company_count"], 209)

    def test_replaying_pager_handled_by_dedup(self) -> None:
        plan = _plan(TARGET, sources.ReplayingLoader)
        self.assertEqual(plan["logical_company_count"], 209)
        passed, detail = evaluate_campaign_coverage(plan, TARGET)
        self.assertTrue(passed, detail)

    def test_stalling_pager_refused(self) -> None:
        with self.assertRaises(CampaignReadUnverifiableError):
            _plan(TARGET, sources.StallingLoader)

    def test_cycling_pager_refused(self) -> None:
        with self.assertRaises(CampaignReadUnverifiableError):
            _plan(TARGET, sources.CyclingLoader)

    def test_truncated_without_cursor_refused(self) -> None:
        with self.assertRaises(CampaignReadUnverifiableError):
            _plan(TARGET, sources.TruncatedWithoutCursorLoader)

    def test_silently_short_pager_not_marked_complete(self) -> None:
        plan = _plan(TARGET, sources.SilentlyShortLoader)
        self.assertFalse(plan["complete"])
        passed, detail = evaluate_campaign_coverage(plan, TARGET)
        self.assertFalse(passed, detail)
        self.assertIn("coverage mismatch", detail)

    def test_reordering_pager_refused(self) -> None:
        # A page that mixes rows already seen with new rows means the source's
        # ordering is not stable across pages; the reader refuses rather than
        # publish a number that cannot be trusted.
        with self.assertRaises(CampaignReadUnverifiableError):
            _plan(TARGET, sources.ReorderingLoader)


class CursorShapeTests(unittest.TestCase):
    def test_empty_string_cursor_is_truncated_without_cursor(self) -> None:
        page = ToolPage(rows=TARGET[:2], next_cursor="", truncated=True)
        with self.assertRaises(CampaignReadUnverifiableError) as raised:
            _next_offset(page, max_requested=0)
        self.assertEqual(raised.exception.shape, "truncated-without-cursor")

    def test_whitespace_cursor_is_truncated_without_cursor(self) -> None:
        page = ToolPage(rows=TARGET[:2], next_cursor="  ", truncated=True)
        with self.assertRaises(CampaignReadUnverifiableError) as raised:
            _next_offset(page, max_requested=0)
        self.assertEqual(raised.exception.shape, "truncated-without-cursor")

    def test_negative_cursor_is_refused(self) -> None:
        page = ToolPage(rows=TARGET[:2], next_cursor="-5", truncated=True)
        with self.assertRaises(CampaignReadUnverifiableError) as raised:
            _next_offset(page, max_requested=0)
        self.assertEqual(raised.exception.shape, "negative-cursor")


if __name__ == "__main__":
    unittest.main()
