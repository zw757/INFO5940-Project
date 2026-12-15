"""Live timing of U4 (U4-P1, U4-P3; NFR design section 7). Not run in CI.

Run with:  RUN_LIVE_TESTS=1 uv run pytest -m live tests/live/test_u4_timing.py -s

A 7-day, 2-city itinerary (invented; real cities and two public landmarks), 5 runs.
Each run uses a fresh database, so no place or weather is cached, with the REAL
weather, geocoding and Nominatim (1 request per second) and the real clock. Per run:
parse (1 AI request), confirm with city checks and the planning job (1 AI request,
real weather and every place looked up), then one refinement (1 AI request). That is
15 requests, about 15 to 30 OpenAI calls (one second try allowed per request).

Targets (measured, not enforced), as medians: parsing 10 s or less, the 7-day plan
90 s or less from confirm to "Ready", refinement 30 s or less. Prints the medians,
token counts, day count and place count, with the model names. No prompt or response
text is printed or recorded.
"""

from __future__ import annotations

import statistics
from datetime import date, timedelta
from pathlib import Path

import pytest

from closetcast.config import Settings
from closetcast.domain.models import RefineRequest, Trip, TripItinerary
from tests.live.conftest import MEASUREMENTS
from tests.live.u4_support import attempt, live_u4, plan_itinerary

pytestmark = pytest.mark.live

RUNS = 5
TARGETS_S = {"parse_itinerary": 10, "plan_trip": 90, "refine_trip": 30}
DAYS = 7
PLACES = ("Sagrada Família", "Park Güell", "Ciutat de les Arts i les Ciències")


def itinerary_text(start: date) -> str:
    def day(n: int) -> str:
        return f"{start + timedelta(days=n):%A %B} {(start + timedelta(days=n)).day}"

    return "\n".join(
        [
            "Spain trip with my sister",
            f"{day(0)}: arrive in Barcelona in the afternoon, dinner in the Gothic Quarter.",
            f"{day(1)}: Barcelona. Morning visit to the Sagrada Família, then the beach.",
            f"{day(2)}: Barcelona. Park Güell and a long walk; tapas at night.",
            f"{day(3)}: Barcelona. Museum day, then a nice dinner out.",
            f"{day(4)}: Morning train from Barcelona to Valencia. Evening stroll.",
            f"{day(5)}: Valencia. Ciutat de les Arts i les Ciències, bike ride in the park.",
            f"{day(6)}: Valencia. Beach in the morning, paella lunch, fly home at night.",
        ]
    )


async def test_u4_request_timing(
    live_settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    day_counts: list[int] = []
    place_counts: list[int] = []
    for n in range(1, RUNS + 1):
        async with live_u4(live_settings, tmp_path / f"run{n}", real_network=True) as container:
            start = container.clock.today() + timedelta(days=10)
            text = itinerary_text(start)

            async def parse(text: str = text) -> Trip:
                trip, _ = await container.trips.parse(text=text)
                return trip

            draft = await attempt(f"parse_itinerary {n}", parse)
            if draft is None or len(draft.itinerary.days) == 0:
                continue
            itinerary = draft.itinerary
            day_counts.append(len(itinerary.days))
            place_counts.append(len({p for d in itinerary.days for p in d.places}))

            async def plan(
                trip_id: int = draft.id, itinerary: TripItinerary = draft.itinerary
            ) -> Trip:
                return await plan_itinerary(container, trip_id, itinerary)

            planned = await attempt(f"plan_trip {n}", plan)
            if planned is None:
                continue

            async def refine(trip_id: int = planned.id) -> Trip:
                request = RefineRequest(feedback="Something warmer on day 2, please.")
                return await container.trip_refinement.refine_trip(trip_id, request)

            await attempt(f"refine_trip {n}", refine)

    with capsys.disabled():
        print("\nU4 timing (U4-P1): median of passed runs; target in brackets")
        for kind, target in TARGETS_S.items():
            runs = [m for m in MEASUREMENTS if m.check.rsplit(" ", 1)[0] == kind]
            passed = [m.latency_s for m in runs if m.outcome == "passed"]
            median = f"{statistics.median(passed):.2f} s" if passed else "n/a"
            print(
                f"  {kind:<16} {median:>9} (<= {target} s)  passed {len(passed)}/{len(runs)}, "
                f"llm calls {sum(m.llm_calls for m in runs)}, "
                f"tokens in {sum(m.tokens_in for m in runs)}, "
                f"out {sum(m.tokens_out for m in runs)}"
            )
        print(f"  days per parsed itinerary: {day_counts} (expected {DAYS})")
        print(f"  distinct places looked up per run: {place_counts}")
    assert [m for m in MEASUREMENTS if m.check.startswith("parse_itinerary")], "nothing ran"
