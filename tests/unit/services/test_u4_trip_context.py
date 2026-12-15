"""Trip context: weather per city, places once each, combined needs (U4 BR-TW, BR-TD; U4-P3)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from closetcast.db.cache import CacheRepository
from closetcast.db.session import Database
from closetcast.domain.models import (
    Freshness,
    GeoLocation,
    PlaceNormSource,
    PlaceType,
    TemperatureSensitivity,
    TripItinerary,
    WeatherSource,
)
from closetcast.knowledge.loader import load_knowledge
from closetcast.services.trip_context import (
    FORMALITY_CONFLICT_LABEL,
    STALE_PLACE_LABEL,
    TripContextBuilder,
    day_contexts,
    refresh_weather,
)
from closetcast.tools.http import MinIntervalLimiter, create_http_client
from closetcast.tools.places import NOMINATIM_INTERVAL_S, NOMINATIM_URL, PlaceLookup
from closetcast.tools.weather import ARCHIVE_URL, FORECAST_URL, WeatherService
from tests.support.db import make_db
from tests.support.fixed import FixedClock

TODAY = date(2026, 12, 11)  # FixedClock's day
START = TODAY + timedelta(days=3)
NOMINATIM = Path(__file__).resolve().parents[2] / "fixtures" / "nominatim"
COORDS = {"Lisbon": (38.72, -9.14), "Porto": (41.15, -8.61)}


class Sleeps:
    def __init__(self) -> None:
        self.calls: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    db = make_db(tmp_path)
    yield db
    db.dispose()


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    c = create_http_client()
    yield c
    await c.aclose()


@pytest.fixture
def limiter_sleeps() -> Sleeps:
    return Sleeps()


@pytest.fixture
def builder(
    client: httpx.AsyncClient, database: Database, clock: FixedClock, limiter_sleeps: Sleeps
) -> TripContextBuilder:
    cache = CacheRepository(database, clock)
    places = PlaceLookup(
        client, cache, MinIntervalLimiter(NOMINATIM_INTERVAL_S, clock, limiter_sleeps)
    )
    return TripContextBuilder(WeatherService(client, cache, Sleeps()), places, load_knowledge())


async def geocode(city: str) -> GeoLocation:
    lat, lon = COORDS[city]
    return GeoLocation(
        name=city,
        country="Portugal",
        latitude=lat,
        longitude=lon,
        freshness=Freshness(fetched_at=FixedClock().now()),
    )


def itinerary(*days: dict[str, Any]) -> TripItinerary:
    return TripItinerary.model_validate(
        {
            "start_date": START.isoformat(),
            "days": [
                {"day": (START + timedelta(days=i)).isoformat(), **d} for i, d in enumerate(days)
            ],
        }
    )


def forecast_reply(request: httpx.Request) -> httpx.Response:
    start = date.fromisoformat(request.url.params["start_date"])
    end = date.fromisoformat(request.url.params["end_date"])
    porto = request.url.params["latitude"].startswith("41.15")
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    return httpx.Response(
        200,
        json={
            "daily": {
                "time": [d.isoformat() for d in days],
                "temperature_2m_max": [14.0 if porto else 22.0] * len(days),
                "temperature_2m_min": [6.0 if porto else 15.0] * len(days),
                "precipitation_probability_max": [80 if porto else 5] * len(days),
            }
        },
    )


def nominatim_reply(request: httpx.Request) -> httpx.Response:
    query = request.url.params["q"]
    name = "park" if "Park" in query else "restaurant" if "Taberna" in query else "not_found"
    if "Offline" in query:
        return httpx.Response(503)
    return httpx.Response(200, json=json.loads((NOMINATIM / f"{name}.json").read_text("utf-8")))


@respx.mock
async def test_weather_once_per_city_and_places_once_per_trip(
    builder: TripContextBuilder, limiter_sleeps: Sleeps
) -> None:
    forecast = respx.get(FORECAST_URL).mock(side_effect=forecast_reply)
    nominatim = respx.get(NOMINATIM_URL).mock(side_effect=nominatim_reply)
    trip = itinerary(
        {"cities": ["Lisbon"], "places": ["Eduardo VII Park", "Taberna X"]},
        {"cities": ["Lisbon"], "places": ["eduardo vii park"]},  # same place again
        {"cities": ["Lisbon", "Porto"], "travel_day": True, "places": ["Taberna X"]},
        {"cities": ["Porto"], "activities": ["walking"]},
    )
    progress: list[int] = []
    days = await builder.build(trip, geocode, TODAY, TemperatureSensitivity.NORMAL, progress.append)
    assert forecast.call_count == 2  # one range per city
    # Eduardo VII Park and Taberna X in Lisbon, Taberna X in Porto (destination city).
    assert nominatim.call_count == 3
    assert len(limiter_sleeps.calls) == 2  # spacing between the three uncached lookups
    assert progress[0] == 10 and progress[1] == 30 and progress[-1] == 59
    assert progress == sorted(progress)
    assert [d.day_number for d in days] == [1, 2, 3, 4]
    assert days[0].place_norms[0].place_type is PlaceType.PARK_OUTDOORS
    assert days[0].formality_max == 3  # parks: at most 3
    assert days[3].activities == ("walking",) and days[3].place_norms == ()

    # Travel day: both cities' weather, combined to the stricter.
    travel = days[2]
    assert travel.travel_day and [loc.name for loc in travel.locations] == ["Lisbon", "Porto"]
    assert (travel.combined.temp_min_c, travel.combined.temp_max_c) == (6.0, 22.0)
    assert travel.combined.precipitation_probability == 80
    assert travel.needs.outerwear_required and travel.needs.rain_layer_required
    assert travel.labels[0].startswith("Lisbon: ") and travel.labels[1].startswith("Porto: ")


@respx.mock
async def test_cached_places_skip_the_limiter(
    builder: TripContextBuilder, limiter_sleeps: Sleeps
) -> None:
    respx.get(FORECAST_URL).mock(side_effect=forecast_reply)
    nominatim = respx.get(NOMINATIM_URL).mock(side_effect=nominatim_reply)
    trip = itinerary({"cities": ["Lisbon"], "places": ["Eduardo VII Park", "Taberna X"]})
    await builder.build(trip, geocode, TODAY, TemperatureSensitivity.NORMAL)
    calls, sleeps = nominatim.call_count, len(limiter_sleeps.calls)
    await builder.build(trip, geocode, TODAY, TemperatureSensitivity.NORMAL)
    assert (nominatim.call_count, len(limiter_sleeps.calls)) == (calls, sleeps)


@respx.mock
async def test_a_failed_place_gives_generic_guidance_and_planning_goes_on(
    builder: TripContextBuilder,
) -> None:
    respx.get(FORECAST_URL).mock(side_effect=forecast_reply)
    respx.get(NOMINATIM_URL).mock(side_effect=nominatim_reply)
    trip = itinerary({"cities": ["Lisbon"], "places": ["Offline Museum", "Nowhere Hall"]})
    [day] = await builder.build(trip, geocode, TODAY, TemperatureSensitivity.NORMAL)
    sources = [n.source for n in day.place_norms]
    assert sources == [PlaceNormSource.UNAVAILABLE, PlaceNormSource.NOT_FOUND]
    assert all(n.place_type is PlaceType.OTHER for n in day.place_norms)
    assert (day.formality_min, day.formality_max) == (None, None)


@respx.mock
async def test_days_past_the_forecast_use_typical_weather(builder: TripContextBuilder) -> None:
    respx.get(FORECAST_URL).mock(side_effect=forecast_reply)

    def archive(request: httpx.Request) -> httpx.Response:
        start = date.fromisoformat(request.url.params["start_date"])
        end = date.fromisoformat(request.url.params["end_date"])
        n = (end - start).days + 1
        return httpx.Response(
            200,
            json={
                "daily": {
                    "time": [(start + timedelta(days=i)).isoformat() for i in range(n)],
                    "temperature_2m_max": [18.0] * n,
                    "temperature_2m_min": [10.0] * n,
                    "precipitation_sum": [0.0] * n,
                }
            },
        )

    respx.get(ARCHIVE_URL).mock(side_effect=archive)
    trip = TripItinerary.model_validate(
        {
            "start_date": (TODAY + timedelta(days=14)).isoformat(),
            "days": [
                {"day": (TODAY + timedelta(days=14 + i)).isoformat(), "cities": ["Lisbon"]}
                for i in range(4)
            ],
        }
    )
    days = await builder.build(trip, geocode, TODAY, TemperatureSensitivity.NORMAL)
    sources = [d.combined.source for d in days]
    assert sources == [WeatherSource.FORECAST] * 2 + [WeatherSource.HISTORICAL_AVERAGE] * 2
    assert days[3].labels[0] == "Typical weather: the date is more than 16 days away"


@respx.mock
async def test_formality_conflict_and_stale_places_are_labeled(
    builder: TripContextBuilder,
) -> None:
    respx.get(FORECAST_URL).mock(side_effect=forecast_reply)
    knowledge = load_knowledge()
    norms = {
        ("sand", "lisbon"): (
            knowledge.norms(PlaceType.BEACH, PlaceNormSource.MATCHED, "Sand"),
            False,
        ),
        ("hall", "lisbon"): (
            knowledge.norms(PlaceType.OFFICE_GOVERNMENT, PlaceNormSource.MATCHED, "Hall"),
            True,  # from a stale cache entry
        ),
    }
    trip = itinerary({"cities": ["Lisbon"], "places": ["Sand", "Hall"]})
    locations = await builder.locations(trip, geocode)
    weather = await builder.weather(trip, locations, TODAY)
    [day] = day_contexts(trip, locations, weather, norms, TemperatureSensitivity.NORMAL)
    assert (day.formality_min, day.formality_max) == (3, None)  # the more formal side
    assert FORMALITY_CONFLICT_LABEL in day.labels
    assert STALE_PLACE_LABEL in day.labels


@respx.mock
async def test_refresh_updates_numbers_only(builder: TripContextBuilder) -> None:
    route = respx.get(FORECAST_URL).mock(side_effect=forecast_reply)
    trip = itinerary({"cities": ["Lisbon"]}, {"cities": ["Lisbon", "Porto"], "travel_day": True})
    days = await builder.build(trip, geocode, TODAY, TemperatureSensitivity.NORMAL)
    fetched = await builder.refetch(days, TODAY)
    assert set(fetched) == {(1, 0), (2, 0), (2, 1)}
    assert route.call_count == 2  # cached: no new calls beyond the first build
    dry = {"temp_min_c": 20.0, "temp_max_c": 26.0, "precipitation_probability": 0}
    warmer = {key: w.model_copy(update=dry) for key, w in fetched.items()}
    assert days[1].needs.outerwear_required and days[1].needs.rain_layer_required
    refreshed = refresh_weather(days, warmer, TemperatureSensitivity.NORMAL)
    assert refreshed[1].combined.temp_min_c == 20.0
    assert not refreshed[1].needs.outerwear_required
    assert not refreshed[1].needs.rain_layer_required
    assert refreshed[1].place_norms == days[1].place_norms
    assert len(refreshed[1].labels) == len(days[1].labels)
