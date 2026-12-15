"""Planning a trip from its day contexts (U4 FD flow F2, steps 2 to 5).

Capsule (plain code, BR-CA), one ``trip`` AI call checked by the validator with one
corrective retry (BR-TP1 to TP3), then packing and gaps (BR-PK, BR-OV; D13, D14). Shared
by the ``plan_trip`` job and refinement; saves nothing.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from closetcast.agent.engine import AgentEngine
from closetcast.agent.prompts.trip import TRIP
from closetcast.domain.capsule import DaySlots, capsule_bulk, excused_for, select_capsule
from closetcast.domain.errors import ClosetCastError
from closetcast.domain.models import (
    Capsule,
    ClosetItem,
    DayNeeds,
    PlanKind,
    PlanRef,
    RewearRules,
    StyleProfile,
    Trip,
    TripDayContext,
    TripDayOutfit,
    TripItinerary,
    TripPlan,
)
from closetcast.domain.outfit_checks import weather_need_kind
from closetcast.domain.packing import pack
from closetcast.domain.trip_checks import TripChecks, trip_validator
from closetcast.services.gaps import GapService
from closetcast.services.trip_context import trip_ai_context
from closetcast.services.u3_context import Wardrobe, compact_items

logger = logging.getLogger("closetcast.u4")

RULES_RELAXED_NOTE = (
    "Your closet can't cover every day under these re-wear rules, so items may repeat more often."
)
Progress = Callable[[int], object]


@contextmanager
def trip_log(use_case: str) -> Iterator[dict[str, Any]]:
    """One log line per U4 request or job attempt (U4-S5): counts only, no user text."""
    fields: dict[str, Any] = {"retry_used": False}
    started = time.monotonic()
    outcome = "ok"
    try:
        yield fields
    except ClosetCastError as exc:
        outcome = exc.code
        raise
    except Exception:
        outcome = "INTERNAL_ERROR"
        raise
    finally:
        logger.info(
            "u4 request",
            extra={
                "use_case": use_case,
                "outcome": outcome,
                "latency_ms": round((time.monotonic() - started) * 1000),
                **fields,
            },
        )


def trip_needs(trip_id: int, title: str, days: Sequence[TripDayContext]) -> tuple[DayNeeds, ...]:
    """Per day, what the closet must cover (U2 BR-P2): weather need and minimum formality."""
    ref = PlanRef(kind=PlanKind.TRIP, id=trip_id, label=title[:100] or "Trip")
    return tuple(
        DayNeeds(
            plan=ref,
            day=d.day,
            weather=weather_need_kind(d.needs),
            formality=d.formality_min,
        )
        for d in days
    )


def weather_as_of(days: Sequence[TripDayContext]) -> datetime:
    """The oldest fetch time of the weather used ("Weather as of", BR-TW3)."""
    return min(w.freshness.fetched_at for d in days for w in d.weather)


@dataclass(frozen=True)
class PlannedOutfits:
    capsule: Capsule
    outfits: tuple[TripDayOutfit, ...]
    notes: tuple[str, ...]
    retry_used: bool


def checks_for(
    days: Sequence[TripDayContext],
    closet: Sequence[ClosetItem],
    allowed: frozenset[int],
    itinerary_rules: RewearRules,
    profile: StyleProfile,
    distinct_target: int,
    allowed_code: str = "NOT_IN_CAPSULE",
) -> TripChecks:
    return TripChecks(
        days=days,
        closet=closet,
        allowed=allowed,
        rules=itinerary_rules,
        sensitivity=profile.sensitivity,
        distinct_target=distinct_target,
        allowed_code=allowed_code,
        excused=excused_for(days, closet),
    )


async def plan_outfits(
    engine: AgentEngine,
    days: Sequence[TripDayContext],
    itinerary: TripItinerary,
    wardrobe: Wardrobe,
    today: date,
    progress: Progress,
    log: dict[str, Any],
) -> PlannedOutfits:
    """Capsule, then one AI call with the validator (BR-CA, BR-TP1 to TP3)."""
    progress(60)
    result = select_capsule(days, wardrobe.items, itinerary.rewear)
    capsule = result.capsule
    allowed = frozenset(capsule.item_ids)
    in_capsule = [i for i in wardrobe.items if i.id in allowed]
    context = trip_ai_context(
        today=today,
        days=days,
        items=compact_items(in_capsule, frozenset(), wardrobe.profile.avoid_colors),
        rules=result.rules,
        distinct_target=capsule.distinct_target,
        uncovered=capsule.uncovered,
        profile_summary=wardrobe.summary,
    )
    checks = checks_for(
        days, wardrobe.items, allowed, result.rules, wardrobe.profile, capsule.distinct_target
    )
    log.update(days=len(days), capsule_items=len(allowed), closet_items=len(wardrobe.items))
    progress(70)
    answer = await engine.run(TRIP, context, "", trip_validator(checks))
    log["retry_used"] = answer.validation_retry_used
    by_day = {d.day_number: d for d in answer.output.days}
    outfits = tuple(
        TripDayOutfit(
            day_number=n,
            item_ids=tuple(dict.fromkeys(by_day[n].item_ids)),
            explanation=by_day[n].explanation,
        )
        for n in sorted(by_day)
    )
    notes = (RULES_RELAXED_NOTE,) if capsule.rules_relaxed else ()
    return PlannedOutfits(capsule, outfits, notes, answer.validation_retry_used)


def finish_plan(
    trip: Trip,
    itinerary: TripItinerary,
    days: Sequence[TripDayContext],
    outfits: Sequence[TripDayOutfit],
    capsule: Capsule,
    closet: Sequence[ClosetItem],
    ranked: Sequence[ClosetItem],
    gaps: GapService,
    now: datetime,
    *,
    last_changed_days: Sequence[int] = (),
    notes: Sequence[str] = (),
) -> TripPlan:
    """Packing, needs and gaps for planned outfits (BR-PK4: re-run after every change).

    ``closet`` includes deleted items, so an item removed after saving still packs and
    shows as "removed from closet" (BR-ST3). ``ranked`` (non-deleted, best first) is what
    the capsule search may choose from for the re-wear suggestion (BR-OV2).
    """
    slots = [DaySlots.from_context(d) for d in days]
    packing = pack(
        outfits, closet, itinerary.luggage, itinerary.rewear, capsule_bulk(slots, ranked)
    )
    needs = trip_needs(trip.id, itinerary.title, days)
    return TripPlan(
        days=tuple(days),
        outfits=tuple(outfits),
        capsule=capsule,
        packing=packing,
        needs=needs,
        gaps=tuple(gaps.find(needs)),
        weather_as_of=weather_as_of(days),
        last_changed_days=tuple(last_changed_days),
        notes=tuple(notes),
        saved_at=now,
    )
