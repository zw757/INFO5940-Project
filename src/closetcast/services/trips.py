"""Trips: parse, review, plan, re-plan, refresh weather, restore (U4 FD flows F1, F2, F4 to F6).

Planning runs as the ``plan_trip`` job (NFR design 1). A job never changes the trip until
it succeeds: the itinerary to plan travels in the job payload, and ``save_plan`` writes
the plan, the previous version and the index rows in one transaction (U4-R2, U4-R4).
A trip whose job failed for good shows "Planning failed" with the job's error code; the
service notices this when the trip is read, because the job runner has no failure hook.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel, ConfigDict

from closetcast.agent.engine import AgentEngine
from closetcast.db.closet import ClosetRepository
from closetcast.db.jobs import JobRepository
from closetcast.db.trips import TripRepository
from closetcast.domain.capsule import excused_for
from closetcast.domain.clock import Clock
from closetcast.domain.errors import (
    CityNotFoundError,
    ClosetCastError,
    FieldProblem,
    LLMOutputInvalidError,
    PlanNotFoundError,
    TripNotReadyError,
    ValidationFailedError,
)
from closetcast.domain.models import (
    ClosetItem,
    Job,
    JobState,
    JobType,
    LuggageSize,
    Outfit,
    RewearRules,
    Trip,
    TripDayContext,
    TripDayOutfit,
    TripItinerary,
    TripPlan,
    TripStatus,
    TripSummary,
    UnreadableTrip,
)
from closetcast.domain.trip_checks import TripChecks, swap_outfit_item, validate_swap
from closetcast.domain.trip_versions import plan_revision
from closetcast.domain.weather_rules import check_weather_fit
from closetcast.services.deadline import Deadline
from closetcast.services.gaps import GapService
from closetcast.services.itinerary import (
    ItineraryDraft,
    ItineraryParser,
    check_confirmed,
    check_day_count,
    check_itinerary_text,
    draft_from,
    pdf_itinerary_text,
    with_start_date,
)
from closetcast.services.profile import ProfileService
from closetcast.services.trip_context import TripContextBuilder, refresh_weather
from closetcast.services.trip_planning import (
    finish_plan,
    plan_outfits,
    trip_log,
    weather_as_of,
)
from closetcast.services.u3_context import U3Context
from closetcast.tools.geocoding import Geocoder

PARSE = "parse_itinerary"


class PlanTripPayload(BaseModel):
    """What one ``plan_trip`` job plans. ``reuse_days``: keep the saved days and weather
    (re-wear or luggage change, "Re-plan this trip"; FD flow F4)."""

    model_config = ConfigDict(extra="forbid")

    trip_id: int
    itinerary: TripItinerary
    reuse_days: bool = False


@dataclass(frozen=True)
class TripView:
    """A trip for the page, with the live job when one runs."""

    trip: Trip | UnreadableTrip
    job: Job | None = None


@dataclass(frozen=True)
class WeatherRefresh:
    trip: Trip
    days_not_fitting: tuple[int, ...]


@dataclass(frozen=True)
class SwapChoices:
    original: ClosetItem
    items: list[ClosetItem]
    revision: str


class TripService:
    def __init__(
        self,
        trips: TripRepository,
        jobs: JobRepository,
        enqueue: Callable[[JobType, dict[str, object]], Job],
        context: U3Context,
        closet: ClosetRepository,
        parser: ItineraryParser,
        builder: TripContextBuilder,
        geocoder: Geocoder,
        engine: AgentEngine,
        gaps: GapService,
        deadline: Deadline,
        clock: Clock,
        profile: ProfileService,
    ) -> None:
        self._trips = trips
        self._jobs = jobs
        self._enqueue = enqueue
        self._context = context
        self._closet = closet
        self._profile = profile
        self._parser = parser
        self._builder = builder
        self._geocoder = geocoder
        self._engine = engine
        self._gaps = gaps
        self._deadline = deadline
        self._clock = clock

    def require_ai_allowed(self) -> None:
        """The privacy, profile, closet and AI gates (for routes that read an upload)."""
        self._context.require_ai_allowed()

    # ------------------------------------------------------------- F1: parse

    async def parse(
        self,
        *,
        text: str | None = None,
        pdf: bytes | None = None,
        start_date: date | None = None,
        luggage: LuggageSize = LuggageSize.CARRY_ON,
    ) -> tuple[Trip, ItineraryDraft]:
        """Parse pasted text or a PDF into a saved draft (BR-IT1 to IT4, IT7)."""
        with trip_log(PARSE) as log:
            source = pdf_itinerary_text(pdf) if pdf is not None else (text or "")
            checked = check_itinerary_text(source)  # before any AI call
            self._context.require_ai_allowed()
            try:
                parsed = await self._deadline.run(
                    self._parser.parse(checked, self._clock.today()), purpose=PARSE
                )
            except LLMOutputInvalidError:
                parsed = None  # BR-IT7: an empty review page for typing days by hand
            draft = draft_from(parsed)
            itinerary = draft.itinerary.model_copy(update={"luggage": luggage})
            if start_date is not None and not itinerary.start_date_found:
                itinerary = with_start_date(itinerary, start_date)
            log.update(days=len(itinerary.days), found=draft.found)
            trip = self._trips.create(itinerary)
            return trip, ItineraryDraft(itinerary=itinerary, found=draft.found)

    def new_blank(self, luggage: LuggageSize = LuggageSize.CARRY_ON) -> Trip:
        """A draft with no days, for typing them by hand (BR-IT7)."""
        return self._trips.create(TripItinerary(luggage=luggage))

    def save_draft(self, trip_id: int, itinerary: TripItinerary) -> Trip:
        """Keep the review page's edits (BR-IT5); a planned trip changes through ``confirm``."""
        check_day_count(len(itinerary.days))
        return self._trips.update_draft(trip_id, itinerary)

    # ------------------------------------------------------------- F1 to F2: confirm

    async def _check_cities(self, itinerary: TripItinerary) -> None:
        """BR-IT6: every city is found, else ``CITY_NOT_FOUND`` on that day's field."""
        for number, day in enumerate(itinerary.days, start=1):
            for index, city in enumerate(day.cities):
                try:
                    await self._geocoder.geocode(city)
                except CityNotFoundError:
                    raise CityNotFoundError(
                        fields=[
                            FieldProblem(
                                field=f"day-{number}-city-{index + 1}",
                                problem="We couldn't find this city.",
                            )
                        ]
                    ) from None

    def _not_planning(self, trip: Trip) -> None:
        if trip.status is TripStatus.PLANNING:
            raise TripNotReadyError()

    def _start_job(self, trip_id: int, itinerary: TripItinerary, reuse_days: bool) -> Trip:
        payload = PlanTripPayload(trip_id=trip_id, itinerary=itinerary, reuse_days=reuse_days)
        job = self._enqueue(JobType.PLAN_TRIP, payload.model_dump(mode="json"))
        self._trips.start_planning(trip_id, job.id)
        return self._trips.get_trip(trip_id)

    async def confirm(self, trip_id: int, itinerary: TripItinerary) -> Trip:
        """Check the reviewed days, then queue planning (FD F1 step 6)."""
        with trip_log("confirm_trip") as log:
            trip = self.get_trip(trip_id)
            self._not_planning(trip)
            self._context.require_ai_allowed()
            confirmed = check_confirmed(itinerary, self._clock.today())
            log.update(days=len(confirmed.days))
            await self._check_cities(confirmed)
            if trip.plan is None:
                self._trips.update_draft(trip_id, confirmed)
            return self._start_job(trip_id, confirmed, reuse_days=False)

    # ------------------------------------------------------------- F4: re-plan

    def replan(self, trip_id: int) -> Trip:
        """ "Re-plan this trip" or "Try again": the saved days and weather when readable."""
        current = self._trips.get(trip_id)
        if current is None:
            return self.get_trip(trip_id)  # raises NOT_FOUND
        if isinstance(current, UnreadableTrip):
            if current.itinerary is None:
                raise PlanNotFoundError()
            self._context.require_ai_allowed()
            return self._start_job(trip_id, current.itinerary, reuse_days=False)
        self._not_planning(current)
        self._context.require_ai_allowed()
        return self._start_job(trip_id, current.itinerary, reuse_days=current.plan is not None)

    def update_settings(self, trip_id: int, rewear: RewearRules, luggage: LuggageSize) -> Trip:
        """BR-RW4, US-6.3: a planned trip is re-planned; a draft just keeps the settings."""
        trip = self.get_trip(trip_id)
        self._not_planning(trip)
        itinerary = trip.itinerary.model_copy(update={"rewear": rewear, "luggage": luggage})
        if trip.plan is None:
            return self._trips.update_draft(trip_id, itinerary)
        self._context.require_ai_allowed()
        return self._start_job(trip_id, itinerary, reuse_days=True)

    # ------------------------------------------------------------- F6: view

    def _sync(self, trip: Trip) -> tuple[Trip, Job | None]:
        """A ``planning`` trip whose job has failed for good becomes ``failed`` (U4-R2)."""
        if trip.status is not TripStatus.PLANNING or trip.job_id is None:
            return trip, None
        job = self._jobs.get(trip.job_id)
        if job is not None and job.state is not JobState.FAILED:
            return trip, job
        code = (job.last_error_code if job else None) or "INTERNAL_ERROR"
        self._trips.mark_failed(trip.id, code)
        return self._trips.get_trip(trip.id), job

    def view(self, trip_id: int) -> TripView:
        found = self._trips.get(trip_id)
        if found is None:
            self._trips.get_trip(trip_id)  # raises NOT_FOUND
        assert found is not None
        if isinstance(found, UnreadableTrip):
            return TripView(found)
        trip, job = self._sync(found)
        return TripView(trip, job)

    def get_trip(self, trip_id: int) -> Trip:
        trip, _ = self._sync(self._trips.get_trip(trip_id))
        return trip

    def summaries(self) -> list[TripSummary]:
        for trip_id in self._trips.ids_with_status(TripStatus.PLANNING):
            found = self._trips.get(trip_id)
            if isinstance(found, Trip):
                self._sync(found)
        return self._trips.summaries(self._clock.today())

    def delete(self, trip_id: int) -> None:
        self._trips.delete(trip_id)

    # ------------------------------------------------------------- manual outfit swap

    def _swap_target(
        self, trip: Trip, day_number: int, item_id: int
    ) -> tuple[TripPlan, TripDayOutfit]:
        self._not_planning(trip)
        plan = trip.plan
        if plan is None:
            raise PlanNotFoundError()
        if not 1 <= day_number <= len(plan.days):
            raise ClosetCastError(code="TRIP_PLAN_CHANGED")
        outfit = plan.outfit(day_number)
        if item_id not in outfit.item_ids:
            raise ClosetCastError(code="TRIP_PLAN_CHANGED")
        return plan, outfit

    def swap_choices(self, trip_id: int, day_number: int, item_id: int) -> SwapChoices:
        trip = self.get_trip(trip_id)
        _, outfit = self._swap_target(trip, day_number, item_id)
        original = self._closet.get(item_id, include_deleted=True)
        if original is None:
            raise ValidationFailedError("We couldn't find the category for this item.")
        items = [
            item
            for item in self._closet.all_items()
            if item.category == original.category and item.id not in outfit.item_ids
        ]
        return SwapChoices(original, items, plan_revision(trip))

    def swap_item(
        self, trip_id: int, day_number: int, item_id: int, replacement_id: int, revision: str
    ) -> Trip:
        """Save the manual swap, packing outputs and previous version together."""
        self.get_trip(trip_id)  # sync a finished planning job before the write

        def build(current: Trip) -> tuple[TripItinerary, TripPlan]:
            plan, outfit = self._swap_target(current, day_number, item_id)
            if plan_revision(current) != revision:
                raise ClosetCastError(code="TRIP_PLAN_CHANGED")
            closet = self._closet.all_items(include_deleted=True)
            by_id = {item.id: item for item in closet}
            original, replacement = by_id.get(item_id), by_id.get(replacement_id)
            if original is None:
                raise ValidationFailedError("We couldn't find the category for this item.")
            if replacement is None:
                raise ValidationFailedError(
                    "That item is no longer available. Choose another item."
                )
            changed = swap_outfit_item(outfit, original, replacement)
            outfits = list(plan.outfits)
            outfits[day_number - 1] = changed
            active = [item for item in closet if not item.deleted]
            checks = TripChecks(
                days=plan.days,
                closet=closet,
                allowed=frozenset(item.id for item in active),
                rules=current.itinerary.rewear,
                sensitivity=self._profile.get().sensitivity,
                distinct_target=0,
                excused=excused_for(plan.days, active),
            )
            validate_swap(plan.outfits, outfits, checks)
            updated = finish_plan(
                current,
                current.itinerary,
                plan.days,
                outfits,
                plan.capsule,
                closet,
                active,
                self._gaps,
                self._clock.now(),
                last_changed_days=(day_number,),
                notes=plan.notes,
            )
            return current.itinerary, updated

        with trip_log("swap_trip_item"):
            return self._trips.save_plan(trip_id, build)

    # ------------------------------------------------------------- F5: refresh weather

    async def refresh_weather(self, trip_id: int) -> WeatherRefresh:
        """BR-TW3: new numbers and labels, then list days whose outfit no longer fits."""
        with trip_log("refresh_weather") as log:
            trip = self.get_trip(trip_id)
            self._not_planning(trip)
            if trip.plan is None:
                raise PlanNotFoundError()
            profile = self._context.wardrobe().profile
            fetched = await self._builder.refetch(list(trip.plan.days), self._clock.today())
            days = refresh_weather(list(trip.plan.days), fetched, profile.sensitivity)
            closet = self._closet.all_items(include_deleted=True)
            misfits = tuple(
                d.day_number
                for d, o in zip(days, trip.plan.outfits, strict=True)
                if check_weather_fit(
                    Outfit(item_ids=list(o.item_ids), explanation="check"),
                    closet,
                    d.combined,
                    profile.sensitivity,
                ).violations
            )
            log.update(days=len(days), days_not_fitting=len(misfits))

            def update(current: Trip) -> TripPlan:
                if current.plan != trip.plan:
                    raise ClosetCastError(code="TRIP_PLAN_CHANGED")
                assert current.plan is not None
                return current.plan.model_copy(
                    update={"days": tuple(days), "weather_as_of": weather_as_of(days)}
                )

            saved = self._trips.replace_current(trip_id, update)
            return WeatherRefresh(saved, misfits)

    # ------------------------------------------------------------- versions

    def restore_previous(self, trip_id: int) -> Trip:
        """BR-PV3: swap with the previous version, gaps recomputed. No AI call."""

        def regap(trip: Trip) -> Trip:
            assert trip.plan is not None
            plan = trip.plan.model_copy(update={"gaps": tuple(self._gaps.find(trip.plan.needs))})
            return trip.model_copy(update={"plan": plan})

        self.get_trip(trip_id)  # sync a finished job first
        return self._trips.restore_previous(trip_id, regap)

    # ------------------------------------------------------------- F2: the job

    async def run_planning(
        self, job: Job, payload: PlanTripPayload, progress: Callable[[int], object]
    ) -> str:
        """The ``plan_trip`` handler body (NFR design 1). Raises to let the runner retry."""
        with trip_log("trip") as log:
            itinerary = payload.itinerary
            current = self._trips.get(payload.trip_id)
            if current is None:
                self._trips.get_trip(payload.trip_id)  # NOT_FOUND: the trip was deleted
            self._context.require_ai_allowed()
            wardrobe = self._context.wardrobe()
            today = self._clock.today()
            days: list[TripDayContext]
            if (
                payload.reuse_days
                and isinstance(current, Trip)
                and current.plan is not None
                and len(current.plan.days) == len(itinerary.days)
            ):
                progress(10)
                days = list(current.plan.days)
            else:
                days = await self._builder.build(
                    itinerary,
                    self._geocoder.geocode,
                    today,
                    wardrobe.profile.sensitivity,
                    progress,
                )
            log["places"] = sum(len(d.places) for d in itinerary.days)
            planned = await plan_outfits(
                self._engine, days, itinerary, wardrobe, today, progress, log
            )
            progress(90)
            closet = self._closet.all_items(include_deleted=True)
            now = self._clock.now()

            def build(trip: Trip) -> tuple[TripItinerary, TripPlan]:
                plan = finish_plan(
                    trip,
                    itinerary,
                    days,
                    planned.outfits,
                    planned.capsule,
                    closet,
                    wardrobe.items,
                    self._gaps,
                    now,
                    notes=planned.notes,
                )
                return itinerary, plan

            saved = self._trips.save_plan(payload.trip_id, build)
            assert saved.plan is not None
            log.update(gaps=len(saved.plan.gaps), packed=len(saved.plan.packing.checklist))
            progress(100)
            return f"trip:{payload.trip_id}"
