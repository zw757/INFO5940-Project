"""Hypothesis strategies for U4: itineraries, re-wear rules, trip days and closets (PBT-07).

Builds on the U1 (``tests.strategies.domain``) and U3 (``tests.strategies.u3``)
strategies. Small trip closets keep the brute-force oracle fast (PBT-05).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from hypothesis import strategies as st

from closetcast.domain.capsule import DaySlots
from closetcast.domain.models import (
    Capsule,
    Category,
    ClosetItem,
    DailyWeather,
    Freshness,
    GeoLocation,
    ItineraryDay,
    LuggageSize,
    RewearKind,
    RewearRule,
    RewearRules,
    TemperatureSensitivity,
    Trip,
    TripDayContext,
    TripDayOutfit,
    TripItinerary,
    TripPlan,
    TripStatus,
    WeatherSource,
)
from closetcast.domain.packing import pack
from closetcast.domain.weather_rules import weather_needs
from tests.strategies.domain import dates
from tests.strategies.u3 import texts

FETCHED = Freshness(fetched_at=datetime(2026, 12, 14, 9, 0, tzinfo=UTC))
SLOT_CATEGORIES = [
    Category.TOP,
    Category.BOTTOM,
    Category.DRESS,
    Category.SHOES,
    Category.OUTERWEAR,
]


@st.composite
def rewear_rules_one(draw: st.DrawFn) -> RewearRule:
    kind = draw(st.sampled_from(list(RewearKind)))
    days = draw(st.integers(min_value=1, max_value=7)) if kind is RewearKind.AFTER_DAYS else None
    return RewearRule(kind=kind, days=days)


@st.composite
def rewear_rules(draw: st.DrawFn) -> RewearRules:
    return RewearRules(**{c.value: draw(rewear_rules_one()) for c in Category})


@st.composite
def itinerary_days(draw: st.DrawFn, day: date | None = None) -> ItineraryDay:
    travel = draw(st.booleans())
    cities = draw(st.lists(texts(30), min_size=1, max_size=2 if travel else 1))
    return ItineraryDay(
        day=day,
        cities=tuple(cities),
        places=tuple(draw(st.lists(texts(40), max_size=3))),
        activities=tuple(draw(st.lists(texts(20), max_size=3))),
        travel_day=travel,
    )


@st.composite
def itineraries(draw: st.DrawFn, confirmed: bool | None = None) -> TripItinerary:
    count = draw(st.integers(min_value=0 if confirmed is False else 1, max_value=14))
    dated = confirmed if confirmed is not None else draw(st.booleans())
    start = draw(dates) if dated else None
    days = tuple(
        draw(itinerary_days(start + timedelta(days=i) if start else None)) for i in range(count)
    )
    return TripItinerary(
        start_date=start,
        days=days,
        luggage=draw(st.sampled_from(list(LuggageSize))),
        rewear=draw(rewear_rules()),
        cut_after_day_14=draw(st.booleans()),
        start_date_found=draw(st.booleans()),
    )


@st.composite
def slot_items(draw: st.DrawFn, max_per_category: int = 3, first_id: int = 1) -> list[ClosetItem]:
    """A small closet of slot categories with realistic warmth and formality."""
    items: list[ClosetItem] = []
    next_id = first_id
    for category in SLOT_CATEGORIES:
        for _ in range(draw(st.integers(min_value=0, max_value=max_per_category))):
            items.append(
                ClosetItem(
                    id=next_id,
                    category=category,
                    warmth=draw(st.integers(min_value=1, max_value=5)),
                    rain_suitable=draw(st.booleans()),
                    formality=draw(st.integers(min_value=1, max_value=5)),
                    subcategory=draw(st.sampled_from([None, "shorts", "skirt", "jeans"]))
                    if category is Category.BOTTOM
                    else None,
                )
            )
            next_id += 1
    return draw(st.permutations(items)) if items else items


def weather(day: date, low: float, high: float, rain: int | None) -> DailyWeather:
    return DailyWeather(
        day=day,
        temp_min_c=min(low, high),
        temp_max_c=max(low, high),
        precipitation_probability=rain,
        source=WeatherSource.FORECAST,
        freshness=FETCHED,
    )


day_weathers = st.tuples(
    st.sampled_from([2.0, 8.0, 14.0, 20.0]),
    st.sampled_from([10.0, 18.0, 25.0, 30.0]),
    st.sampled_from([None, 10, 70]),
)


@st.composite
def day_slots(draw: st.DrawFn, max_days: int = 5) -> list[DaySlots]:
    count = draw(st.integers(min_value=1, max_value=max_days))
    slots = []
    for n in range(1, count + 1):
        low, high, rain = draw(day_weathers)
        needs = weather_needs(
            weather(date(2027, 3, n), low, high, rain), TemperatureSensitivity.NORMAL
        )
        low_f = draw(st.sampled_from([None, None, 2, 3]))
        high_f = draw(st.sampled_from([None, None, 3, 4]))
        if low_f is not None and high_f is not None and low_f > high_f:
            high_f = None
        slots.append(
            DaySlots(
                day_number=n,
                needs=needs,
                formality_min=low_f,
                formality_max=high_f,
                need_outerwear=needs.outerwear_required,
            )
        )
    return slots


LOCATION = GeoLocation(
    name="Testville", country="Nowhere", latitude=41.4, longitude=2.2, freshness=FETCHED
)


def trip_day(n: int, low: float, high: float, rain: int | None, start: date) -> TripDayContext:
    w = weather(start + timedelta(days=n - 1), low, high, rain)
    return TripDayContext(
        day_number=n,
        day=w.day,
        locations=(LOCATION,),
        weather=(w,),
        combined=w,
        needs=weather_needs(w, TemperatureSensitivity.NORMAL),
    )


PLAN_CLOSET = [
    ClosetItem(id=i, category=c, warmth=2, rain_suitable=True, formality=3)
    for i, c in enumerate(
        [Category.TOP] * 4 + [Category.BOTTOM] * 2 + [Category.SHOES, Category.OUTERWEAR],
        start=1,
    )
]


def make_plan(
    days: int, start: date = date(2027, 3, 15), shift: int = 0, saved_minute: int = 0
) -> TripPlan:
    """A valid small plan: ``shift`` changes which tops are worn, to tell plans apart."""
    contexts = tuple(trip_day(n, 15, 22, 0, start) for n in range(1, days + 1))
    outfits = tuple(
        TripDayOutfit(
            day_number=n, item_ids=(1 + (n + shift) % 4, 5 + n % 2, 7), explanation="Mild."
        )
        for n in range(1, days + 1)
    )
    return TripPlan(
        days=contexts,
        outfits=outfits,
        capsule=Capsule(item_ids=tuple(range(1, 8)), bulk_total=6.0, distinct_target=days),
        packing=pack(outfits, PLAN_CLOSET, LuggageSize.CARRY_ON, RewearRules()),
        weather_as_of=FETCHED.fetched_at,
        saved_at=FETCHED.fetched_at + timedelta(minutes=saved_minute),
    )


def make_trip(itinerary: TripItinerary, plan: TripPlan | None = None, trip_id: int = 1) -> Trip:
    return Trip(
        id=trip_id,
        status=TripStatus.READY if plan else TripStatus.DRAFT,
        itinerary=itinerary,
        plan=plan,
        created_at=FETCHED.fetched_at,
        updated_at=FETCHED.fetched_at,
    )


@st.composite
def saved_plans(draw: st.DrawFn) -> TripPlan:
    return make_plan(
        draw(st.integers(min_value=1, max_value=5)),
        shift=draw(st.integers(min_value=0, max_value=3)),
        saved_minute=draw(st.integers(min_value=0, max_value=1000)),
    )
