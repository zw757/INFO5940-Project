"""Trip page view helpers (U4 Step 24 browser check: one re-wear notice per item)."""

from __future__ import annotations

import pytest

from closetcast.domain.models import (
    AFTER_TWO_DAYS,
    RewearConflict,
    RewearKind,
    RewearRule,
    RewearRules,
)
from closetcast.web.trip_views import REWEAR_CHOICES, conflict_lines, rule_rows, rules_from_form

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


@pytest.mark.parametrize("value", [value for value, _ in REWEAR_CHOICES])
def test_every_rule_choice_survives_the_form(value: str) -> None:
    """BR-RW1: any day, after 1 to 7 days or only once, saved and shown again unchanged."""
    form = {f"rewear-{row.category}": row.value for row in rule_rows(RewearRules())}
    form["rewear-dress"] = value
    rules, problems = rules_from_form(form)
    assert rules is not None and problems == []
    assert {f"rewear-{row.category}": row.value for row in rule_rows(rules)} == form
    assert rules.top == AFTER_TWO_DAYS  # the other categories keep their rule


@pytest.mark.parametrize("value", [None, "", "0", "8", "after_days", "\u00b2"])
def test_an_unknown_rule_is_a_problem(value: str | None) -> None:
    form = {f"rewear-{row.category}": row.value for row in rule_rows(RewearRules())}
    rules, problems = rules_from_form(form | {"rewear-top": value})
    assert rules is None and [p.field for p in problems] == ["rewear-top"]
