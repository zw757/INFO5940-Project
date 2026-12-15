"""Trips end to end with a fake AI: the 10 sample itineraries, the planning job, refinement.

U4-Q1 (NFR-Q.2 to Q.4), U4-Q3, U4-Q4, U4-S4 (injection layer 3); FD flows F1 to F6.
The AI's answers come from ``SolvingLLM`` (valid by the real validator) unless a test
scripts them; the network is ``U4Network``. Everything is invented.
"""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

import pytest

from closetcast.agent.llm import UserMessage
from closetcast.container import AppContainer
from closetcast.db.closet import ClosetRepository
from closetcast.domain.errors import (
    ClosetCastError,
    LLMOutputInvalidError,
    LLMUnavailableError,
    NotFoundError,
    PlanNotFoundError,
    TripNotReadyError,
)
from closetcast.domain.models import (
    ChangedDay,
    ClosetItem,
    GapItem,
    JobState,
    LuggageSize,
    Outfit,
    RefineRequest,
    RewearKind,
    RewearRule,
    RewearRules,
    Trip,
    TripPlanningContext,
    TripRefinementOutput,
    TripStatus,
)
from closetcast.domain.weather_rules import check_weather_fit
from closetcast.services.itinerary import with_start_date
from tests.fakes.llm import final
from tests.support.app import make_container
from tests.support.fixed import FixedClock
from tests.support.pdf import text_pdf
from tests.support.u4_app import (
    SampleItinerary,
    SolvingLLM,
    U4Network,
    capture_engine,
    make_u4_container,
    sample_closet,
    sample_itineraries,
)

SAMPLES = list(sample_itineraries())


async def plan_sample(container: AppContainer, llm: SolvingLLM, sample: SampleItinerary) -> Trip:
    llm.structured_script.append(sample.parsed)
    start = None if sample.parsed.days[0].day else date(2027, 2, 5)
    if sample.pdf:
        trip, draft = await container.trips.parse(
            pdf=text_pdf(*sample.text.splitlines()), start_date=start
        )
    else:
        trip, draft = await container.trips.parse(text=sample.text, start_date=start)
    assert not draft.start_date_required
    await container.trips.confirm(trip.id, draft.itinerary)
    await container.runner.drain()
    return container.trips.get_trip(trip.id)


def closet_of(container: AppContainer, include_deleted: bool = False) -> list[ClosetItem]:
    return ClosetRepository(container.db, container.clock).all_items(
        include_deleted=include_deleted
    )


# --------------------------------------------------------------- the 10 sample itineraries


def test_the_samples_cover_the_planned_shapes() -> None:
    assert len(SAMPLES) == 10
    lengths = [len(s.parsed.days) for s in SAMPLES]
    assert min(lengths) == 2 and max(lengths) == 14
    assert sum(len({c for d in s.parsed.days for c in d.cities}) > 1 for s in SAMPLES) >= 3
    assert sum(any(d.travel_day for d in s.parsed.days) for s in SAMPLES) >= 2
    assert sum(s.pdf for s in SAMPLES) == 2


@pytest.mark.parametrize("sample", SAMPLES, ids=[s.name for s in SAMPLES])
async def test_sample_itinerary_plans_end_to_end(tmp_path: Path, sample: SampleItinerary) -> None:
    container, llm, _ = make_u4_container(tmp_path)
    trip = await plan_sample(container, llm, sample)
    assert trip.status is TripStatus.READY and trip.plan is not None
    plan = trip.plan
    n = len(sample.parsed.days)
    # Every day has an outfit, in order.
    assert [o.day_number for o in plan.outfits] == list(range(1, n + 1))
    # NFR-Q.4: every used item is packed, and nothing else.
    used = {i for o in plan.outfits for i in o.item_ids}
    assert {c.item_id for c in plan.packing.checklist} == used
    # NFR-Q.3: closet faithfulness.
    closet = {item.id: item for item in closet_of(container)}
    assert used <= set(closet)
    # NFR-Q.2: every day's outfit fits its weather.
    items = list(closet.values())
    for day, outfit in zip(plan.days, plan.outfits, strict=True):
        fit = check_weather_fit(
            Outfit(item_ids=list(outfit.item_ids), explanation="check"),
            items,
            day.combined,
            container.profile.get().sensitivity,
        )
        assert fit.violations == [], (day.day_number, fit.violations)
    # The trip AI saw the capsule only (U4-SC3), and one call was enough.
    trip_turns = [t for t in llm.turns if t.purpose == "trip"]
    assert len(trip_turns) == 1


