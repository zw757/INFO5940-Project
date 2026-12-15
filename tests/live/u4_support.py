"""Support for U4's live modules (U4 NFR design section 7; plan Step 21).

The OpenAI client is real (key from the gitignored ``.env``). For the scenarios, the
weather, geocoding and Nominatim are faked (``U4Network``: fixed climate per city, the
recorded Nominatim responses) and the clock is fixed, so the 10 committed sample
itineraries keep their dates and results depend only on the AI. The timing module uses
the real network and clock instead. The closet (40 invented items) and profile are
synthetic: no photos and no personal data. Nothing here prints or records a key, a
prompt or response text; only item IDs, item tags, codes, flags, counts and timings.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from closetcast.config import Settings
from closetcast.container import AppContainer, Overrides, build_container
from closetcast.db.closet import ClosetRepository
from closetcast.domain.errors import ClosetCastError
from closetcast.domain.models import (
    ClosetItem,
    DailyWeather,
    Outfit,
    Trip,
    TripItinerary,
    TripStatus,
)
from closetcast.domain.weather_rules import check_weather_fit
from tests.live.conftest import measured
from tests.support.fixed import FixedClock
from tests.support.pdf import text_pdf
from tests.support.u3_app import seed_u3
from tests.support.u4_app import SampleItinerary, U4Network, sample_closet

UNDATED_START = date(2027, 2, 5)
RETRY_WAIT_STEPS = 45  # for the undated sample, as in the CI tests


async def _no_sleep(_: float) -> None:
    return None


@asynccontextmanager
async def live_u4(
    settings: Settings,
    data_dir: Path,
    *,
    network: U4Network | None = None,
    real_network: bool = False,
) -> AsyncIterator[AppContainer]:
    """A fresh database in ``data_dir`` with the 40-item synthetic closet and a profile.

    ``real_network``: real weather, geocoding, Nominatim and clock (timing only).
    """
    overrides = (
        Overrides()
        if real_network
        else Overrides(
            clock=FixedClock(),
            http_transport=httpx.MockTransport(network or U4Network()),
            sleep=_no_sleep,
        )
    )
    container = build_container(settings.model_copy(update={"data_dir": data_dir}), overrides)
    try:
        seed_u3(container, closet=sample_closet())
        yield container
    finally:
        await container.aclose()


async def attempt[T](check: str, run: Callable[[], Awaitable[T]]) -> T | None:
    """Run and measure one live request; a refused or failed one is recorded as failed."""
    try:
        with measured(check):
            return await run()
    except (ClosetCastError, AssertionError):
        return None


async def parse_sample(container: AppContainer, sample: SampleItinerary) -> Trip:
    """Parse the sample's text (or its PDF) with the real AI; returns the draft."""
    start = None if sample.parsed.days[0].day else UNDATED_START
    if sample.pdf:
        trip, _ = await container.trips.parse(
            pdf=text_pdf(*sample.text.splitlines()), start_date=start
        )
    else:
        trip, _ = await container.trips.parse(text=sample.text, start_date=start)
    assert trip.itinerary.days, "no days found"
    return trip


async def plan_itinerary(container: AppContainer, trip_id: int, itinerary: TripItinerary) -> Trip:
    """Confirm and run the planning job; fails (AssertionError) unless the trip is ready."""
    await container.trips.confirm(trip_id, itinerary)
    trip = container.trips.get_trip(trip_id)
    for _ in range(RETRY_WAIT_STEPS):  # a retried job waits 10 s, then 20 s (U4-R2)
        await container.runner.drain()
        trip = container.trips.get_trip(trip_id)
        if trip.status is not TripStatus.PLANNING:
            break
        if isinstance(container.clock, FixedClock):
            container.clock.advance(11)
        else:
            await asyncio.sleep(1)
    assert trip.status is TripStatus.READY and trip.plan is not None, trip.error_code
    return trip


async def plan_new(container: AppContainer, itinerary: TripItinerary) -> Trip:
    """Plan an itinerary written in code (no parse request)."""
    draft = container.trips.new_blank(itinerary.luggage)
    return await plan_itinerary(container, draft.id, itinerary)


def closet_of(container: AppContainer) -> dict[int, ClosetItem]:
    items = ClosetRepository(container.db, container.clock).all_items(include_deleted=True)
    return {item.id: item for item in items}


def fit_problems(container: AppContainer, item_ids: tuple[int, ...], weather: DailyWeather) -> int:
    """U1 weather-rule violations of one outfit for one day's weather (target: 0)."""
    outfit = Outfit(item_ids=list(item_ids), explanation="check")
    sensitivity = container.profile.get().sensitivity
    fit = check_weather_fit(outfit, list(closet_of(container).values()), weather, sensitivity)
    return len(fit.violations)


def structure_problems(container: AppContainer, trip: Trip) -> list[str]:
    """NFR-Q.2 to Q.4 checks computed in code: outfits, packing, closet, weather."""
    assert trip.plan is not None
    plan = trip.plan
    problems: list[str] = []
    days = len(trip.itinerary.days)
    if [o.day_number for o in plan.outfits] != list(range(1, days + 1)):
        problems.append("a day has no outfit")
    used = {i for o in plan.outfits for i in o.item_ids}
    if {c.item_id for c in plan.packing.checklist} != used:
        problems.append("checklist differs from the items worn")
    if not used <= set(closet_of(container)):
        problems.append("an item is not in the closet")
    for day, outfit in zip(plan.days, plan.outfits, strict=True):
        if fit_problems(container, outfit.item_ids, day.combined):
            problems.append(f"day {day.day_number} breaks a weather rule")
    return problems


def tags(container: AppContainer, item_ids: tuple[int, ...]) -> list[str]:
    """Item subcategories (synthetic tags, not AI text), for the teammate's judgment."""
    closet = closet_of(container)
    return [closet[i].subcategory or closet[i].category.value for i in item_ids if i in closet]


def summary(values: dict[str, Any]) -> str:
    return ", ".join(f"{k}: {v}" for k, v in values.items())
