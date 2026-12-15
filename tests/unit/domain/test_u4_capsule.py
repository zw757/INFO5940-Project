"""Example tests for capsule selection (U4 BR-CA1 to BR-CA8; NFR U4-P and U4-Q2)."""

from __future__ import annotations

import json
import random
import time
from datetime import date
from pathlib import Path

from closetcast.domain.capsule import DaySlots, select_capsule, select_capsule_for
from closetcast.domain.models import (
    Category,
    ClosetItem,
    RewearKind,
    RewearRule,
    RewearRules,
    WeatherNeeds,
)
from closetcast.domain.trip_checks import distinct_bases
from tests.strategies.u4 import trip_day

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "u4" / "sample_closet.json"
MILD = WeatherNeeds(
    outerwear_required=False,
    rain_layer_required=False,
    light_layer_only=False,
    outerwear_threshold_c=12,
    coat_limit_c=27,
)
RAIN = MILD.model_copy(update={"outerwear_required": True, "rain_layer_required": True})


def item(
    item_id: int, category: Category, warmth: int = 2, rain: bool = False, formality: int = 3
) -> ClosetItem:
    return ClosetItem(
        id=item_id, category=category, warmth=warmth, rain_suitable=rain, formality=formality
    )


def worked_example() -> tuple[list[ClosetItem], list[DaySlots]]:
    closet = (
        [item(i, Category.TOP) for i in range(1, 7)]
        + [item(i, Category.BOTTOM) for i in range(7, 11)]
        + [
            item(11, Category.SHOES),
            item(12, Category.SHOES),
            item(13, Category.OUTERWEAR, 2, True),
            item(14, Category.OUTERWEAR, 4),
        ]
    )
    days = [DaySlots(n, RAIN if n == 3 else MILD, need_outerwear=n == 3) for n in range(1, 6)]
    return closet, days


def test_worked_example_five_days_one_rainy() -> None:
    closet, days = worked_example()
    result = select_capsule_for(days, closet, RewearRules())
    capsule = result.capsule
    # 3 tops (each after 2 days), 2 bottoms, 1 pair of shoes and the rain jacket.
    assert capsule.item_ids == (1, 2, 3, 7, 8, 11, 13)
    assert capsule.bulk_total == 7.0  # shoes and the jacket are worn on travel day
    assert capsule.distinct_target == 5
    assert capsule.uncovered == ()
    assert not capsule.limit_reached and not capsule.rules_relaxed


def test_never_rewear_needs_one_top_per_day() -> None:
    closet, days = worked_example()
    rules = RewearRules(top=RewearRule(kind=RewearKind.NEVER))
    ids = select_capsule_for(days, closet, rules).capsule.item_ids
    assert sum(1 for i in ids if i <= 6) == 5


def test_missing_rain_layer_is_reported_not_dropped() -> None:
    closet, days = worked_example()
    no_rain = [i for i in closet if i.id != 13]
    capsule = select_capsule_for(days, no_rain, RewearRules()).capsule
    assert capsule.uncovered == ("day 3: rain layer",)
    assert 14 in capsule.item_ids  # still the warmth layer


def test_impossible_rules_fall_back_to_repeat_freely() -> None:
    closet = [item(1, Category.TOP), item(2, Category.BOTTOM), item(3, Category.SHOES)]
    days = [DaySlots(n, MILD) for n in (1, 2, 3)]
    rules = RewearRules(top=RewearRule(kind=RewearKind.NEVER))
    result = select_capsule_for(days, closet, rules)
    assert result.capsule.rules_relaxed
    assert result.capsule.item_ids == (1, 2, 3)


def test_deleted_items_are_never_chosen() -> None:
    closet, days = worked_example()
    closet = [i.model_copy(update={"deleted": True}) if i.id == 1 else i for i in closet]
    assert 1 not in select_capsule_for(days, closet, RewearRules()).capsule.item_ids


def test_limit_keeps_a_feasible_answer() -> None:
    closet, days = worked_example()
    capsule = select_capsule_for(days, closet, RewearRules(), limit=1).capsule
    assert capsule.limit_reached
    assert capsule.checks_used == 1
    assert {13, 11} <= set(capsule.item_ids)  # the whole pool, or a feasible set