# ------------------------------------------------------------------------ helpers

BOSTON, LISBON_PORTO, BARCELONA = SAMPLES[0], SAMPLES[1], SAMPLES[2]
NEVER = RewearRule(kind=RewearKind.NEVER)


async def planned(
    tmp_path: Path, sample: SampleItinerary = LISBON_PORTO
) -> tuple[AppContainer, SolvingLLM, U4Network, Trip]:
    container, llm, network = make_u4_container(tmp_path)
    trip = await plan_sample(container, llm, sample)
    assert trip.status is TripStatus.READY
    return container, llm, network, trip


def refinement(*days: tuple[int, list[int]]) -> TripRefinementOutput:
    return TripRefinementOutput(
        changed_days=[
            ChangedDay(day_number=n, item_ids=ids, explanation="Changed.", reason="Asked for")
            for n, ids in days
        ]
    )


def used_ids(trip: Trip) -> set[int]:
    assert trip.plan is not None
    return {i for o in trip.plan.outfits for i in o.item_ids}


def user_data(llm: SolvingLLM, purpose: str) -> str:
    turn = [t for t in llm.turns if t.purpose == purpose][-1]
    assert len(turn.messages) >= 2
    message = turn.messages[1]
    assert isinstance(message, UserMessage)
    return message.text


# ------------------------------------------------------------------------ the job


async def test_progress_runs_through_the_planned_values(tmp_path: Path) -> None:
    container, llm, _ = make_u4_container(tmp_path)
    seen: list[int] = []
    real = container.jobs.update_progress

    def spy(job_id: int, progress: int) -> bool:
        seen.append(progress)
        return real(job_id, progress)

    container.jobs.update_progress = spy  # type: ignore[method-assign]
    trip = await plan_sample(container, llm, BOSTON)  # one place: progress 30 to 59
    assert trip.status is TripStatus.READY
    assert seen[0] == 10 and seen[-3:] == [70, 90, 100] and 60 in seen
    assert seen == sorted(seen)
    assert any(30 <= p <= 59 for p in seen)
    assert trip.job_id is not None
    job = container.jobs.get(trip.job_id)
    assert job is not None and job.state is JobState.SUCCEEDED and job.progress == 100


async def test_a_failed_replan_keeps_the_last_good_plan(tmp_path: Path) -> None:
    container, llm, _, trip = await planned(tmp_path)
    assert trip.plan is not None
    llm.script += [final("not json"), final("still not json")]  # invalid twice
    rules = RewearRules(top=NEVER)
    container.trips.update_settings(trip.id, rules, LuggageSize.CHECKED)
    await container.runner.drain()
    failed = container.trips.get_trip(trip.id)
    assert failed.status is TripStatus.FAILED and failed.error_code == "LLM_OUTPUT_INVALID"
    assert failed.plan == trip.plan and failed.itinerary == trip.itinerary  # nothing changed
    # "Try again" re-plans from the saved days.
    container.trips.replan(trip.id)
    await container.runner.drain()
    again = container.trips.get_trip(trip.id)
    assert again.status is TripStatus.READY and again.previous is not None


async def test_a_temporary_failure_is_retried_later(tmp_path: Path) -> None:
    container, llm, _ = make_u4_container(tmp_path)
    llm.script.append(LLMUnavailableError())
    llm.structured_script.append(BOSTON.parsed)
    trip, draft = await container.trips.parse(text=BOSTON.text)
    await container.trips.confirm(trip.id, draft.itinerary)
    await container.runner.drain()
    waiting = container.trips.view(trip.id)
    assert isinstance(waiting.trip, Trip) and waiting.trip.status is TripStatus.PLANNING
    assert waiting.job is not None and waiting.job.state is JobState.WAITING_RETRY
    container.clock.advance(11)  # type: ignore[attr-defined]
    await container.runner.drain()
    assert container.trips.get_trip(trip.id).status is TripStatus.READY


