from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


REQUIRED_ASSET_TYPES = (
    "landing_page",
    "linkedin_ad_1",
    "linkedin_ad_2",
    "linkedin_ad_3",
)


@dataclass(frozen=True)
class ToolPage:
    rows: list[dict[str, Any]]
    next_cursor: str | None
    truncated: bool


class AccountPageLoader(Protocol):
    def load_page(
        self,
        *,
        cursor: str | None = None,
        page_size: int = 25,
    ) -> ToolPage: ...


class CampaignReadUnverifiableError(RuntimeError):
    """Raised when the uploaded list cannot be read completely or verifiably.

    This is a deliberate refusal to publish a result rather than a number that
    looks plausible but cannot be trusted. ``shape`` names the paging behaviour
    that made the read unverifiable (e.g. ``non-advancing-cursor``).
    """

    def __init__(self, message: str, *, shape: str | None = None) -> None:
        super().__init__(message)
        self.shape = shape


class TargetAccountTool:
    """Deterministic stand-in for the paginated uploaded-account service."""

    def __init__(self, accounts: list[dict[str, Any]]) -> None:
        self._accounts = [dict(account) for account in accounts]

    def load_page(
        self,
        *,
        cursor: str | None = None,
        page_size: int = 25,
    ) -> ToolPage:
        start = int(cursor or "0")
        rows = self._accounts[start : start + page_size]
        next_index = start + len(rows)
        next_cursor = (
            str(next_index) if next_index < len(self._accounts) else None
        )
        return ToolPage(
            rows=rows,
            next_cursor=next_cursor,
            truncated=next_cursor is not None,
        )


def _usable_company_id(value: Any) -> str | None:
    """Return a usable company_id, or None.

    ``None``, ``False``, numeric ``0``, and blank/whitespace strings are not
    identity. They must not fuse into one ``company:0`` / ``company:False``
    bucket. A non-empty string (or a non-zero number) is identity.
    """
    if value is None or value == 0:
        return None
    text = str(value).strip()
    if text == "":
        return None
    return text


def entity_key(row: dict[str, Any]) -> str:
    """Return a stable identity key for a logical company.

    The uploaded list's ``company_id`` is the authoritative identity when it is
    present and non-empty: rows that share it are the same account no matter how
    the name is cased or whether it carries an "Inc" suffix.

    A row with no usable ``company_id`` is its **own** logical company. Keying it
    on its own row id keeps unresolved rows distinct instead of collapsing them
    into a single ``"None"`` / ``""`` / ``0`` pseudo-company.
    """
    usable = _usable_company_id(row.get("company_id"))
    if usable is not None:
        return f"company:{usable}"
    return f"row:{row.get('id')}"


def logical_company_count(accounts: list[dict[str, Any]]) -> int:
    """How many logical companies an uploaded list represents."""
    return len({entity_key(account) for account in accounts})


def _make_deliverables(
    accounts: list[dict[str, Any]],
    *,
    brand_kit_id: str,
    template_id: str,
) -> list[dict[str, str]]:
    """Build the deliverable set for the selected kit/template.

    The request's selected brand kit and template are the contract. Stale
    per-account ``saved_brand_kit_id`` / ``saved_template_id`` are deliberately
    ignored so every deliverable uses the brand the customer actually picked.
    """
    deliverables: list[dict[str, str]] = []
    for account in accounts:
        for asset_type in REQUIRED_ASSET_TYPES:
            deliverables.append(
                {
                    "source_row_id": str(account["id"]),
                    "company_id": _usable_company_id(account.get("company_id"))
                    or "",
                    "entity_key": entity_key(account),
                    "company_name": str(account["company_name"]),
                    "asset_type": asset_type,
                    "brand_kit_id": str(brand_kit_id),
                    "template_id": str(template_id),
                }
            )
    return deliverables


