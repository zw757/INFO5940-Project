"""Example tests for packing and overflow (U4 BR-PK1 to PK4, BR-OV1, OV2; US-6.1, US-6.4)."""

from __future__ import annotations

import random
import time
from datetime import date

from closetcast.domain.capsule import DaySlots, capsule_bulk, select_capsule_for
from closetcast.domain.models import (
    Category,
    ClosetItem,
    LuggageSize,
    RewearKind,
    RewearRule,
    RewearRules,
    TemperatureSensitivity,
    TripDayOutfit,
    WeatherNeeds,
)
from closetcast.domain.packing import best_rule_change, pack
from closetcast.domain.trip_checks import TripChecks, trip_problems
from tests.strategies.u4 import trip_day

MILD = WeatherNeeds(
    outerwear_required=False,
    rain_layer_required=False,
    light_layer_only=False,
    outerwear_threshold_c=12,
    coat_limit_c=27,
)
COLD = MILD.model_copy(update={"outerwear_required": True})


def item(
    item_id: int, category: Category, warmth: int = 2, rain: bool = False, formality: int = 3
) -> ClosetItem:
    return ClosetItem(
        id=item_id, category=category, warmth=warmth, rain_suitable=rain, formality=formality
    )


def outfit(day: int, *ids: int) -> TripDayOutfit:
    return TripDayOutfit(day_number=day, item_ids=ids, explanation="x")


CLOSET = [
    item(1, Category.TOP),
    item(2, Category.TOP),
    item(3, Category.TOP),  # in the closet, never worn
    item(4, Category.BOTTOM),
    item(5, Category.SHOES),
    item(6, Category.SHOES),
    item(7, Category.OUTERWEAR, warmth=3, rain=True),
    item(8, Category.ACCESSORY),
]


def test_checklist_is_exactly_the_items_worn() -> None:
    outfits = [outfit(1, 1, 4, 5, 7), outfit(2, 2, 4, 6), outfit(3, 1, 4, 5, 8)]
    result = pack(outfits, CLOSET, LuggageSize.CARRY_ON, RewearRules())
    assert [c.item_id for c in result.checklist] == [1, 2, 4, 7, 5, 6, 8]  # category order
    assert {r.item_id: r.days for r in result.matrix} == {
        1: (1, 3),
        2: (2,),
        4: (1, 2, 3),
        7: (1,),
        5: (1, 3),
        6: (2,),
        8: (3,),
    }
    worn = [c.item_id for c in result.checklist if c.wear_on_travel_day]
    assert worn == [7, 5]  # the bulkiest outerwear and shoes (tie: lower ID)
    assert result.bulk_packed == 1 + 1 + 2 + 3 + 0.5  # two tops, bottom, shoes 6, accessory
    assert result.distinct_outfits == 2  # top 1 + bottom 4 twice
    assert result.overflow is None and result.over_budget_by == 0
    assert result.rewear_conflicts == ()


def test_packing_is_deterministic() -> None:
    outfits = [outfit(1, 1, 4, 5), outfit(2, 2, 4, 6)]
    first = pack(outfits, CLOSET, LuggageSize.CARRY_ON, RewearRules())
    assert pack(list(outfits), list(reversed(CLOSET)), LuggageSize.CARRY_ON, RewearRules()) == first


def test_rewear_conflicts_are_reported_not_hidden() -> None:
    outfits = [outfit(1, 1, 4, 5), outfit(2, 1, 4, 5)]
    result = pack(outfits, CLOSET, LuggageSize.CARRY_ON, RewearRules())
    assert [(c.item_id, c.days) for c in result.rewear_conflicts] == [(1, (1, 2))]


def winter_trip() -> tuple[list[ClosetItem], list[DaySlots]]:
    closet = (
        [item(i, Category.TOP, warmth=4) for i in range(1, 11)]  # sweaters, bulk 2
        + [item(i, Category.BOTTOM) for i in range(11, 16)]
        + [item(16, Category.SHOES), item(17, Category.SHOES)]
        + [item(18, Category.OUTERWEAR, warmth=5), item(19, Category.OUTERWEAR, warmth=4)]
    )
    days = [DaySlots(n, COLD, need_outerwear=True) for n in range(1, 11)]
    return closet, days


