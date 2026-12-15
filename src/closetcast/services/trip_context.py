"""Trip days with weather, place norms and combined needs (U4 BR-TW1, TW2, BR-TD2, TD3).

Steps 10 to 59 of the planning job (NFR design 1):

- Weather: one ``get_weather_range`` per city over the days spent there (U4-P4), with
  U1's cache, fallbacks and labels. Each day carries its own label (BR-TW1).
- Places: every place of the trip, de-duplicated by (name, city), looked up one by one
  through U3's ``PlaceLookup`` (cache first; uncached lookups go through the shared
  1-per-second limiter). A failed or empty lookup gives generic, labeled guidance and
  planning goes on (U4-R7). Progress moves from 30 to 59 as places finish.
- A travel day looks its places up in the destination city, the second city, because
  the itinerary doesn't say which city a place is in.
- Combined needs: U1's ``weather_needs`` on the stricter weather of the day's cities;
  formality range from matched place types (``trip_checks.formality_range``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from datetime import date

from closetcast.domain.models import (
    Category,
    ClosetItemSummary,
    DailyWeather,
    GeoLocation,
    PlaceNorms,
    PlaceNormSource,
    PlaceType,
    RewearRules,
    TemperatureSensitivity,
    TripContextCity,
    TripContextDay,
    TripContextPlace,
    TripDayChoice,
    TripDayContext,
    TripDayOutfit,
    TripItinerary,
    TripPlanningContext,
)
from closetcast.domain.trip_checks import combined_weather, formality_range
from closetcast.domain.typical_weather import weather_label
from closetcast.domain.weather_rules import weather_needs
from closetcast.knowledge.loader import Knowledge
from closetcast.tools.places import PlaceLookup, PlacesUnavailableError
from closetcast.tools.weather import WeatherService

STALE_PLACE_LABEL = "Place information from a saved lookup; it may be outdated"
FORMALITY_CONFLICT_LABEL = "The day's places differ in dress level; the more formal one is used"
PLACES_START, PLACES_END = 30, 59

Progress = Callable[[int], object]
Geocode = Callable[[str], Awaitable[GeoLocation]]


def _city_key(city: str) -> str:
    return " ".join(city.split()).casefold()


def _place_city(cities: tuple[str, ...]) -> str:
    return cities[-1]


class TripContextBuilder:
    def __init__(self, weather: WeatherService, places: PlaceLookup, knowledge: Knowledge) -> None:
        self._weather = weather
        self._places = places
        self._knowledge = knowledge

    async def locations(self, itinerary: TripItinerary, geocode: Geocode) -> dict[str, GeoLocation]:
        """Every city of the trip, geocoded once (cache first; BR-IT6 checked at confirm)."""
        found: dict[str, GeoLocation] = {}
        for day in itinerary.days:
            for city in day.cities:
                if _city_key(city) not in found:
                    found[_city_key(city)] = await geocode(city)
        return found

    async def weather(
        self,
        itinerary: TripItinerary,
        locations: Mapping[str, GeoLocation],
        today: date,
    ) -> dict[tuple[str, date], DailyWeather]:
        """Per (city, day), with one range call per city (U4-P4)."""
        days_by_city: dict[str, list[date]] = {}
        for day in itinerary.days:
            assert day.day is not None, "a confirmed itinerary has every day dated"
            for city in day.cities:
                days_by_city.setdefault(_city_key(city), []).append(day.day)
        found: dict[tuple[str, date], DailyWeather] = {}
        for key, days in days_by_city.items():
            fetched = await self._weather.get_weather_range(locations[key], days, today)
            for when, weather in fetched.items():
                found[(key, when)] = weather
        return found

    async def _norms(self, name: str, city: str) -> tuple[PlaceNorms, bool]:
        try:
            result = await self._places.lookup(name, city)
        except PlacesUnavailableError:
            return self._knowledge.norms(PlaceType.OTHER, PlaceNormSource.UNAVAILABLE, name), False
        if result.info is None:
            return self._knowledge.norms(PlaceType.OTHER, PlaceNormSource.NOT_FOUND, name), False
        return (
            self._knowledge.norms(result.info.place_type, PlaceNormSource.MATCHED, name),
            result.stale,
        )

    async def place_norms(
        self, itinerary: TripItinerary, progress: Progress | None = None
    ) -> dict[tuple[str, str], tuple[PlaceNorms, bool]]:
        """Per (place, city) key: the norms and whether they came from a stale lookup."""
        wanted: dict[tuple[str, str], tuple[str, str]] = {}
        for day in itinerary.days:
            city = _place_city(day.cities)
            for place in day.places:
                wanted.setdefault((_city_key(place), _city_key(city)), (place, city))
        found: dict[tuple[str, str], tuple[PlaceNorms, bool]] = {}
        total = len(wanted)
        for done, (key, (place, city)) in enumerate(wanted.items(), start=1):
            found[key] = await self._norms(place, city)
            if progress is not None:
                progress(PLACES_START + (PLACES_END - PLACES_START) * done // total)
        return found

    async def refetch(
        self, days: list[TripDayContext], today: date
    ) -> dict[tuple[int, int], DailyWeather]:
        """Fresh weather for saved days, one range call per saved location (BR-TW3).

        Past days are skipped: they keep their saved weather.
        """
        by_location: dict[tuple[float, float], tuple[GeoLocation, list[tuple[int, int]]]] = {}
        for day in days:
            if day.day < today:
                continue
            for index, location in enumerate(day.locations):
                key = (round(location.latitude, 2), round(location.longitude, 2))
                entry = by_location.setdefault(key, (location, []))
                entry[1].append((day.day_number, index))
        dates = {d.day_number: d.day for d in days}
        found: dict[tuple[int, int], DailyWeather] = {}
        for location, slots in by_location.values():
            wanted = sorted({dates[n] for n, _ in slots})
            got = await self._weather.get_weather_range(location, wanted, today)
            for number, index in slots:
                found[(number, index)] = got[dates[number]]
        return found

    async def build(
        self,
        itinerary: TripItinerary,
        geocode: Geocode,
        today: date,
        sensitivity: TemperatureSensitivity,
        progress: Progress | None = None,
    ) -> list[TripDayContext]:
        if progress is not None:
            progress(10)
        locations = await self.locations(itinerary, geocode)
        weather = await self.weather(itinerary, locations, today)
        if progress is not None:
            progress(PLACES_START)
        norms = await self.place_norms(itinerary, progress)
        return day_contexts(itinerary, locations, weather, norms, sensitivity)


def day_contexts(
    itinerary: TripItinerary,
    locations: Mapping[str, GeoLocation],
    weather: Mapping[tuple[str, date], DailyWeather],
    norms: Mapping[tuple[str, str], tuple[PlaceNorms, bool]],
    sensitivity: TemperatureSensitivity,
) -> list[TripDayContext]:
    """Pure: assemble each day from the looked-up parts (BR-TD2, TD3)."""
    days = []
    for number, day in enumerate(itinerary.days, start=1):
        assert day.day is not None
        keys = [_city_key(c) for c in day.cities]
        day_weather = tuple(weather[(k, day.day)] for k in keys)
        combined = combined_weather(day_weather)
        city = _city_key(_place_city(day.cities))
        found = [norms[(_city_key(p), city)] for p in day.places]
        place_norms = tuple(n for n, _ in found)
        low, high, conflict = formality_range(place_norms)
        labels: list[str] = []
        for name, w in zip(day.cities, day_weather, strict=True):
            label = weather_label(w)
            labels.append(f"{name}: {label}" if len(day.cities) == 2 else label)
        if any(stale for _, stale in found):
            labels.append(STALE_PLACE_LABEL)
        if conflict:
            labels.append(FORMALITY_CONFLICT_LABEL)
        days.append(
            TripDayContext(
                day_number=number,
                day=day.day,
                locations=tuple(locations[k] for k in keys),
                weather=day_weather,
                combined=combined,
                needs=weather_needs(combined, sensitivity),
                formality_min=low,
                formality_max=high,
                place_norms=place_norms,
                activities=day.activities,
                travel_day=day.travel_day,
                labels=tuple(labels),
            )
        )
    return days


def refresh_weather(
    days: list[TripDayContext],
    fetched: Mapping[tuple[int, int], DailyWeather],
    sensitivity: TemperatureSensitivity,
) -> list[TripDayContext]:
    """BR-TW3: new numbers and labels for saved days; places and formality unchanged.

    ``fetched`` is keyed by (day number, city index); missing entries keep the old values.
    """
    refreshed = []
    for day in days:
        names = [loc.name for loc in day.locations]
        day_weather = tuple(
            fetched.get((day.day_number, i), old) for i, old in enumerate(day.weather)
        )
        combined = combined_weather(day_weather)
        weather_labels = [
            f"{n}: {weather_label(w)}" if len(names) == 2 else weather_label(w)
            for n, w in zip(names, day_weather, strict=True)
        ]
        other = list(day.labels[len(day.weather) :])
        refreshed.append(
            day.model_copy(
                update={
                    "weather": day_weather,
                    "combined": combined,
                    "needs": weather_needs(combined, sensitivity),
                    "labels": tuple(weather_labels + other),
                }
            )
        )
    return refreshed


# ------------------------------------------------------------- AI context (U4-SC3)


def _context_day(day: TripDayContext, uncovered: Sequence[str]) -> TripContextDay:
    prefix = f"day {day.day_number}: "
    return TripContextDay(
        day_number=day.day_number,
        day=day.day,
        weekday=day.day.strftime("%A"),
        cities=[
            TripContextCity(
                name=loc.name,
                high_c=w.temp_max_c,
                low_c=w.temp_min_c,
                rain_chance=w.precipitation_probability,
            )
            for loc, w in zip(day.locations, day.weather, strict=True)
        ],
        travel_day=day.travel_day,
        needs=day.needs,
        formality_min=day.formality_min,
        formality_max=day.formality_max,
        places=[
            TripContextPlace(label=n.label, recommendation=n.recommendation)  # no venue text
            for n in day.place_norms
        ],
        activities=list(day.activities),
        labels=list(day.labels),
        uncovered=[u.removeprefix(prefix) for u in uncovered if u.startswith(prefix)],
    )


def trip_ai_context(
    *,
    today: date,
    days: Sequence[TripDayContext],
    items: Sequence[ClosetItemSummary],
    rules: RewearRules,
    distinct_target: int,
    uncovered: Sequence[str] = (),
    profile_summary: str | None = None,
    current_outfits: Sequence[TripDayOutfit] = (),
    named_days: Iterable[int] = (),
) -> TripPlanningContext:
    """What ``trip`` and ``refine_trip`` see. ``items`` is the capsule for planning and
    the whole non-deleted closet for refinement (U4-SC3); the caller chooses."""
    return TripPlanningContext(
        today=today,
        days=[_context_day(d, uncovered) for d in days],
        items=list(items),
        rewear_rules={c.value: rules.rule(c).label for c in Category},
        distinct_target=distinct_target,
        profile_summary=profile_summary,
        current_outfits=[
            TripDayChoice(
                day_number=o.day_number, item_ids=list(o.item_ids), explanation=o.explanation
            )
            for o in current_outfits
        ],
        named_days=sorted(set(named_days)),
    )
