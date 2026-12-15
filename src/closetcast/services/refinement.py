"""Refinement of a saved daily or occasion plan (U3 BR-RF1 to BR-RF7; FR-8.2, FR-8.3).

Only the outfits change: date, city, plans text, event, weather, guidance and place
norms stay as saved, and no weather is fetched (BR-RF2). The revised plan replaces the
saved one with the same ID; on any failure the saved plan stays (BR-RF6). The feedback
is never stored. U4's ``TripRefinementService.refine_trip`` works the same way for a trip
(BR-TR1 to BR-TR6): only the changed days come back, code merges them.
"""

from __future__ import annotations

from typing import Any

from closetcast.agent.engine import AgentEngine
from closetcast.agent.prompts.daily import REFINE_DAILY
from closetcast.agent.prompts.occasion import REFINE_OCCASION
from closetcast.agent.prompts.trip import REFINE_TRIP
from closetcast.db.closet import ClosetRepository
from closetcast.db.plans import PlanRepository
from closetcast.db.trips import TripRepository
from closetcast.domain.capsule import excused_for
from closetcast.domain.clock import Clock
from closetcast.domain.errors import (
    ClosetCastError,
    LLMOutputInvalidError,
    PlanNotFoundError,
    TripNotReadyError,
)
from closetcast.domain.models import (
    ClosetItem,
    DailyPlan,
    DailyTarget,
    OccasionPlan,
    RefineRequest,
    TemperatureSensitivity,
    Trip,
    TripDayOutfit,
    TripItinerary,
    TripPlan,
    TripRefinementOutput,
    TripStatus,
)
from closetcast.domain.outfit_checks import (
    DailyChecks,
    DayFacts,
    OccasionChecks,
    daily_validator,
    occasion_needs,
    occasion_validator,
)
from closetcast.domain.rewear import ALL_FREE, conflicts
from closetcast.domain.trip_checks import (
    TripChecks,
    distinct_bases,
    merge_changed,
    named_days,
    refinement_problems,
)
from closetcast.services.daily import DAILY_RULES, DailyOutfitService, daily_plan
from closetcast.services.deadline import Deadline
from closetcast.services.gaps import GapService
from closetcast.services.occasion import event_text, occasion_plan, outerwear_rule
from closetcast.services.trip_context import trip_ai_context
from closetcast.services.trip_planning import finish_plan, trip_log
from closetcast.services.u3_context import DayWeather, U3Context, compact_items, context_outfit
from closetcast.services.u3_logging import request_log

REFINE_RULE = "Apply the user's feedback to current_outfits. The feedback is in the user data."