async def test_an_interrupted_job_restarts_after_a_restart(tmp_path: Path) -> None:
    container, llm, network = make_u4_container(tmp_path)
    llm.structured_script.append(BOSTON.parsed)
    trip, draft = await container.trips.parse(text=BOSTON.text)
    await container.trips.confirm(trip.id, draft.itinerary)
    assert container.jobs.claim_next() is not None  # running when the app stops
    await container.aclose()

    llm2 = SolvingLLM()
    restarted = make_container(tmp_path, llm=llm2, clock=FixedClock(), cities=network)
    capture_engine(restarted, llm2)
    await restarted.runner.drain()
    assert restarted.trips.get_trip(trip.id).status is TripStatus.READY
    await restarted.aclose()


async def test_a_rewear_change_replans_without_fetching_weather(tmp_path: Path) -> None:
    container, _, network, trip = await planned(tmp_path, BARCELONA)
    calls = (network.forecast_calls, network.archive_calls, len(network.place_queries))
    rules = RewearRules(top=RewearRule(kind=RewearKind.AFTER_DAYS, days=3))
    container.trips.update_settings(trip.id, rules, LuggageSize.CARRY_ON)
    await container.runner.drain()
    replanned = container.trips.get_trip(trip.id)
    assert replanned.status is TripStatus.READY and replanned.itinerary.rewear == rules
    assert replanned.plan is not None and replanned.plan.packing.rewear_conflicts == ()
    assert replanned.previous is not None and replanned.previous.plan == trip.plan
    assert (network.forecast_calls, network.archive_calls, len(network.place_queries)) == calls


async def test_a_deleted_item_still_shows_until_replanned(tmp_path: Path) -> None:
    container, _, _, trip = await planned(tmp_path)
    gone = sorted(used_ids(trip))[0]
    container.closet.delete_item(gone)
    kept = container.trips.view(trip.id).trip
    assert isinstance(kept, Trip) and gone in used_ids(kept)  # BR-ST3: shown as removed
    container.trips.replan(trip.id)
    await container.runner.drain()
    assert gone not in used_ids(container.trips.get_trip(trip.id))


# ------------------------------------------------------------------ injection layer 3


async def test_hostile_planning_output_is_rejected_then_corrected(tmp_path: Path) -> None:
    container, llm, _ = make_u4_container(tmp_path)
    hostile = {"days": [{"day_number": 1, "item_ids": [999], "explanation": "x"}]}
    llm.script.append(final(hostile))  # unknown item, a missing day
    trip = await plan_sample(container, llm, BOSTON)
    assert trip.status is TripStatus.READY
    trip_turns = [t for t in llm.turns if t.purpose == "trip"]
    assert len(trip_turns) == 2  # one corrective retry
    assert 999 not in used_ids(trip)


async def test_hostile_planning_output_twice_fails_the_job(tmp_path: Path) -> None:
    container, llm, _ = make_u4_container(tmp_path)
    outside = {"days": [{"day_number": n, "item_ids": [1, 15, 27], "explanation": "x"}
                        for n in (1, 2)]}  # fmt: skip
    llm.script += [final(outside), final({"days": []})]
    trip = await plan_sample(container, llm, BOSTON)
    assert trip.status is TripStatus.FAILED and trip.plan is None
    assert trip.error_code == "LLM_OUTPUT_INVALID"


# ------------------------------------------------------------------------ refinement


async def test_refining_a_named_day_changes_only_that_day(tmp_path: Path) -> None:
    container, llm, _, trip = await planned(tmp_path)
    assert trip.plan is not None
    llm.refine_days = [2]
    revised = await container.trip_refinement.refine_trip(
        trip.id, RefineRequest(feedback="SECRETFEEDBACK: make day 2 warmer")
    )
    assert revised.plan is not None
    before, after = trip.plan.outfits, revised.plan.outfits
    assert after[1] != before[1] and after[1].changed_reason
    assert [o for i, o in enumerate(after) if i != 1] == [o for i, o in enumerate(before) if i != 1]
    assert revised.plan.last_changed_days == (2,)
    assert revised.previous is not None and revised.previous.plan == trip.plan
    # US-8.3: packing follows the new outfits.
    assert {c.item_id for c in revised.plan.packing.checklist} == used_ids(revised)
    # The whole closet is offered; the feedback stays in user data.
    context = llm.captured[-1].context
    assert isinstance(context, TripPlanningContext)
    assert len(context.items) == len(closet_of(container)) and context.named_days == [2]
    assert "SECRETFEEDBACK" in user_data(llm, "refine_trip")
    assert "SECRETFEEDBACK" not in context.model_dump_json()