def test_select_capsule_reads_trip_days() -> None:
    days = [trip_day(n, 15, 22, 80 if n == 2 else 0, date(2027, 3, 15)) for n in (1, 2)]
    closet = [
        item(1, Category.TOP),
        item(2, Category.TOP),
        item(3, Category.BOTTOM),
        item(4, Category.SHOES),
        item(5, Category.OUTERWEAR, 2, True),
    ]
    assert select_capsule(days, closet, RewearRules()).capsule.item_ids == (1, 2, 3, 4, 5)


def test_sample_closet_five_day_carry_on() -> None:
    """NFR-Q.5 (U4-Q2): about 40 items, 5 days: 12 items or fewer, 5 or more bases."""
    rows = json.loads(FIXTURE.read_text())["items"]
    closet = [ClosetItem.model_validate(r) for r in rows]
    assert 35 <= len(closet) <= 45
    days = [DaySlots(n, RAIN if n == 4 else MILD, need_outerwear=n == 4) for n in range(1, 6)]
    result = select_capsule_for(days, closet, RewearRules())
    capsule = result.capsule
    assert len(capsule.item_ids) <= 12
    assert capsule.distinct_target >= 5
    assert capsule.bulk_total <= 24.0  # carry-on
    chosen = [i for i in closet if i.id in capsule.item_ids]
    categories = {i.id: i.category for i in chosen}
    tops = [i.id for i in chosen if i.category is Category.TOP]
    bottoms = [i.id for i in chosen if i.category is Category.BOTTOM]
    dresses = [i.id for i in chosen if i.category is Category.DRESS]
    possible = [[t, b] for t in tops for b in bottoms] + [[d] for d in dresses]
    assert distinct_bases(possible, categories) >= 5


def test_large_closet_two_week_trip_is_fast() -> None:
    """U4-P: 500 items and 14 days, including strict re-wear rules, within 2 seconds."""
    rng = random.Random(1)
    categories = list(Category)
    closet = [
        item(i, rng.choice(categories), rng.randint(1, 5), rng.random() < 0.3, rng.randint(1, 5))
        for i in range(1, 501)
    ]
    days = [
        DaySlots(n, RAIN if n % 4 == 0 else MILD, need_outerwear=n % 4 == 0) for n in range(1, 15)
    ]
    strict = RewearRules(
        top=RewearRule(kind=RewearKind.NEVER),
        bottom=RewearRule(kind=RewearKind.AFTER_DAYS, days=3),
        dress=RewearRule(kind=RewearKind.NEVER),
    )
    for rules in (RewearRules(), strict):
        started = time.perf_counter()
        result = select_capsule_for(days, closet, rules)
        assert time.perf_counter() - started <= 2.0
        assert result.capsule.item_ids


def test_sample_closet_strict_rules_are_fast_and_exact() -> None:
    """Regression: with an outer layer every day and tops that may not repeat (or must
    rest), splits that can't give enough different bases once took minutes. They are now
    ruled out per split, so the search ends well inside its step budget."""
    rows = json.loads(FIXTURE.read_text())["items"]
    closet = [ClosetItem.model_validate(r) for r in rows]
    rule_sets = [
        RewearRules(top=RewearRule(kind=RewearKind.NEVER)),
        RewearRules(top=RewearRule(kind=RewearKind.AFTER_DAYS, days=3)),
        RewearRules(
            top=RewearRule(kind=RewearKind.AFTER_DAYS, days=3),
            bottom=RewearRule(kind=RewearKind.AFTER_DAYS, days=2),
            shoes=RewearRule(kind=RewearKind.AFTER_DAYS, days=2),
        ),
    ]
    for length in (2, 5, 7, 10, 14):
        days = [DaySlots(n, RAIN, need_outerwear=True) for n in range(1, length + 1)]
        for rules in rule_sets:
            started = time.perf_counter()
            capsule = select_capsule_for(days, closet, rules).capsule
            assert time.perf_counter() - started <= 2.0, (length, rules)
            assert not capsule.limit_reached, (length, rules)
