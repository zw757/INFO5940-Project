"""Example tests for U4's pure rules: bulk, re-wear, combined weather, formality range,
the trip validator, refinement merge and day scope (PBT-10, beside the property tests)."""

from __future__ import annotations

from datetime import date

import pytest

from closetcast.domain.bulk import (
    BUDGETS,
    bulk,
    next_size_that_fits,
    packed_bulk,
    travel_day_items,
)
from closetcast.domain.errors import CATALOG
from closetcast.domain.models import (
    Category,
    ChangedDay,
    ClosetItem,
    ItineraryDay,
    LuggageSize,
    PlaceNorms,
    PlaceNormSource,
    PlaceType,
    RewearKind,
    RewearRule,
    RewearRules,
    TemperatureSensitivity,
    TripDayOutfit,
    TripItinerary,
    TripOutput,
    WeatherSource,
)
from closetcast.domain.rewear import can_rewear, conflicts, loosen
from closetcast.domain.trip_checks import (
    TripChecks,
    base_key,
    combined_weather,
    distinct_bases,
    formality_range,
    merge_changed,
    named_days,
    trip_problems,
    trip_validator,
)
from closetcast.domain.weather_rules import weather_needs
from tests.strategies.u4 import trip_day, weather

START = date(2027, 3, 15)  # a Monday


def item(
    item_id: int,
    category: Category,
    warmth: int = 2,
    rain: bool = False,
    formality: int = 3,
    sub: str | None = None,
) -> ClosetItem:
    return ClosetItem(
        id=item_id,
        category=category,
        warmth=warmth,
        rain_suitable=rain,
        formality=formality,
        subcategory=sub,
    )


# ------------------------------------------------------------------------- bulk


@pytest.mark.parametrize(
    ("closet_item", "expected"),
    [
        (item(1, Category.TOP, warmth=2), 1.0),
        (item(1, Category.TOP, warmth=4), 2.0),
        (item(1, Category.BOTTOM), 2.0),
        (item(1, Category.BOTTOM, sub="denim shorts"), 1.0),
        (item(1, Category.BOTTOM, sub="Skirt"), 1.0),
        (item(1, Category.DRESS), 2.0),
        (item(1, Category.OUTERWEAR, warmth=1), 2.0),
        (item(1, Category.OUTERWEAR, warmth=3), 3.0),
        (item(1, Category.OUTERWEAR, warmth=5), 5.0),
        (item(1, Category.SHOES), 3.0),
        (item(1, Category.ACCESSORY), 0.5),
    ],
)
def test_bulk_scores(closet_item: ClosetItem, expected: float) -> None:
    assert bulk(closet_item) == expected


def test_budgets() -> None:
    assert BUDGETS == {
        LuggageSize.PERSONAL_ITEM: 12.0,
        LuggageSize.CARRY_ON: 24.0,
        LuggageSize.CHECKED: 48.0,
    }


def test_travel_day_items_are_the_bulkiest_coat_and_shoes() -> None:
    items = [
        item(1, Category.OUTERWEAR, warmth=2),
        item(2, Category.OUTERWEAR, warmth=5),
        item(3, Category.SHOES),
        item(4, Category.SHOES),
        item(5, Category.TOP),
    ]
    assert travel_day_items(items) == {2, 3}  # shoes tie: the lower ID
    assert packed_bulk(items) == 2.0 + 3.0 + 1.0


def test_next_size_that_fits() -> None:
    assert next_size_that_fits(LuggageSize.PERSONAL_ITEM, 20) is LuggageSize.CARRY_ON
    assert next_size_that_fits(LuggageSize.PERSONAL_ITEM, 30) is LuggageSize.CHECKED
    assert next_size_that_fits(LuggageSize.CHECKED, 30) is None


# ---------------------------------------------------------------------- re-wear


def test_rewear_defaults() -> None:
    rules = RewearRules()
    assert rules.top == RewearRule(kind=RewearKind.AFTER_DAYS, days=2)
    assert rules.dress == RewearRule(kind=RewearKind.AFTER_DAYS, days=2)
    for category in (Category.BOTTOM, Category.OUTERWEAR, Category.SHOES, Category.ACCESSORY):
        assert rules.rule(category).kind is RewearKind.FREE