async def test_trip_wide_feedback_may_change_any_day(tmp_path: Path) -> None:
    container, llm, _, trip = await planned(tmp_path)
    llm.refine_days = [1, 4]
    revised = await container.trip_refinement.refine_trip(
        trip.id, RefineRequest(feedback="Nothing too formal this trip")
    )
    assert revised.plan is not None and revised.plan.last_changed_days == (1, 4)


async def test_changes_outside_the_named_days_keep_the_plan(tmp_path: Path) -> None:
    container, llm, _, trip = await planned(tmp_path)
    assert trip.plan is not None
    day1 = list(trip.plan.outfits[0].item_ids)
    llm.script += [final(refinement((1, day1))), final(refinement((1, day1)))]
    with pytest.raises(ClosetCastError) as exc:
        await container.trip_refinement.refine_trip(
            trip.id, RefineRequest(feedback="Day 3 needs better shoes")
        )
    assert exc.value.code == "REFINEMENT_OUT_OF_SCOPE"
    assert container.trips.get_trip(trip.id) == trip


async def test_an_unknown_item_twice_keeps_the_plan(tmp_path: Path) -> None:
    container, llm, _, trip = await planned(tmp_path)
    llm.script += [final(refinement((2, [999, 15, 27]))), final(refinement((2, [998])))]
    with pytest.raises(ClosetCastError) as exc:
        await container.trip_refinement.refine_trip(
            trip.id, RefineRequest(feedback="Use my green scarf on day 2")
        )
    assert exc.value.code == "LLM_OUTPUT_INVALID"
    assert container.trips.get_trip(trip.id) == trip


async def test_an_unknown_item_once_is_corrected(tmp_path: Path) -> None:
    container, llm, _, trip = await planned(tmp_path)
    llm.script.append(final(refinement((2, [999]))))
    llm.refine_days = [2]
    revised = await container.trip_refinement.refine_trip(
        trip.id, RefineRequest(feedback="Day 2 please")
    )
    assert revised.plan is not None and revised.plan.last_changed_days == (2,)
    assert len([t for t in llm.turns if t.purpose == "refine_trip"]) == 2


async def test_no_refinement_while_planning(tmp_path: Path) -> None:
    container, llm, _, trip = await planned(tmp_path)
    container.trips.replan(trip.id)  # queued, not run
    with pytest.raises(TripNotReadyError):
        await container.trip_refinement.refine_trip(trip.id, RefineRequest(feedback="Day 1"))
    with pytest.raises(TripNotReadyError):
        container.trips.update_settings(trip.id, RewearRules(), LuggageSize.CARRY_ON)


# ------------------------------------------------------------------------ other flows


async def test_an_unreadable_answer_gives_an_empty_review_page(tmp_path: Path) -> None:
    container, llm, _ = make_u4_container(tmp_path)
    llm.structured_script.append(LLMOutputInvalidError())
    trip, draft = await container.trips.parse(text="We go somewhere, sometime.")
    assert draft.itinerary.days == () and draft.found == 0
    assert container.trips.get_trip(trip.id).status is TripStatus.DRAFT


async def test_confirm_checks_cities_and_dates(tmp_path: Path) -> None:
    container, llm, _ = make_u4_container(tmp_path)
    llm.structured_script.append(SAMPLES[8].parsed)  # undated
    trip, draft = await container.trips.parse(text=SAMPLES[8].text)
    assert draft.start_date_required
    with pytest.raises(ClosetCastError) as exc:
        await container.trips.confirm(trip.id, draft.itinerary)
    assert exc.value.code == "TRIP_START_DATE_REQUIRED"
    dated = with_start_date(draft.itinerary, date(2027, 2, 5))
    first = dated.days[0].model_copy(update={"cities": ("Atlantis",)})
    unknown = dated.model_copy(update={"days": (first, *dated.days[1:])})
    with pytest.raises(ClosetCastError) as exc:
        await container.trips.confirm(trip.id, unknown)
    assert exc.value.code == "CITY_NOT_FOUND"
    assert [f.field for f in exc.value.fields] == ["day-1-city-1"]
    assert container.jobs.claim_next() is None  # nothing was queued