def test_ten_day_winter_trip_in_a_personal_item() -> None:
    """US-6.4: the best partial checklist, what doesn't fit and suggestions; no day dropped."""
    closet, days = winter_trip()
    rules = RewearRules(top=RewearRule(kind=RewearKind.NEVER))
    capsule = select_capsule_for(days, closet, rules).capsule
    tops = [i for i in capsule.item_ids if i <= 10]
    bottoms = [i for i in capsule.item_ids if 11 <= i <= 15]
    outfits = [outfit(n, tops[n - 1], bottoms[(n - 1) % len(bottoms)], 16, 18) for n in days_n()]
    result = pack(outfits, closet, LuggageSize.PERSONAL_ITEM, rules, capsule_bulk(days, closet))
    assert len(result.matrix) == len(result.checklist)
    assert {d for row in result.matrix for d in row.days} == set(days_n())
    assert result.overflow is not None
    assert result.bulk_packed == 10 * 2 + 2  # ten sweaters, one bottom; shoes and coat worn
    assert result.over_budget_by == result.bulk_packed - 12
    assert result.overflow.next_size is LuggageSize.CARRY_ON
    assert result.overflow.best_rule_change == "Let tops repeat after 2 days"
    assert result.overflow.message == (
        "This may not fit your personal item. Every day still has its outfit. "
        "A carry-on should fit. Let tops repeat after 2 days to free up space."
    )
    # The listed items cover the excess and are never the travel-day items.
    bulky = {c.item_id: c.bulk for c in result.checklist}
    assert sum(bulky[i] for i in result.overflow.items_over) >= result.over_budget_by
    assert not set(result.overflow.items_over) & {16, 18}


def days_n() -> range:
    return range(1, 11)


def test_no_bigger_size_and_no_rule_help() -> None:
    closet = [item(i, Category.TOP, warmth=5) for i in range(1, 29)]  # bulk 2 each
    free = RewearRules(top=RewearRule(kind=RewearKind.FREE), dress=RewearRule(kind=RewearKind.FREE))
    fits = pack([outfit(n, n) for n in range(1, 15)], closet, LuggageSize.CHECKED, free)
    assert fits.overflow is None  # 14 x 2 = 28 fits a checked bag
    outfits = [outfit(n, 2 * n - 1, 2 * n) for n in range(1, 15)]
    big = pack(outfits, closet, LuggageSize.CHECKED, free, lambda _: 999.0)
    assert big.overflow is not None
    assert big.overflow.next_size is None and big.overflow.best_rule_change is None
    assert big.overflow.over_by == 8
    assert big.overflow.message == (
        "This may not fit your checked bag. Every day still has its outfit."
    )
    assert len(big.overflow.items_over) == 4


def test_best_rule_change_prefers_the_biggest_saving() -> None:
    rules = RewearRules(
        top=RewearRule(kind=RewearKind.NEVER), bottom=RewearRule(kind=RewearKind.NEVER)
    )
    saved = {"top": 4.0, "bottom": 6.0}

    def fake(r: RewearRules) -> float:
        if r.top != rules.top:
            return 20.0 - saved["top"]
        if r.bottom != rules.bottom:
            return 20.0 - saved["bottom"]
        return 20.0

    assert best_rule_change(rules, fake) == ("Let bottoms repeat after 2 days", 6.0)
    assert best_rule_change(rules, lambda _: 20.0) is None


def test_saving_is_the_rules_own_effect() -> None:
    """BR-OV2 b: the search under the current rules is the baseline, not the planned outfits.

    Browser check 2026-12-15: the plan packed 14 points; the search found 10 under the
    current rules and 8 with bottoms loosened. The rule saves 2 points, not 14 - 8 = 6.
    """
    rules = RewearRules(bottom=RewearRule(kind=RewearKind.NEVER))

    def search(r: RewearRules) -> float:
        return 10.0 if r.bottom == rules.bottom else 8.0

    assert best_rule_change(rules, search) == ("Let bottoms repeat after 2 days", 2.0)
    outfits = [outfit(n, 2 * n - 1, 2 * n) for n in range(1, 5)]  # 8 items, 2 points each
    closet = [item(i, Category.TOP, warmth=5) for i in range(1, 9)]
    result = pack(outfits, closet, LuggageSize.PERSONAL_ITEM, rules, search)
    assert result.overflow is not None
    assert result.overflow.best_rule_change == "Let bottoms repeat after 2 days"


def test_pack_and_validator_are_fast() -> None:
    """U4-P6: pack and the trip validator within 100 ms for 14 days and 500 items."""
    rng = random.Random(3)
    categories = [Category.TOP, Category.BOTTOM, Category.SHOES, Category.ACCESSORY]
    closet = [item(i, categories[i % 4], rng.randint(1, 3), False, 3) for i in range(1, 501)]
    tops = [i.id for i in closet if i.category is Category.TOP]
    bottoms = [i.id for i in closet if i.category is Category.BOTTOM]
    shoes = [i.id for i in closet if i.category is Category.SHOES]
    days = [trip_day(n, 16, 22, 0, date(2027, 6, 1)) for n in range(1, 15)]
    outfits = [outfit(n, tops[n], bottoms[n], shoes[0]) for n in range(1, 15)]
    checks = TripChecks(
        days=days,
        closet=closet,
        allowed=frozenset(i.id for i in closet),
        rules=RewearRules(),
        sensitivity=TemperatureSensitivity.NORMAL,
        distinct_target=14,
    )
    started = time.perf_counter()
    problems = trip_problems([(o.day_number, list(o.item_ids)) for o in outfits], checks)
    result = pack(outfits, closet, LuggageSize.CARRY_ON, RewearRules())
    assert time.perf_counter() - started <= 0.1
    assert problems == [] and result.distinct_outfits == 14
