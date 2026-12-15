"""Re-wear rules across trip days (U4 BR-RW1 to BR-RW3, BR-OV2). Pure."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from closetcast.domain.models import (
    Category,
    RewearConflict,
    RewearKind,
    RewearRule,
    RewearRules,
)


def can_rewear(rule: RewearRule, last_day: int, day: int) -> bool:
    """Worn on ``last_day``, may it be worn again on ``day`` (BR-RW2)?"""
    if day == last_day:
        return True
    if rule.kind is RewearKind.FREE:
        return True
    if rule.kind is RewearKind.NEVER:
        return False
    assert rule.days is not None
    return day - last_day >= rule.days


def max_wears(rule: RewearRule, days: Iterable[int]) -> int:
    """The most of ``days`` one item can be worn on under ``rule`` (greedy, earliest first)."""
    count = 0
    last: int | None = None
    for day in sorted(set(days)):
        if last is None or can_rewear(rule, last, day):
            count += 1
            last = day
    return count


def conflicts(
    outfits: Iterable[tuple[int, Sequence[int]]],
    categories: Mapping[int, Category],
    rules: RewearRules,
) -> list[RewearConflict]:
    """Every pair of consecutive wears of one item that breaks its category's rule.

    ``outfits`` is (day number, item IDs). IDs missing from ``categories`` are skipped.
    """
    worn: dict[int, list[int]] = {}
    for day, item_ids in sorted(outfits, key=lambda pair: pair[0]):
        for item_id in dict.fromkeys(item_ids):
            if item_id in categories:
                worn.setdefault(item_id, []).append(day)
    found: list[RewearConflict] = []
    for item_id in sorted(worn):
        rule = rules.rule(categories[item_id])
        days = worn[item_id]
        for earlier, later in zip(days, days[1:], strict=False):
            if not can_rewear(rule, earlier, later):
                found.append(RewearConflict(item_id=item_id, days=(earlier, later), rule=rule))
    return found


def loosen(rule: RewearRule) -> RewearRule | None:
    """One step looser (BR-OV2): never, after 2 days, after 1 day, freely."""
    if rule.kind is RewearKind.NEVER:
        return RewearRule(kind=RewearKind.AFTER_DAYS, days=2)
    if rule.kind is RewearKind.AFTER_DAYS:
        assert rule.days is not None
        if rule.days > 2:
            return RewearRule(kind=RewearKind.AFTER_DAYS, days=2)
        if rule.days == 2:
            return RewearRule(kind=RewearKind.AFTER_DAYS, days=1)
        return RewearRule(kind=RewearKind.FREE)
    return None


def with_rule(rules: RewearRules, category: Category, rule: RewearRule) -> RewearRules:
    return rules.model_copy(update={category.value: rule})


ALL_FREE = RewearRules(
    top=RewearRule(kind=RewearKind.FREE),
    dress=RewearRule(kind=RewearKind.FREE),
)