def test_after_two_days_means_day_one_then_day_three() -> None:
    rule = RewearRule(kind=RewearKind.AFTER_DAYS, days=2)
    assert not can_rewear(rule, 1, 2)
    assert can_rewear(rule, 1, 3)
    assert not can_rewear(RewearRule(kind=RewearKind.NEVER), 1, 9)
    assert can_rewear(RewearRule(kind=RewearKind.FREE), 1, 2)


def test_rewear_rule_needs_days_exactly_for_after_days() -> None:
    with pytest.raises(ValueError):
        RewearRule(kind=RewearKind.AFTER_DAYS)
    with pytest.raises(ValueError):
        RewearRule(kind=RewearKind.FREE, days=2)


def test_conflicts_list_each_broken_pair() -> None:
    categories = {1: Category.TOP, 2: Category.BOTTOM}
    found = conflicts([(1, [1, 2]), (2, [1, 2]), (3, [1, 2])], categories, RewearRules())
    assert [(c.item_id, c.days) for c in found] == [(1, (1, 2)), (1, (2, 3))]


def test_loosen_steps() -> None:
    never = RewearRule(kind=RewearKind.NEVER)
    after3 = RewearRule(kind=RewearKind.AFTER_DAYS, days=3)
    two = loosen(never)
    assert two == RewearRule(kind=RewearKind.AFTER_DAYS, days=2)
    assert loosen(after3) == two
    one = loosen(two)
    assert one == RewearRule(kind=RewearKind.AFTER_DAYS, days=1)
    assert loosen(one) == RewearRule(kind=RewearKind.FREE)
    assert loosen(RewearRule(kind=RewearKind.FREE)) is None


# ------------------------------------------------------------- itinerary model


def test_two_cities_only_on_a_travel_day() -> None:
    with pytest.raises(ValueError):
        ItineraryDay(cities=("Barcelona", "Madrid"))
    day = ItineraryDay(cities=("Barcelona", "Madrid"), travel_day=True)
    assert TripItinerary(days=(day,)).title == "Barcelona · Madrid"


def test_new_error_codes() -> None:
    assert CATALOG["ITINERARY_UNPARSEABLE"].message == "We couldn't find trip days in this text."
    for code in (
        "TRIP_START_DATE_REQUIRED",
        "TRIP_DATES_INVALID",
        "TRIP_TOO_LONG",
        "TRIP_NOT_READY",
        "REFINEMENT_OUT_OF_SCOPE",
    ):
        assert CATALOG[code].status in (409, 422)


# ------------------------------------------------------------- combined weather


def test_travel_day_weather_takes_the_stricter_city() -> None:
    cold_dry = weather(START, 5.0, 12.0, 10)
    warm_wet = weather(START, 15.0, 22.0, 70)
    combined = combined_weather([cold_dry, warm_wet])
    assert (combined.temp_min_c, combined.temp_max_c) == (5.0, 22.0)
    assert combined.precipitation_probability == 70
    needs = weather_needs(combined, TemperatureSensitivity.NORMAL)
    assert needs.outerwear_required and needs.rain_layer_required


def test_combined_weather_keeps_the_typical_label() -> None:
    typical = weather(START, 5, 12, None).model_copy(
        update={
            "source": WeatherSource.HISTORICAL_AVERAGE,
            "typical_reason": "beyond_forecast_horizon",
        }
    )
    combined = combined_weather([weather(START, 5, 12, 20), typical])
    assert combined.source is WeatherSource.HISTORICAL_AVERAGE
    assert combined.precipitation_probability == 20


# ---------------------------------------------------------------- formality range


def norms(place_type: PlaceType, source: PlaceNormSource = PlaceNormSource.MATCHED) -> PlaceNorms:
    return PlaceNorms(place_type=place_type, label="x", recommendation="y", source=source)


def test_formality_range_from_places() -> None:
    assert formality_range([]) == (None, None, False)
    assert formality_range([norms(PlaceType.BEACH)]) == (None, 2, False)
    assert formality_range([norms(PlaceType.BEACH, PlaceNormSource.NOT_FOUND)]) == (
        None,
        None,
        False,
    )
    assert formality_range([norms(PlaceType.OFFICE_GOVERNMENT), norms(PlaceType.BEACH)]) == (
        3,
        None,
        True,
    )


# ------------------------------------------------------------------- validator