async def test_refresh_weather_lists_days_that_no_longer_fit(tmp_path: Path) -> None:
    network = U4Network()
    network.shift = 25.0  # planned in a warm spell: no outer layer needed
    container, llm, _ = make_u4_container(tmp_path, network=network)
    trip = await plan_sample(container, llm, BOSTON)
    assert trip.plan is not None and not any(d.needs.outerwear_required for d in trip.plan.days)
    network.shift = 0.0  # back to a Boston December
    container.clock.advance(4 * 3600)  # type: ignore[attr-defined]  # past the 3 h forecast cache
    refreshed = await container.trips.refresh_weather(trip.id)
    assert refreshed.trip.plan is not None
    days = refreshed.trip.plan.days
    assert all(d.needs.outerwear_required for d in days)
    assert days[0].combined.temp_max_c < trip.plan.days[0].combined.temp_max_c
    assert refreshed.days_not_fitting == (1, 2)  # no coat on either day
    assert refreshed.trip.plan.outfits == trip.plan.outfits  # never re-planned (BR-TW3)
    assert refreshed.trip.previous == trip.previous  # no new version


async def test_restore_swaps_with_the_previous_version(tmp_path: Path) -> None:
    container, llm, _, trip = await planned(tmp_path)
    with pytest.raises(PlanNotFoundError):
        container.trips.restore_previous(trip.id)
    llm.refine_days = [2]
    revised = await container.trip_refinement.refine_trip(
        trip.id, RefineRequest(feedback="Day 2 warmer")
    )
    restored = container.trips.restore_previous(trip.id)
    assert restored.plan is not None and trip.plan is not None
    assert restored.plan.outfits == trip.plan.outfits
    assert restored.previous is not None and revised.plan is not None
    assert restored.previous.plan.outfits == revised.plan.outfits


async def test_trips_list_newest_first_and_delete(tmp_path: Path) -> None:
    container, llm, _, first = await planned(tmp_path, BOSTON)
    container.clock.advance(60)  # type: ignore[attr-defined]
    second = await plan_sample(container, llm, BARCELONA)
    assert [s.id for s in container.trips.summaries()] == [second.id, first.id]
    container.trips.delete(first.id)
    assert [s.id for s in container.trips.summaries()] == [second.id]
    with pytest.raises(NotFoundError):
        container.trips.get_trip(first.id)


async def test_logs_and_storage_carry_no_user_text(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    container, llm, _, trip = await planned(tmp_path)
    llm.refine_days = [2]
    await container.trip_refinement.refine_trip(
        trip.id, RefineRequest(feedback="SECRETFEEDBACK for day 2")
    )
    for record in caplog.records:
        assert "SECRETFEEDBACK" not in str(record.__dict__)
        assert "walking tour" not in str(record.__dict__)
    u4 = [r for r in caplog.records if r.name == "closetcast.u4"]
    assert {getattr(r, "use_case", None) for r in u4} >= {"trip", "refine_trip"}
    await container.aclose()
    assert b"SECRETFEEDBACK" not in container.settings.database_path.read_bytes()


async def test_missing_clothes_become_gaps_on_the_trip(tmp_path: Path) -> None:
    """US-6.5: a winter trip with no outerwear lists what to buy, and U2's gaps see it."""
    no_coats = [entry for entry in sample_closet() if entry[1]["category"] != "outerwear"]
    container, llm, _ = make_u4_container(tmp_path, closet=no_coats)
    montreal = next(s for s in SAMPLES if s.name == "06_montreal_winter")
    trip = await plan_sample(container, llm, montreal)
    assert trip.status is TripStatus.READY and trip.plan is not None
    assert trip.plan.capsule.uncovered and trip.plan.gaps
    assert GapItem.OUTERWEAR in {g.gap.item for g in trip.plan.gaps}
    assert container.gaps.find(trip.plan.needs) == list(trip.plan.gaps)
