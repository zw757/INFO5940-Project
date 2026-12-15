"""U4's weather range method: one call per range, U1's cache keys and fallbacks (U4-P4)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx
import pytest
import respx

from closetcast.db.cache import CacheRepository
from closetcast.domain.errors import ValidationFailedError, WeatherUnavailableError
from closetcast.domain.models import (
    Freshness,
    GeoLocation,
    TypicalWeatherReason,
    WeatherSource,
)
from closetcast.tools.weather import ARCHIVE_URL, FORECAST_URL, WeatherService
from tests.support.fixed import FixedClock
from tests.unit.tools.conftest import SleepRecorder

TODAY = date(2026, 12, 11)
LAST_FORECAST_DAY = TODAY + timedelta(days=15)


@pytest.fixture
def location(clock: FixedClock) -> GeoLocation:
    return GeoLocation(
        name="Lisbon",
        country="Portugal",
        latitude=38.72,
        longitude=-9.14,
        freshness=Freshness(fetched_at=clock.now()),
    )


@pytest.fixture
def service(
    client: httpx.AsyncClient, cache: CacheRepository, sleep: SleepRecorder
) -> WeatherService:
    return WeatherService(client, cache, sleep)


def span(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def forecast_body(days: list[date], missing: date | None = None) -> dict[str, Any]:
    return {
        "daily": {
            "time": [d.isoformat() for d in days],
            "temperature_2m_max": [None if d == missing else 15.0 + d.day % 3 for d in days],
            "temperature_2m_min": [8.0 for _ in days],
            "precipitation_probability_max": [40 for _ in days],
        }
    }


def archive_body(request: httpx.Request) -> httpx.Response:
    start = date.fromisoformat(request.url.params["start_date"])
    end = date.fromisoformat(request.url.params["end_date"])
    days = span(start, end)
    return httpx.Response(
        200,
        json={
            "daily": {
                "time": [d.isoformat() for d in days],
                "temperature_2m_max": [14.0] * len(days),
                "temperature_2m_min": [6.0] * len(days),
                "precipitation_sum": [2.0 if i % 4 == 0 else 0.0 for i in range(len(days))],
            }
        },
    )


def forecast_reply(request: httpx.Request) -> httpx.Response:
    start = date.fromisoformat(request.url.params["start_date"])
    end = date.fromisoformat(request.url.params["end_date"])
    return httpx.Response(200, json=forecast_body(span(start, end)))


@respx.mock
async def test_one_forecast_call_for_a_week(service: WeatherService, location: GeoLocation) -> None:
    days = span(TODAY + timedelta(days=2), TODAY + timedelta(days=8))
    route = respx.get(FORECAST_URL).mock(side_effect=forecast_reply)
    found = await service.get_weather_range(location, days, TODAY)
    assert route.call_count == 1
    params = route.calls[0].request.url.params
    assert (params["start_date"], params["end_date"]) == ("2026-12-13", "2026-12-19")
    assert list(found) == days
    assert all(w.source is WeatherSource.FORECAST for w in found.values())
    # U1's per-day method reads the same cache entries: no new call.
    again = await service.get_weather(location, days[3], TODAY)
    assert again == found[days[3]]
    assert route.call_count == 1


@respx.mock
async def test_per_day_cache_is_reused_by_the_range(
    service: WeatherService, location: GeoLocation
) -> None:
    day = TODAY + timedelta(days=3)
    route = respx.get(FORECAST_URL).mock(side_effect=forecast_reply)
    await service.get_weather(location, day, TODAY)
    await service.get_weather_range(location, [day], TODAY)
    assert route.call_count == 1
    await service.get_weather_range(location, [day, day + timedelta(days=1)], TODAY)
    assert route.call_count == 2
    assert route.calls[1].request.url.params["start_date"] == (day + timedelta(days=1)).isoformat()


@respx.mock
async def test_range_across_the_sixteen_day_boundary(
    service: WeatherService, location: GeoLocation
) -> None:
    days = span(LAST_FORECAST_DAY - timedelta(days=2), LAST_FORECAST_DAY + timedelta(days=3))
    forecast = respx.get(FORECAST_URL).mock(side_effect=forecast_reply)
    archive = respx.get(ARCHIVE_URL).mock(side_effect=archive_body)
    found = await service.get_weather_range(location, days, TODAY)
    assert forecast.call_count == 1 and archive.call_count == 1
    assert forecast.calls[0].request.url.params["end_date"] == LAST_FORECAST_DAY.isoformat()
    sources = [found[d].source for d in days]
    assert sources == [WeatherSource.FORECAST] * 3 + [WeatherSource.HISTORICAL_AVERAGE] * 3
    later = found[days[-1]]
    assert later.typical_reason is TypicalWeatherReason.BEYOND_FORECAST_HORIZON
    assert (later.temp_max_c, later.temp_min_c) == (14.0, 6.0)
    # Same value as U1's per-day method computes, from cache.
    assert await service.get_weather(location, days[-1], TODAY) == later
    assert archive.call_count == 1


@respx.mock
async def test_forecast_failure_falls_back_to_typical(
    service: WeatherService, location: GeoLocation
) -> None:
    days = span(TODAY, TODAY + timedelta(days=2))
    respx.get(FORECAST_URL).mock(return_value=httpx.Response(400))
    archive = respx.get(ARCHIVE_URL).mock(side_effect=archive_body)
    found = await service.get_weather_range(location, days, TODAY)
    assert archive.call_count == 1
    assert {w.typical_reason for w in found.values()} == {TypicalWeatherReason.FORECAST_UNAVAILABLE}


@respx.mock
async def test_a_day_missing_from_the_forecast_falls_back_alone(
    service: WeatherService, location: GeoLocation
) -> None:
    days = span(TODAY, TODAY + timedelta(days=2))
    respx.get(FORECAST_URL).mock(
        return_value=httpx.Response(200, json=forecast_body(days, missing=days[1]))
    )
    respx.get(ARCHIVE_URL).mock(side_effect=archive_body)
    found = await service.get_weather_range(location, days, TODAY)
    assert [found[d].source for d in days] == [
        WeatherSource.FORECAST,
        WeatherSource.HISTORICAL_AVERAGE,
        WeatherSource.FORECAST,
    ]


@respx.mock
async def test_stale_typical_weather_is_used_when_the_archive_fails(
    service: WeatherService, location: GeoLocation, clock: FixedClock
) -> None:
    far = TODAY + timedelta(days=60)
    archive = respx.get(ARCHIVE_URL).mock(side_effect=archive_body)
    first = await service.get_weather_range(location, [far], TODAY)
    clock.advance(timedelta(days=60).total_seconds())  # past the 30-day lifetime
    archive.mock(return_value=httpx.Response(400))
    second = await service.get_weather_range(location, [far], TODAY)
    assert second[far].freshness.stale
    assert second[far].temp_max_c == first[far].temp_max_c


@respx.mock
async def test_no_data_at_all_raises(service: WeatherService, location: GeoLocation) -> None:
    respx.get(ARCHIVE_URL).mock(return_value=httpx.Response(400))
    with pytest.raises(WeatherUnavailableError):
        await service.get_weather_range(location, [TODAY + timedelta(days=40)], TODAY)


async def test_past_days_are_rejected(service: WeatherService, location: GeoLocation) -> None:
    with pytest.raises(ValidationFailedError):
        await service.get_weather_range(location, [TODAY - timedelta(days=1)], TODAY)
