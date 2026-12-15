"""The current plan and one previous version (U4 BR-PV1 to PV4; D16, FR-8.2).

Pure functions on ``Trip``. ``trip.itinerary`` is always the itinerary the current plan
was planned from: a re-plan or refinement passes its new itinerary to ``save_new`` and
never changes the trip before the new plan is saved, so a failed attempt leaves both
versions as they were (BR-PV1).
"""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256

from closetcast.domain.errors import PlanNotFoundError, TripNotReadyError
from closetcast.domain.models import (
    PreviousVersion,
    Trip,
    TripItinerary,
    TripPlan,
    TripStatus,
)


def plan_revision(trip: Trip) -> str:
    """Identify the displayed trip state for an edit submitted from a saved page."""
    state = trip.model_dump_json(exclude={"previous"})
    return sha256(state.encode()).hexdigest()


def save_new(trip: Trip, itinerary: TripItinerary, plan: TripPlan, now: datetime) -> Trip:
    """Save ``plan`` as current; the plan it replaces becomes the one previous version."""
    previous = trip.previous
    if trip.plan is not None:
        previous = PreviousVersion(itinerary=trip.itinerary, plan=trip.plan)
    return trip.model_copy(
        update={
            "status": TripStatus.READY,
            "itinerary": itinerary,
            "plan": plan,
            "previous": previous,
            "error_code": None,
            "updated_at": now,
        }
    )


def restore(trip: Trip, now: datetime) -> Trip:
    """Swap the current plan and the previous version, so a restore can be undone (BR-PV3).

    The caller recomputes gaps and marks deleted items for the restored plan.
    """
    if trip.status is TripStatus.PLANNING:
        raise TripNotReadyError()
    if trip.previous is None or trip.plan is None:
        raise PlanNotFoundError()
    return trip.model_copy(
        update={
            "status": TripStatus.READY,
            "itinerary": trip.previous.itinerary,
            "plan": trip.previous.plan,
            "previous": PreviousVersion(itinerary=trip.itinerary, plan=trip.plan),
            "error_code": None,
            "updated_at": now,
        }
    )


def used_item_ids(trip: Trip) -> frozenset[int]:
    """Items a saved trip uses, in either version (BR-PV4, for U2's delete warning)."""
    plans = [p for p in (trip.plan, trip.previous.plan if trip.previous else None) if p]
    return frozenset(i for plan in plans for o in plan.outfits for i in o.item_ids)
