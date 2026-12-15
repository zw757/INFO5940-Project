"""Stateful test of trips and U2's contracts (PBT-06; U4 BR-PV4, BR-ST4).

Random sequences of creating trips, saving plans, restoring, starting and failing jobs.
After every step, ``is_item_used`` matches the items of both versions of every trip, and
``upcoming_needs`` matches the current plans' days only, compared with a plain model.
"""

from __future__ import annotations

import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from closetcast.db.plans import PlanRepository
from closetcast.db.trips import TripRepository
from closetcast.domain.errors import TripNotReadyError
from closetcast.domain.models import (
    DayNeeds,
    PlanKind,
    PlanRef,
    Trip,
    TripItinerary,
    TripPlan,
    TripStatus,
)
from tests.strategies.u4 import make_plan
from tests.support.db import make_db
from tests.support.fixed import FixedClock

TODAY = date(2026, 12, 11)
START = date(2027, 3, 15)
ITEMS = range(1, 9)


def itinerary(days: int) -> TripItinerary:
    return TripItinerary.model_validate(
        {
            "start_date": START.isoformat(),
            "days": [
                {"day": (START + timedelta(days=i)).isoformat(), "cities": ["Lisbon"]}
                for i in range(days)
            ],
        }
    )


def plan_for(trip: Trip, days: int, shift: int) -> TripPlan:
    plan = make_plan(days, start=START, shift=shift)
    ref = PlanRef(kind=PlanKind.TRIP, id=trip.id, label=trip.title)
    return plan.model_copy(
        update={"needs": tuple(DayNeeds(plan=ref, day=d.day) for d in plan.days)}
    )


def items_of(plan: TripPlan | None) -> set[int]:
    return {i for o in plan.outfits for i in o.item_ids} if plan else set()


class TripStorage(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.folder = Path(tempfile.mkdtemp(prefix="cc-trips-"))
        self.db = make_db(self.folder)
        clock = FixedClock()
        self.trips = TripRepository(self.db, clock)
        self.plans = PlanRepository(self.db, clock)
        # Model: trip id -> (current plan, previous plan, status)
        self.model: dict[int, tuple[TripPlan | None, TripPlan | None, TripStatus]] = {}

    def teardown(self) -> None:
        self.db.dispose()
        shutil.rmtree(self.folder, ignore_errors=True)

    @rule(days=st.integers(1, 3))
    def create(self, days: int) -> None:
        trip = self.trips.create(itinerary(days))
        self.model[trip.id] = (None, None, TripStatus.DRAFT)

    @precondition(lambda self: bool(self.model))
    @rule(data=st.data(), shift=st.integers(0, 3))
    def save_plan(self, data: st.DataObject, shift: int) -> None:
        trip_id = data.draw(st.sampled_from(sorted(self.model)))
        current, previous, _ = self.model[trip_id]
        days = len(self.trips.get_trip(trip_id).itinerary.days)
        saved = self.trips.save_plan(trip_id, lambda t: (t.itinerary, plan_for(t, days, shift)))
        assert saved.plan is not None
        self.model[trip_id] = (saved.plan, current if current else previous, TripStatus.READY)

    @precondition(lambda self: bool(self.model))
    @rule(data=st.data())
    def restore(self, data: st.DataObject) -> None:
        trip_id = data.draw(st.sampled_from(sorted(self.model)))
        current, previous, status = self.model[trip_id]
        if previous is None or current is None or status is TripStatus.PLANNING:
            return
        self.trips.restore_previous(trip_id, lambda t: t)
        self.model[trip_id] = (previous, current, TripStatus.READY)

    @precondition(lambda self: bool(self.model))
    @rule(data=st.data(), fail=st.booleans())
    def start_job(self, data: st.DataObject, fail: bool) -> None:
        trip_id = data.draw(st.sampled_from(sorted(self.model)))
        current, previous, status = self.model[trip_id]
        try:
            self.trips.start_planning(trip_id, job_id=1)
        except TripNotReadyError:
            assert status is TripStatus.PLANNING
            return
        assert status is not TripStatus.PLANNING
        if fail:
            self.trips.mark_failed(trip_id, "LLM_OUTPUT_INVALID")
            self.model[trip_id] = (current, previous, TripStatus.FAILED)
        else:
            self.model[trip_id] = (current, previous, TripStatus.PLANNING)

    @invariant()
    def items_in_either_version_count_as_used(self) -> None:
        used = set().union(*(items_of(c) | items_of(p) for c, p, _ in self.model.values()))
        for item_id in ITEMS:
            assert self.plans.is_item_used(item_id) == (item_id in used)

    @invariant()
    def only_current_days_are_upcoming_needs(self) -> None:
        expected = sorted(
            (d.day, trip_id)
            for trip_id, (current, _, _) in self.model.items()
            if current is not None
            for d in current.days
        )
        found = sorted((n.day, n.plan.id) for n in self.plans.upcoming_needs(TODAY))
        assert found == expected

    @invariant()
    def stored_versions_match(self) -> None:
        for trip_id, (current, previous, status) in self.model.items():
            trip = self.trips.get_trip(trip_id)
            assert trip.plan == current and trip.status is status
            assert (trip.previous.plan if trip.previous else None) == previous


TripStorage.TestCase.settings = settings(max_examples=20, stateful_step_count=15, deadline=None)
test_trip_storage = TripStorage.TestCase
