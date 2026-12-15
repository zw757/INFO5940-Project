"""Trip page view helpers (U4 Step 24 browser check: one re-wear notice per item)."""

from __future__ import annotations

from closetcast.domain.models import AFTER_TWO_DAYS, RewearConflict, RewearKind, RewearRule
from closetcast.web.trip_views import conflict_lines

NEVER = RewearRule(kind=RewearKind.NEVER)
NAMES = {1: "black leather jacket", 2: "blue jeans", 3: "striped shirt"}


def test_conflicts_are_grouped_per_item_with_every_day() -> None:
    found = [
        RewearConflict(item_id=1, days=(1, 2), rule=NEVER),
        RewearConflict(item_id=1, days=(2, 3), rule=NEVER),
        RewearConflict(item_id=1, days=(3, 4), rule=NEVER),
        RewearConflict(item_id=2, days=(3, 4), rule=NEVER),
        RewearConflict(item_id=3, days=(1, 2), rule=AFTER_TWO_DAYS),
        RewearConflict(item_id=3, days=(4, 5), rule=AFTER_TWO_DAYS),
    ]
    assert conflict_lines(found, NAMES.__getitem__) == [
        f"black leather jacket: days 1, 2, 3 and 4 (rule: {NEVER.label})",
        f"blue jeans: days 3 and 4 (rule: {NEVER.label})",
        f"striped shirt: days 1, 2, 4 and 5 (rule: {AFTER_TWO_DAYS.label})",
    ]


def test_no_conflicts_no_lines() -> None:
    assert conflict_lines([], NAMES.__getitem__) == []