class RefinementService:
    def __init__(
        self,
        context: U3Context,
        engine: AgentEngine,
        plans: PlanRepository,
        gaps: GapService,
        daily: DailyOutfitService,
        deadline: Deadline,
        clock: Clock,
    ) -> None:
        self._context = context
        self._engine = engine
        self._plans = plans
        self._gaps = gaps
        self._daily = daily
        self._deadline = deadline
        self._clock = clock

    async def refine_daily(self, target: DailyTarget, request: RefineRequest) -> DailyPlan:
        with request_log(REFINE_DAILY.name) as log:
            saved = self._plans.get_daily(self._daily.day_for(target))
            if not isinstance(saved, DailyPlan):
                raise PlanNotFoundError()
            return await self._deadline.run(
                self._refine_daily(saved, request, log), purpose=REFINE_DAILY.name
            )

    async def _refine_daily(
        self, saved: DailyPlan, request: RefineRequest, log: dict[str, object]
    ) -> DailyPlan:
        self._context.require_ai_allowed()
        wardrobe = self._context.wardrobe()
        weather = DayWeather(saved.location, saved.weather, saved.weather_needs, list(saved.labels))
        recently = self._context.recently_worn(saved.day)
        facts = DayFacts(
            wardrobe.items, saved.weather, wardrobe.profile.sensitivity, wardrobe.disliked
        )
        checks = DailyChecks(facts, recently_worn=recently)  # no must-differ rule (BR-RF3)
        current = [
            context_outfit("current primary", saved.primary.item_ids, saved.primary.explanation)
        ]
        if saved.alternative is not None:
            current.append(
                context_outfit(
                    "current alternative", saved.alternative.item_ids, saved.alternative.explanation
                )
            )
        context = self._context.build(
            wardrobe,
            weather,
            recently=recently,
            current=current,
            instructions=[DAILY_RULES, REFINE_RULE],
        )
        log["items_in_context"] = len(context.items)
        user_data = f"Feedback: {request.feedback}"
        if saved.plans:
            user_data = f"Plans for the day: {saved.plans}\n{user_data}"
        result = await self._engine.run(REFINE_DAILY, context, user_data, daily_validator(checks))
        log["retry_used"] = result.validation_retry_used

        def build(plan_id: int) -> DailyPlan:
            return daily_plan(
                plan_id, saved.day, saved.city_input, saved.plans, weather, result.output,
                facts, wardrobe, self._gaps, self._clock,
                result.note if result.partial else None,
            )  # fmt: skip

        revised = self._plans.save_daily(saved.day, build)
        log["gaps"] = len(revised.gaps)
        return revised

    async def refine_occasion(self, plan_id: int, request: RefineRequest) -> OccasionPlan:
        with request_log(REFINE_OCCASION.name) as log:
            saved = self._plans.get_occasion(plan_id)
            if not isinstance(saved, OccasionPlan):
                raise PlanNotFoundError()
            return await self._deadline.run(
                self._refine_occasion(saved, request, log), purpose=REFINE_OCCASION.name
            )

    async def _refine_occasion(
        self, saved: OccasionPlan, request: RefineRequest, log: dict[str, object]
    ) -> OccasionPlan:
        self._context.require_ai_allowed()
        wardrobe = self._context.wardrobe()
        weather = DayWeather(saved.location, saved.weather, saved.weather_needs, list(saved.labels))
        facts = DayFacts(
            wardrobe.items, saved.weather, wardrobe.profile.sensitivity, wardrobe.disliked
        )
        norms = saved.place_norms
        checks = OccasionChecks(
            facts,
            saved.guidance,
            worship_allowance=norms.worship_allowance if norms else False,
            refine=True,
        )
        context = self._context.build(
            wardrobe,
            weather,
            current=[
                context_outfit("current outfit", saved.outfit.item_ids, saved.outfit.explanation)
            ],
            guidance=saved.guidance,
            place_norms=norms,
            setting=saved.event.setting,
            instructions=[outerwear_rule(occasion_needs(checks).light_layer_allowed), REFINE_RULE],
        )
        log["items_in_context"] = len(context.items)
        user_data = f"{event_text(saved.event)}\nFeedback: {request.feedback}"
        result = await self._engine.run(
            REFINE_OCCASION, context, user_data, occasion_validator(checks)
        )
        log["retry_used"] = result.validation_retry_used

        def build(plan_id: int) -> OccasionPlan:
            return occasion_plan(
                plan_id, saved.event, weather, saved.guidance, norms, result.output, facts,
                wardrobe, self._gaps, self._clock, result.note if result.partial else None,
            )  # fmt: skip

        revised = self._plans.replace_occasion(saved.id, build)
        log["gaps"] = len(revised.gaps)
        return revised


# ------------------------------------------------------------------ U4: trips

REFINE_TRIP_RULE = "Apply the user's feedback to current_outfits. The feedback is in the user data."
OUT_OF_SCOPE = "OUT_OF_SCOPE"


def refinement_checks(
    plan: TripPlan,
    itinerary: TripItinerary,
    closet: list[ClosetItem],
    owned: frozenset[int],
    sensitivity: TemperatureSensitivity,
) -> TripChecks:
    """What the refined trip must keep (BR-TR3). Any owned item is allowed (US-8.3); the
    re-wear rules are the trip's own unless the saved plan already needed them relaxed
    (BR-CA6), and the variety may not drop below what the saved plan has."""
    categories = {item.id: item.category for item in closet}
    outfits = [(o.day_number, o.item_ids) for o in plan.outfits]
    rules = ALL_FREE if conflicts(outfits, categories, itinerary.rewear) else itinerary.rewear
    target = min(
        plan.capsule.distinct_target, distinct_bases((ids for _, ids in outfits), categories)
    )
    return TripChecks(
        days=plan.days,
        closet=closet,
        allowed=owned,
        rules=rules,
        sensitivity=sensitivity,
        distinct_target=target,
        allowed_code="NOT_OWNED",
        excused=excused_for(plan.days, [i for i in closet if i.id in owned]),
    )