CLOSET = [
    item(1, Category.TOP),
    item(2, Category.TOP),
    item(3, Category.TOP),
    item(4, Category.BOTTOM),
    item(5, Category.BOTTOM),
    item(6, Category.SHOES),
    item(7, Category.OUTERWEAR, warmth=2, rain=True),
    item(8, Category.DRESS),
]
DAYS = [
    trip_day(1, 15, 22, 10, START),
    trip_day(2, 15, 22, 80, START),
    trip_day(3, 15, 22, 0, START),
]


def checks(allowed: set[int] | None = None, target: int = 3) -> TripChecks:
    return TripChecks(
        days=DAYS,
        closet=CLOSET,
        allowed=frozenset(allowed or {i.id for i in CLOSET}),
        rules=RewearRules(),
        sensitivity=TemperatureSensitivity.NORMAL,
        distinct_target=target,
    )


def test_a_valid_trip_has_no_problems() -> None:
    outfits = [(1, [1, 4, 6]), (2, [2, 5, 6, 7]), (3, [8, 6])]
    assert trip_problems(outfits, checks()) == []


def test_validator_reports_every_problem_with_day_numbers() -> None:
    outfits = [(1, [1, 4, 6]), (2, [1, 4, 6]), (2, [99])]
    problems = trip_problems(outfits, checks(allowed={1, 4, 6}))
    text = "\n".join(problems)
    assert "DAYS_NOT_COVERED" in text
    assert "day 2: MISSING_RAIN_LAYER" in text
    assert "day 2: UNKNOWN_CLOSET_ITEM" in text
    assert "REWEAR_RULE: item 1 is worn on days 1 and 2" in text
    assert "NOT_ENOUGH_VARIETY" in text


def test_items_outside_the_capsule_are_rejected() -> None:
    problems = trip_problems(
        [(1, [2, 4, 6]), (2, [1, 5, 6, 7]), (3, [8, 6])], checks({1, 4, 5, 6, 7, 8})
    )
    assert problems == ["day 1: NOT_IN_CAPSULE: items not allowed for this trip: [2]"]


def test_trip_validator_reads_ai_output() -> None:
    output = TripOutput.model_validate(
        {
            "days": [
                {"day_number": 1, "item_ids": [1, 4, 6], "explanation": "Mild"},
                {"day_number": 2, "item_ids": [2, 5, 6, 7], "explanation": "Rain"},
                {"day_number": 3, "item_ids": [8, 6], "explanation": "Dress"},
            ]
        }
    )
    assert trip_validator(checks())(output) == []


def test_distinct_bases_count_tops_bottoms_and_dresses_only() -> None:
    categories = {i.id: i.category for i in CLOSET}
    assert base_key([1, 4, 6, 7], categories) == {1, 4}
    assert distinct_bases([[1, 4, 6], [1, 4, 7], [8], [2, 4]], categories) == 3


# --------------------------------------------------------------------- refinement


def test_merge_changes_only_the_named_days() -> None:
    saved = (
        TripDayOutfit(day_number=1, item_ids=(1, 4, 6), explanation="a"),
        TripDayOutfit(day_number=2, item_ids=(2, 5, 6, 7), explanation="b", changed_reason="old"),
    )
    change = ChangedDay(day_number=1, item_ids=[3, 4, 6], explanation="new", reason="warmer")
    merged = merge_changed(saved, [change])
    assert merged[0].item_ids == (3, 4, 6) and merged[0].changed_reason == "warmer"
    assert merged[1].item_ids == saved[1].item_ids and merged[1].changed_reason is None


@pytest.mark.parametrize(
    ("feedback", "expected"),
    [
        ("swap the blazer on day 2 for something warmer", {2}),
        ("Day 3 and day 14 please", {3}),
        ("On Tuesday I want sneakers", {2}),
        ("for mar 17 something formal", {3}),
        ("on the 16th of March", {2}),
        ("2027-03-15 is cold", {1}),
        ("3/16 is cold", {2}),
        ("no skirts this trip", set()),
        ("a sunny wedding", set()),
    ],
)
def test_named_days(feedback: str, expected: set[int]) -> None:
    days = [(1, START), (2, date(2027, 3, 16)), (3, date(2027, 3, 17))]
    assert named_days(feedback, days) == expected