def _next_offset(page: ToolPage, *, max_requested: int) -> int:
    """Extract and validate the continuation cursor for the next page.

    Returns the next offset to request, or raises ``CampaignReadUnverifiableError``
    when the read cannot be completed. Refusal conditions:

    - ``truncated`` but no cursor (``None``, ``""``, or whitespace): more data
      remains but there is no way to ask for it.
    - a negative offset: not a valid continuation (Python slicing would read
      the tail of the list).
    - a cursor that rewinds below the furthest offset already requested: the pager
      wrapped around (``CyclingLoader``).

    Called only for truncated pages. A cursor that repeats the current position
    is *not* refused here: an account service may legitimately replay a page once
    (``ReplayingLoader``). Repetition beyond a single benign replay is detected
    by the caller's send count, which is what catches ``StallingLoader`` without
    flagging a replay.
    """
    cursor = page.next_cursor
    if cursor is None or str(cursor).strip() == "":
        raise CampaignReadUnverifiableError(
            "read was truncated but no continuation cursor was supplied",
            shape="truncated-without-cursor",
        )

    try:
        offset = int(cursor)
    except ValueError:
        raise CampaignReadUnverifiableError(
            f"continuation cursor {cursor!r} is not an offset",
            shape="non-integer-cursor",
        ) from None

    if offset < 0:
        raise CampaignReadUnverifiableError(
            f"continuation cursor {cursor!r} is a negative offset",
            shape="negative-cursor",
        )

    if offset < max_requested:
        raise CampaignReadUnverifiableError(
            f"continuation cursor moved backwards from {max_requested} to {offset}",
            shape="rewinding-cursor",
        )

    return offset


def _campaign_matches_upload(
    plan: dict[str, Any],
    accounts: list[dict[str, Any]],
) -> tuple[bool, str]:
    """Whether deliverables match the upload. Ignores ``plan["complete"]``."""
    expected = {entity_key(account) for account in accounts}
    observed: dict[str, list[dict[str, Any]]] = {}
    deliverables = plan.get("deliverables", [])
    plan_row_ids = plan.get("source_row_ids")
    declared_ids = (
        {str(row_id) for row_id in plan_row_ids}
        if plan_row_ids is not None
        else None
    )
    for item in deliverables:
        key = item.get("entity_key")
        if key is None or str(key).strip() == "":
            return False, (
                f"deliverable {item.get('source_row_id')} has no entity_key"
            )
        observed.setdefault(str(key), []).append(item)
        source_row_id = str(item.get("source_row_id"))
        if declared_ids is not None and source_row_id not in declared_ids:
            return False, (
                f"deliverable {source_row_id} is not in plan source_row_ids"
            )

    observed_keys = set(observed)
    missing = expected - observed_keys
    extra = observed_keys - expected
    if missing or extra:
        detail = f"coverage mismatch: {len(missing)} missing, {len(extra)} extra"
        if missing:
            detail += f" (e.g. {sorted(missing)[:3]})"
        return False, detail

    required = set(REQUIRED_ASSET_TYPES)
    for key in sorted(expected):
        items = observed[key]
        types = {str(item.get("asset_type")) for item in items}
        if types != required:
            return False, f"company {key} has the wrong asset set ({sorted(types)})"
        if len(items) != len(required):
            return False, (
                f"company {key} is campaigned {len(items)} times, "
                f"expected {len(required)}"
            )

    selected_kit = str(plan.get("selected_brand_kit_id", ""))
    selected_template = str(plan.get("selected_template_id", ""))
    upload_ids = {str(account["id"]) for account in accounts}
    for item in deliverables:
        if str(item.get("brand_kit_id")) != selected_kit:
            return False, (
                f"deliverable {item.get('source_row_id')} uses brand kit "
                f"{item.get('brand_kit_id')} not the selected {selected_kit}"
            )
        if str(item.get("template_id")) != selected_template:
            return False, (
                f"deliverable {item.get('source_row_id')} uses template "
                f"{item.get('template_id')} not the selected {selected_template}"
            )
        if str(item.get("source_row_id")) not in upload_ids:
            return False, (
                f"deliverable {item.get('source_row_id')} does not trace to an "
                f"uploaded row"
            )

    return True, (
        f"all {len(observed)} logical companies covered exactly once, all "
        f"{len(required)} asset types on the selected kit and template"
    )


