"""U4 properties P1 to P9 (functional design section 8; PBT-02 to PBT-05).

The P4 oracle tries every subset of the candidate pool, smallest first, on closets of at
most 2 items per category and at most 4 days. The P2 check enumerates every day-by-day
assignment without the search's backtracking code, so it is independent of ``feasible``.
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Sequence

from hypothesis import given
from hypothesis import strategies as st

from closetcast.domain.bulk import bulk, packed_bulk, travel_day_items
from closetcast.domain.capsule import (
    SLOT_CATEGORIES,
    DaySlots,
    _Owned,
    feasible,
    fits_slot,
    prepare,
    select_capsule_for,
)
from closetcast.domain.models import (
    Category,
    ChangedDay,
    ClosetItem,
    LuggageSize,
    RewearRules,
    TripDayOutfit,
    TripItinerary,
)
from closetcast.domain.packing import pack
from closetcast.domain.rewear import conflicts
from closetcast.domain.trip_checks import distinct_bases, merge_changed, swap_outfit_item
from tests.strategies.u3 import texts
from tests.strategies.u4 import day_slots, itineraries, rewear_rules, slot_items


def assignment_exists(
    chosen: Sequence[ClosetItem], days: Sequence[DaySlots], rules: RewearRules, target: int
) -> bool:
    """Brute force: some outfit per day keeps every rule and reaches ``target`` bases."""
    owned = _Owned.of(chosen)
    per_day: list[list[list[int]]] = []
    for day in days:
        fit = [i for i in chosen if fits_slot(i, day)]
        ids = {c: [i.id for i in fit if i.category is c] for c in SLOT_CATEGORIES}
        bases: list[list[int]] = [[d] for d in ids[Category.DRESS]]
        tops: list[int | None] = list(ids[Category.TOP]) if owned.tops else [None]
        bottoms: list[int | None] = list(ids[Category.BOTTOM]) if owned.bottoms else [None]
        bases += [
            [i for i in (t, b) if i is not None]
            for t, b in itertools.product(tops, bottoms)
            if t is not None or b is not None
        ]
        if not day.need_base:
            bases = [[]]
        shoes: list[list[int]] = [[s] for s in ids[Category.SHOES]] if day.need_shoes else [[]]
        outer: list[list[int]] = (
            [[o] for o in ids[Category.OUTERWEAR]] if day.need_outerwear else [[]]
        )
        options = [b + s + o for b, s, o in itertools.product(bases, shoes, outer)]
        if not options:
            return False
        per_day.append(options)
    categories = {i.id: i.category for i in chosen}
    for pick in itertools.product(*per_day):
        outfits = [(d.day_number, ids) for d, ids in zip(days, pick, strict=True)]
        if conflicts(outfits, categories, rules):
            continue
        if distinct_bases([list(ids) for ids in pick], categories) >= target:
            return True
    return False


small_trips = st.tuples(slot_items(max_per_category=2), day_slots(max_days=3), rewear_rules())


@given(
    st.lists(st.integers(min_value=1, max_value=1000), min_size=2, max_size=11, unique=True),
    st.sampled_from(list(Category)),
    st.integers(min_value=0, max_value=9),
)
def test_swap_preserves_size_and_other_item_positions(
    ids: list[int], category: Category, index: int
) -> None:
    worn, replacement_id = ids[:-1], ids[-1]
    index %= len(worn)
    original = ClosetItem(
        id=worn[index], category=category, warmth=2, rain_suitable=False, formality=2
    )
    replacement = original.model_copy(update={"id": replacement_id})
    outfit = TripDayOutfit(day_number=1, item_ids=tuple(worn), explanation="Original outfit.")

    changed = swap_outfit_item(outfit, original, replacement)

    assert changed.day_number == outfit.day_number
    assert changed.item_ids == (*worn[:index], replacement_id, *worn[index + 1 :])
    assert swap_outfit_item(changed, replacement, original).item_ids == outfit.item_ids


@given(small_trips)
def test_p1_p2_every_day_is_covered_within_the_rules(
    trip: tuple[list[ClosetItem], list[DaySlots], RewearRules],
) -> None:
    items, days, rules = trip
    result = select_capsule_for(days, items, rules)
    chosen = [i for i in items if i.id in result.capsule.item_ids]
    # P2, independently of the search's own feasibility check.
    assert assignment_exists(chosen, result.days, result.rules, result.capsule.distinct_target)
    # P1: whatever was relaxed for a day is listed as uncovered for that day.
    owned = {i.category for i in items}
    for before, after in zip(days, result.days, strict=True):
        if (before.need_outerwear and after.needs != before.needs) or (
            before.need_outerwear and not after.need_outerwear
        ):
            assert any(u.startswith(f"day {before.day_number}:") for u in result.capsule.uncovered)
        if after.relax_base_formality or after.relax_shoes_formality:
            assert any(u.startswith(f"day {before.day_number}:") for u in result.capsule.uncovered)
        if Category.SHOES in owned:
            assert after.need_shoes
    assert set(result.capsule.item_ids) <= {i.id for i in items if not i.deleted}


@given(small_trips)
def test_p3_same_inputs_same_capsule(
    trip: tuple[list[ClosetItem], list[DaySlots], RewearRules],
) -> None:
    items, days, rules = trip
    first = select_capsule_for(days, items, rules)
    second = select_capsule_for(list(days), [i.model_copy() for i in items], rules)
    assert first == second


@given(st.tuples(slot_items(max_per_category=2), day_slots(max_days=4), rewear_rules()))
def test_p4_capsule_matches_brute_force(
    trip: tuple[list[ClosetItem], list[DaySlots], RewearRules],
) -> None:
    items, days, rules = trip
    result = select_capsule_for(days, items, rules)
    slots, _, pool, used_rules, target, _ = prepare(days, items, rules, per_category=10)
    everything = [i for c in SLOT_CATEGORIES for i in pool[c]]
    owned = _Owned.of(items)
    best: tuple[int, float] | None = None
    for size in range(len(everything) + 1):
        bulks = [
            packed_bulk(subset)
            for subset in itertools.combinations(everything, size)
            if feasible(subset, slots, used_rules, target, owned)
        ]
        if bulks:
            best = (size, min(bulks))
            break
    assert best is not None  # the whole pool is always feasible
    assert not result.capsule.limit_reached
    assert (len(result.capsule.item_ids), result.capsule.bulk_total) == best


@given(itineraries(), rewear_rules())
def test_p8_itinerary_and_rules_round_trip_through_json(
    itinerary: TripItinerary, rules: RewearRules
) -> None:
    assert TripItinerary.model_validate_json(itinerary.model_dump_json()) == itinerary
    assert RewearRules.model_validate_json(rules.model_dump_json()) == rules


@given(slot_items(max_per_category=3))
def test_p9_bulk_is_never_negative_and_travel_day_items_are_free(
    items: list[ClosetItem],
) -> None:
    assert all(bulk(i) >= 0 for i in items)
    worn = travel_day_items(items)
    assert len(worn) <= 2
    expected = sum(bulk(i) for i in items if i.id not in worn)
    assert packed_bulk(items) == expected


@st.composite
def planned_trips(
    draw: st.DrawFn,
) -> tuple[list[ClosetItem], list[TripDayOutfit], LuggageSize, RewearRules]:
    closet = draw(slot_items(max_per_category=3).filter(bool))
    ids = [i.id for i in closet]
    days = draw(st.integers(min_value=1, max_value=14))
    outfits = [
        TripDayOutfit(
            day_number=n,
            item_ids=tuple(draw(st.lists(st.sampled_from(ids), min_size=1, max_size=4))),
            explanation="x",
        )
        for n in range(1, days + 1)
    ]
    return closet, outfits, draw(st.sampled_from(list(LuggageSize))), draw(rewear_rules())


@given(planned_trips())
def test_p5_p6_checklist_matches_outfits_and_overflow_is_explained(
    trip: tuple[list[ClosetItem], list[TripDayOutfit], LuggageSize, RewearRules],
) -> None:
    closet, outfits, luggage, rules = trip
    result = pack(outfits, closet, luggage, rules)
    used = {i for o in outfits for i in o.item_ids}
    # P5: exactly the used items; every matrix row has a day; no day is dropped.
    assert {c.item_id for c in result.checklist} == used
    assert [r.item_id for r in result.matrix] == [c.item_id for c in result.checklist]
    assert all(r.days for r in result.matrix)
    assert {d for r in result.matrix for d in r.days} == {o.day_number for o in outfits}
    # P6: within budget, or over by a positive amount with an explanation.
    if result.bulk_packed <= result.budget:
        assert result.overflow is None
    else:
        assert result.overflow is not None
        assert result.over_budget_by == result.bulk_packed - result.budget > 0
        assert result.overflow.message.startswith("This may not fit your")


@given(planned_trips(), st.randoms(use_true_random=False))
def test_p3_packing_is_deterministic(
    trip: tuple[list[ClosetItem], list[TripDayOutfit], LuggageSize, RewearRules],
    rng: random.Random,
) -> None:
    closet, outfits, luggage, rules = trip
    shuffled = list(closet)
    rng.shuffle(shuffled)
    assert pack(outfits, shuffled, luggage, rules) == pack(outfits, closet, luggage, rules)


@st.composite
def refinements(draw: st.DrawFn) -> tuple[tuple[TripDayOutfit, ...], list[ChangedDay]]:
    count = draw(st.integers(min_value=1, max_value=14))
    ids = st.lists(st.integers(min_value=1, max_value=40), min_size=1, max_size=5)
    saved = tuple(
        TripDayOutfit(
            day_number=n,
            item_ids=tuple(draw(ids)),
            explanation=draw(texts(30)),
            changed_reason=draw(st.none() | texts(20)),
        )
        for n in range(1, count + 1)
    )
    changed_days = draw(st.sets(st.integers(min_value=1, max_value=count), min_size=1))
    changes = [
        ChangedDay(day_number=n, item_ids=draw(ids), explanation="New.", reason="Asked")
        for n in sorted(changed_days)
    ]
    return saved, changes


@given(refinements())
def test_p7_unchanged_days_are_identical_after_a_merge(
    case: tuple[tuple[TripDayOutfit, ...], list[ChangedDay]],
) -> None:
    saved, changes = case
    merged = merge_changed(saved, changes)
    by_day = {c.day_number: c for c in changes}
    assert [o.day_number for o in merged] == [o.day_number for o in saved]
    for before, after in zip(saved, merged, strict=True):
        change = by_day.get(before.day_number)
        if change is None:
            assert after == before
        else:
            assert list(after.item_ids) == change.item_ids
            assert after.changed_reason == change.reason