class TripRefinementService:
    """``refine_trip`` (U4 FD flow F3). One AI call, merged and validated in code, then
    packing, gaps and the version swap in one transaction (BR-TR6, U4-R4)."""

    def __init__(
        self,
        context: U3Context,
        engine: AgentEngine,
        trips: TripRepository,
        closet: ClosetRepository,
        gaps: GapService,
        deadline: Deadline,
        clock: Clock,
    ) -> None:
        self._context = context
        self._engine = engine
        self._trips = trips
        self._closet = closet
        self._gaps = gaps
        self._deadline = deadline
        self._clock = clock

    async def refine_trip(self, trip_id: int, request: RefineRequest) -> Trip:
        with trip_log(REFINE_TRIP.name) as log:
            trip = self._trips.get_trip(trip_id)
            if trip.status is TripStatus.PLANNING:
                raise TripNotReadyError()  # BR-TR1
            if trip.plan is None:
                raise PlanNotFoundError()
            return await self._deadline.run(
                self._refine_trip(trip, trip.plan, request, log), purpose=REFINE_TRIP.name
            )

    async def _refine_trip(
        self, trip: Trip, saved: TripPlan, request: RefineRequest, log: dict[str, Any]
    ) -> Trip:
        self._context.require_ai_allowed()
        wardrobe = self._context.wardrobe()
        closet = self._closet.all_items(include_deleted=True)
        owned = frozenset(item.id for item in wardrobe.items)
        checks = refinement_checks(
            saved, trip.itinerary, closet, owned, wardrobe.profile.sensitivity
        )
        named = named_days(request.feedback, [(d.day_number, d.day) for d in saved.days])
        context = trip_ai_context(
            today=self._clock.today(),
            days=saved.days,
            items=compact_items(wardrobe.items, frozenset(), wardrobe.profile.avoid_colors),
            rules=checks.rules,
            distinct_target=checks.distinct_target,
            uncovered=saved.capsule.uncovered,
            profile_summary=wardrobe.summary,
            current_outfits=saved.outfits,
            named_days=named,
        ).model_copy(update={"instructions": [REFINE_TRIP_RULE]})
        log.update(days=len(saved.days), items_in_context=len(context.items), named=len(named))

        def validate(output: TripRefinementOutput) -> list[str]:
            return refinement_problems(output, saved.outfits, checks, named)

        try:
            result = await self._engine.run(
                REFINE_TRIP, context, f"Feedback: {request.feedback}", validate
            )
        except LLMOutputInvalidError as exc:
            if exc.internal and OUT_OF_SCOPE in exc.internal:
                raise ClosetCastError(code="REFINEMENT_OUT_OF_SCOPE") from None  # BR-TR4
            raise
        log["retry_used"] = result.validation_retry_used
        changed = result.output.changed_days
        outfits = _dedupe(merge_changed(saved.outfits, changed))
        now = self._clock.now()

        def build(current: Trip) -> tuple[TripItinerary, TripPlan]:
            if current.plan is None or current.status is TripStatus.PLANNING:
                raise TripNotReadyError()  # changed under us; keep what is saved
            if current.plan != saved or current.itinerary != trip.itinerary:
                raise ClosetCastError(code="TRIP_PLAN_CHANGED")
            plan = finish_plan(
                current,
                current.itinerary,
                saved.days,
                outfits,
                saved.capsule,
                closet,
                wardrobe.items,
                self._gaps,
                now,
                last_changed_days=sorted(c.day_number for c in changed),
                notes=saved.notes,
            )
            return current.itinerary, plan

        revised = self._trips.save_plan(trip.id, build)
        assert revised.plan is not None
        log.update(changed=len(changed), gaps=len(revised.plan.gaps))
        return revised


def _dedupe(outfits: tuple[TripDayOutfit, ...]) -> tuple[TripDayOutfit, ...]:
    return tuple(
        o.model_copy(update={"item_ids": tuple(dict.fromkeys(o.item_ids))}) for o in outfits
    )
