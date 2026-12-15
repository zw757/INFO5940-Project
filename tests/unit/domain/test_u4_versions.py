"""Trip versions: the current plan and one previous version (U4 BR-PV1 to PV4, P10)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st

from closetcast.domain.errors import PlanNotFoundError, TripNotReadyError
from closetcast.domain.models import (
    LuggageSize,
    RewearKind,
    RewearRule,
    RewearRules,
    TripItinerary,
    TripPlan,
    TripStatus,
)
from closetcast.domain.trip_versions import restore, save_new, used_item_ids
from tests.strategies.u4 import itineraries, make_plan, make_trip, saved_plans

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
LATER = datetime(2026, 12, 15, 13, 0, tzinfo=UTC)


def itinerary(luggage: LuggageSize = LuggageSize.CARRY_ON) -> TripItinerary:
    return TripItinerary.model_validate(
        {
            "start_date": "2027-03-15",
            "days": [{"day": "2027-03-15", "cities": ["Lisbon"]}],
            "luggage": luggage,
        }
    )


def test_first_plan_keeps_no_previous_version() -> None:
    trip = make_trip(itinerary())
    saved = save_new(trip, itinerary(), make_plan(1), NOW)
    assert saved.status is TripStatus.READY and saved.plan is not None
    assert saved.previous is None
    assert saved.updated_at == NOW


def test_new_plan_keeps_the_replaced_one_with_its_settings() -> None:
    first = make_plan(1, shift=0)
    trip = make_trip(itinerary(LuggageSize.CARRY_ON), first)
    stricter = itinerary(LuggageSize.PERSONAL_ITEM).model_copy(
        update={"rewear": RewearRules(top=RewearRule(kind=RewearKind.NEVER))}
    )
    second = make_plan(1, shift=1)
    saved = save_new(trip, stricter, second, NOW)
    assert saved.plan == second and saved.itinerary == stricter
    assert saved.previous is not None
    assert saved.previous.plan == first
    assert saved.previous.itinerary.luggage is LuggageSize.CARRY_ON
    # A third plan overwrites the older previous version.
    third = save_new(saved, stricter, make_plan(1, shift=2), LATER)
    assert third.previous is not None and third.previous.plan == second


def test_restore_swaps_and_can_be_undone() -> None:
    trip = save_new(
        make_trip(itinerary(), make_plan(2, shift=0)), itinerary(), make_plan(2, shift=1), NOW
    )
    restored = restore(trip, LATER)
    assert restored.plan == make_plan(2, shift=0)
    assert restored.previous is not None and restored.previous.plan == make_plan(2, shift=1)
    assert restore(restored, LATER).model_copy(update={"updated_at": NOW}) == trip.model_copy(
        update={"updated_at": NOW}
    )


def test_restore_is_refused_while_planning_or_without_a_previous_version() -> None:
    trip = save_new(make_trip(itinerary(), make_plan(1)), itinerary(), make_plan(1, shift=1), NOW)
    with pytest.raises(TripNotReadyError):
        restore(trip.model_copy(update={"status": TripStatus.PLANNING}), LATER)
    with pytest.raises(PlanNotFoundError):
        restore(make_trip(itinerary(), make_plan(1)), LATER)


def test_items_of_both_versions_count_as_used() -> None:
    trip = save_new(
        make_trip(itinerary(), make_plan(1, shift=0)), itinerary(), make_plan(1, shift=2), NOW
    )
    # Day 1 wears top 1 + (1 + shift) % 4: top 2 then top 4.
    assert used_item_ids(trip) == {2, 4, 6, 7}


@given(itineraries(confirmed=True), st.lists(saved_plans(), min_size=1, max_size=4))
def test_p10_one_previous_version_and_restore_twice_is_identity(
    start: TripItinerary, plans: list[TripPlan]
) -> None:
    trip = make_trip(start)
    for plan in plans:
        replaced = trip.plan
        trip = save_new(trip, start, plan, NOW)
        assert trip.plan == plan
        if replaced is None:
            assert trip.previous is None
        else:
            assert trip.previous is not None and trip.previous.plan == replaced
    if trip.previous is not None:
        assert restore(restore(trip, LATER), NOW) == trip.model_copy(update={"updated_at": NOW})
