"""TripRepository: round trips, versions, index rows, unreadable content (U4 NFR design 2)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta

import pytest
from sqlmodel import select

from closetcast.db.plans import PlanRepository
from closetcast.db.session import Database
from closetcast.db.tables import PlanItemRow, PlanNeedsRow, TripRow
from closetcast.db.trips import FORMAT_VERSION, TripRepository
from closetcast.domain.errors import NotFoundError, PlanNotFoundError, TripNotReadyError
from closetcast.domain.models import (
    DayNeeds,
    LuggageSize,
    PlanKind,
    PlanRef,
    Trip,
    TripItinerary,
    TripPlan,
    TripStatus,
    UnreadableTrip,
)
from tests.strategies.u4 import make_plan
from tests.support.fixed import FixedClock

TODAY = date(2026, 12, 11)  # FixedClock's day
START = date(2027, 3, 15)


def itinerary(start: date = START, days: int = 2, city: str = "Lisbon") -> TripItinerary:
    return TripItinerary.model_validate(
        {
            "start_date": start.isoformat(),
            "days": [
                {"day": (start + timedelta(days=i)).isoformat(), "cities": [city]}
                for i in range(days)
            ],
        }
    )


def with_needs(plan: TripPlan, trip: Trip) -> TripPlan:
    ref = PlanRef(kind=PlanKind.TRIP, id=trip.id, label=trip.title)
    return plan.model_copy(
        update={"needs": tuple(DayNeeds(plan=ref, day=d.day) for d in plan.days)}
    )


def build(shift: int, days: int = 2) -> Callable[[Trip], tuple[TripItinerary, TripPlan]]:
    def run(trip: Trip) -> tuple[TripItinerary, TripPlan]:
        return trip.itinerary, with_needs(make_plan(days, start=START, shift=shift), trip)

    return run


@pytest.fixture
def repo(database: Database, clock: FixedClock) -> TripRepository:
    return TripRepository(database, clock)


def index(database: Database, trip_id: int) -> tuple[set[int], list[date]]:
    with database.session_scope() as session:
        items = {
            r.item_id
            for r in session.exec(select(PlanItemRow))
            if r.plan_kind == "trip" and r.plan_id == trip_id
        }
        needs = sorted(
            r.day
            for r in session.exec(select(PlanNeedsRow))
            if r.plan_kind == "trip" and r.plan_id == trip_id
        )
    return items, needs


def test_draft_round_trip_writes_no_index_rows(repo: TripRepository, database: Database) -> None:
    trip = repo.create(itinerary())
    assert trip.status is TripStatus.DRAFT and trip.plan is None
    assert repo.get(trip.id) == trip
    assert trip.title == "Lisbon"
    assert index(database, trip.id) == (set(), [])
    edited = repo.update_draft(trip.id, itinerary(city="Porto", days=3))
    assert edited.title == "Porto" and edited.itinerary.end_date == START + timedelta(days=2)
    assert repo.get(trip.id) == edited


def test_planning_twice_is_refused(repo: TripRepository) -> None:
    trip = repo.create(itinerary())
    repo.start_planning(trip.id, job_id=7)
    with pytest.raises(TripNotReadyError):
        repo.start_planning(trip.id, job_id=8)
    with pytest.raises(TripNotReadyError):
        repo.update_draft(trip.id, itinerary())
    saved = repo.get(trip.id)
    assert isinstance(saved, Trip) and saved.job_id == 7


def test_first_and_second_plan_and_index_rows(
    repo: TripRepository, database: Database, clock: FixedClock
) -> None:
    trip = repo.create(itinerary())
    first = repo.save_plan(trip.id, build(shift=0))
    assert first.status is TripStatus.READY and first.previous is None
    assert first.plan is not None and first.plan.saved_at == clock.now()
    assert repo.get(trip.id) == first
    # Day n wears top 1 + (n + shift) % 4, bottom 5 + n % 2, outerwear 7.
    assert index(database, trip.id) == ({2, 3, 5, 6, 7}, [START, START + timedelta(days=1)])
    second = repo.save_plan(trip.id, build(shift=2))
    assert second.previous is not None and second.previous.plan == first.plan
    assert repo.get(trip.id) == second
    items, needs = index(database, trip.id)
    assert items == {1, 2, 3, 4, 5, 6, 7}  # both versions count as used (BR-PV4)
    assert needs == [START, START + timedelta(days=1)]  # current plan's days only


def test_restore_swaps_in_storage(repo: TripRepository, database: Database) -> None:
    trip = repo.create(itinerary())
    first = repo.save_plan(trip.id, build(shift=0))
    second = repo.save_plan(trip.id, build(shift=1))
    regapped: list[int] = []

    def regap(t: Trip) -> Trip:
        regapped.append(t.id)
        return t

    restored = repo.restore_previous(trip.id, regap)
    assert regapped == [trip.id]
    assert restored.plan == first.plan
    assert restored.previous is not None and restored.previous.plan == second.plan
    assert repo.get(trip.id) == restored
    back = repo.restore_previous(trip.id, regap)
    assert back.plan == second.plan


def test_a_failing_build_changes_nothing(repo: TripRepository, database: Database) -> None:
    trip = repo.create(itinerary())
    saved = repo.save_plan(trip.id, build(shift=0))

    def broken(_: Trip) -> tuple[TripItinerary, TripPlan]:
        raise RuntimeError("planning failed")

    with pytest.raises(RuntimeError):
        repo.save_plan(trip.id, broken)
    assert repo.get(trip.id) == saved
    assert index(database, trip.id)[0] == {2, 3, 5, 6, 7}


def test_failure_keeps_the_last_good_plan(repo: TripRepository) -> None:
    trip = repo.create(itinerary())
    saved = repo.save_plan(trip.id, build(shift=0))
    repo.start_planning(trip.id, job_id=3)
    repo.mark_failed(trip.id, "LLM_OUTPUT_INVALID")
    failed = repo.get(trip.id)
    assert isinstance(failed, Trip)
    assert failed.status is TripStatus.FAILED and failed.error_code == "LLM_OUTPUT_INVALID"
    assert failed.plan == saved.plan


def test_missing_trips(repo: TripRepository) -> None:
    assert repo.get(99) is None
    with pytest.raises(NotFoundError):
        repo.get_trip(99)
    with pytest.raises(NotFoundError):
        repo.start_planning(99, job_id=1)


def corrupt(database: Database, trip_id: int, **values: object) -> None:
    with database.session_scope() as session:
        row = session.get(TripRow, trip_id)
        assert row is not None
        for name, value in values.items():
            setattr(row, name, value)
        session.add(row)


def test_unreadable_content_is_reported_not_deleted(
    repo: TripRepository, database: Database, caplog: pytest.LogCaptureFixture
) -> None:
    trip = repo.create(itinerary())
    repo.save_plan(trip.id, build(shift=0))
    corrupt(database, trip.id, plan={"days": "nonsense SECRETPLAN"})
    unreadable = repo.get(trip.id)
    assert isinstance(unreadable, UnreadableTrip)
    assert unreadable.itinerary == trip.itinerary  # "Re-plan this trip" still possible
    assert "SECRETPLAN" not in caplog.text
    with pytest.raises(PlanNotFoundError):
        repo.get_trip(trip.id)
    [summary] = repo.summaries(TODAY)
    assert summary.title == "Lisbon" and not summary.readable
    # Re-planning starts again from the itinerary, with no versions.
    replanned = repo.save_plan(trip.id, build(shift=1))
    assert replanned.previous is None and repo.get(trip.id) == replanned


def test_other_format_versions_are_unreadable(repo: TripRepository, database: Database) -> None:
    trip = repo.create(itinerary())
    corrupt(database, trip.id, format_version=FORMAT_VERSION + 1)
    unreadable = repo.get(trip.id)
    assert isinstance(unreadable, UnreadableTrip) and unreadable.itinerary is None
    [summary] = repo.summaries(TODAY)
    assert not summary.readable and summary.start_date == START


def test_an_unreadable_previous_version_is_only_hidden(
    repo: TripRepository, database: Database
) -> None:
    trip = repo.create(itinerary())
    repo.save_plan(trip.id, build(shift=0))
    current = repo.save_plan(trip.id, build(shift=1))
    corrupt(database, trip.id, previous={"plan": 5})
    read = repo.get(trip.id)
    assert isinstance(read, Trip)
    assert read.plan == current.plan and read.previous is None


def test_list_newest_first_with_past_marked(repo: TripRepository, clock: FixedClock) -> None:
    created = []
    for start, city in [
        (START + timedelta(days=30), "Oslo"),
        (TODAY - timedelta(days=40), "Paris"),
        (None, None),
        (START, "Rome"),
    ]:
        trip = repo.create(itinerary(start, city=city) if start and city else TripItinerary())
        created.append(trip.id)
        clock.advance(60)
    summaries = repo.summaries(TODAY)
    assert [s.id for s in summaries] == list(reversed(created))
    assert [s.past for s in summaries] == [False, False, True, False]
    assert summaries[1].title == "New trip"
    assert summaries[0].luggage is LuggageSize.CARRY_ON


def test_u2_contracts_see_trips(
    repo: TripRepository, database: Database, clock: FixedClock
) -> None:
    plans = PlanRepository(database, clock)
    trip = repo.create(itinerary())
    assert not plans.is_item_used(7)
    repo.save_plan(trip.id, build(shift=0))
    assert plans.is_item_used(7) and not plans.is_item_used(1)
    needs = plans.upcoming_needs(TODAY)
    assert [n.day for n in needs] == [START, START + timedelta(days=1)]
    assert needs[0].plan.kind is PlanKind.TRIP
    assert plans.upcoming_needs(START + timedelta(days=2)) == []