def build_campaign_plan(
    tool: AccountPageLoader,
    *,
    brand_kit_id: str,
    template_id: str,
    page_size: int = 25,
    accounts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Read the uploaded list and build a campaign plan.

    Deduplicates across the whole read on ``entity_key`` so the result is
    page_size-invariant and the company-id-less rows stay distinct. Terminates
    with a verified read, or raises ``CampaignReadUnverifiableError`` because the
    list cannot be read completely. It never returns a number for a read it
    cannot verify.

    ``complete`` is earned against the upload when ``accounts`` is passed. A
    pager that ends cleanly on a silent-short list is returned, but not marked
    complete. Without ``accounts``, ``complete`` stays False. Coverage does not
    read that flag: it is a pure function of ``(plan, accounts)``.

    A pager that hands back the same position more than twice in a row (allowing
    one benign replay) is a stall and is also refused.
    """
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    seen_row_ids: set[str] = set()
    cursor: str | None = None
    max_requested = -1
    requested_offsets: dict[int, int] = {}
    pages_read = 0
    while True:
        page = tool.load_page(cursor=cursor, page_size=page_size)
        pages_read += 1
        if pages_read > 400:
            raise CampaignReadUnverifiableError(
                "page budget exhausted while reading the uploaded list",
                shape="page-budget",
            )

        page_ids = [str(row["id"]) for row in page.rows]
        new_ids = [row_id for row_id in page_ids if row_id not in seen_row_ids]
        repeated_ids = [row_id for row_id in page_ids if row_id in seen_row_ids]
        if new_ids and repeated_ids:
            raise CampaignReadUnverifiableError(
                "page mixed new source rows with rows already seen; snapshot moved",
                shape="unstable-ordering",
            )

        for row in page.rows:
            seen_row_ids.add(str(row["id"]))
            key = entity_key(row)
            if key not in seen:
                seen.add(key)
                rows.append(row)

        if not page.truncated:
            break

        max_requested = _next_offset(page, max_requested=max_requested)
        cursor = str(max_requested)

        requested_offsets[max_requested] = (
            requested_offsets.get(max_requested, 0) + 1
        )
        if requested_offsets[max_requested] > 2:
            raise CampaignReadUnverifiableError(
                f"continuation cursor did not advance (stuck at {max_requested})",
                shape="non-advancing-cursor",
            )

    plan = {
        "source_row_ids": [str(row["id"]) for row in rows],
        "deliverables": _make_deliverables(
            rows,
            brand_kit_id=brand_kit_id,
            template_id=template_id,
        ),
        "complete": False,
        "logical_company_count": len(rows),
        "selected_brand_kit_id": str(brand_kit_id),
        "selected_template_id": str(template_id),
    }
    if accounts is not None:
        matched, _ = _campaign_matches_upload(plan, accounts)
        plan["complete"] = matched
    return plan


def evaluate_campaign_coverage(
    plan: dict[str, Any],
    accounts: list[dict[str, Any]],
) -> tuple[bool, str]:
    """Verify a plan against the uploaded list, not against itself.

    The check derives the logical-company set from the upload (ground truth) and
    asserts the plan covers exactly those companies, each exactly once, each with
    all required asset types, each on the selected brand kit and template, with a
    traceable ``source_row_id``. Coverage is checked first so a silent-short plan
    reports the missing companies. The check does not read ``plan["complete"]``:
    a correct plan built without ``accounts=`` still passes.

    This is what makes the check able to see the defects the customer flagged:
    a duplicate company, a wrong brand kit, a missing company, or a plan built
    from a silently-short read all fail here.
    """
    return _campaign_matches_upload(plan, accounts)
