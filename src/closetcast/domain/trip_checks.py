"""Trip-day rules and the trip validator (U4 BR-TD2, BR-TD3, BR-TP3, BR-TR2 to BR-TR4). Pure.

Problem texts carry rule codes, day numbers and item IDs only, never user text, so one
corrective retry can fix every problem at once (U1 BR-V3).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from closetcast.domain.composition import OutfitNeeds, check_composition
from closetcast.domain.errors import ClosetCastError, ValidationFailedError
from closetcast.domain.gaps import FORMALITY_TOLERANCE
from closetcast.domain.models import (
    Category,
    ChangedDay,
    ClosetItem,
    DailyWeather,
    Freshness,
    Outfit,
    PlaceNorms,
    PlaceNormSource,
    PlaceType,
    RewearRules,
    TemperatureSensitivity,
    TripDayContext,
    TripDayOutfit,
    TripOutput,
    TripRefinementOutput,
    TypicalWeatherReason,
    WeatherSource,
)
from closetcast.domain.outfits import outfit_problems, owned_ids
from closetcast.domain.rewear import conflicts
from closetcast.domain.weather_rules import check_weather_fit

# --------------------------------------------------------------- combined weather (BR-TD2)


def combined_weather(weathers: Sequence[DailyWeather]) -> DailyWeather:
    """The stricter of the cities: highest high, lowest low, highest rain chance.

    Feeding this to U1's ``weather_needs`` gives outerwear if either city needs it (the
    colder city's low), a rain layer if either city needs one, and no coat if either
    city is too hot for one. Typical weather wins over a forecast for the label, and the
    oldest fetch time is kept.
    """
    if not weathers:
        raise ValueError("at least one city's weather is needed")
    if len(weathers) == 1:
        return weathers[0]
    probabilities = [w.precipitation_probability for w in weathers]
    known = [p for p in probabilities if p is not None]
    typical = [w for w in weathers if w.source is WeatherSource.HISTORICAL_AVERAGE]
    reason: TypicalWeatherReason | None = typical[0].typical_reason if typical else None
    oldest = min(weathers, key=lambda w: w.freshness.fetched_at).freshness
    return DailyWeather(
        day=weathers[0].day,
        temp_max_c=max(w.temp_max_c for w in weathers),
        temp_min_c=min(w.temp_min_c for w in weathers),
        precipitation_probability=max(known) if known else None,
        source=WeatherSource.HISTORICAL_AVERAGE if typical else WeatherSource.FORECAST,
        typical_reason=reason,
        freshness=Freshness(
            fetched_at=oldest.fetched_at, stale=any(w.freshness.stale for w in weathers)
        ),
    )


# ------------------------------------------------------------ formality range (BR-TD3)

# Place types that set a formality range for the day; others set none.
PLACE_FORMALITY: dict[PlaceType, tuple[int | None, int | None]] = {
    PlaceType.BEACH: (None, 2),
    PlaceType.PARK_OUTDOORS: (None, 3),
    PlaceType.THEATER_CONCERT: (2, None),
    PlaceType.OFFICE_GOVERNMENT: (3, None),
}
RANGE_CONFLICT_NOTE = "Places with different dress levels: the more formal one is followed"


def formality_range(
    norms: Iterable[PlaceNorms],
) -> tuple[int | None, int | None, bool]:
    """(lowest allowed, highest allowed, conflict) from the day's identified places.

    The highest minimum and the lowest maximum. When they conflict, the more formal side
    wins (the maximum is dropped) and ``conflict`` is true.
    """
    lows: list[int] = []
    highs: list[int] = []
    for norm in norms:
        if norm.source is not PlaceNormSource.MATCHED:
            continue
        low, high = PLACE_FORMALITY.get(norm.place_type, (None, None))
        if low is not None:
            lows.append(low)
        if high is not None:
            highs.append(high)
    low_bound = max(lows) if lows else None
    high_bound = min(highs) if highs else None
    if low_bound is not None and high_bound is not None and low_bound > high_bound:
        return low_bound, None, True
    return low_bound, high_bound, False


def formality_fits(item: ClosetItem, low: int | None, high: int | None) -> bool:
    """Within the range, with U2's one-level tolerance on each side (BR-P5)."""
    if low is not None and item.formality < low - FORMALITY_TOLERANCE:
        return False
    return not (high is not None and item.formality > high + FORMALITY_TOLERANCE)


# ------------------------------------------------------------------ bases (FQ2 = C)

BASE_CATEGORIES = frozenset({Category.TOP, Category.BOTTOM, Category.DRESS})


def base_key(item_ids: Iterable[int], categories: Mapping[int, Category]) -> frozenset[int]:
    """The tops, bottom or dress of an outfit: what makes two outfits different."""
    return frozenset(i for i in item_ids if categories.get(i) in BASE_CATEGORIES)


def distinct_bases(outfits: Iterable[Sequence[int]], categories: Mapping[int, Category]) -> int:
    keys = {base_key(ids, categories) for ids in outfits}
    keys.discard(frozenset())
    return len(keys)


# ------------------------------------------------------------------- validator (BR-TP3)


@dataclass(frozen=True)
class TripChecks:
    days: Sequence[TripDayContext]
    closet: Sequence[ClosetItem]
    allowed: frozenset[int]  # the capsule (planning) or every owned item (refinement)
    rules: RewearRules
    sensitivity: TemperatureSensitivity
    distinct_target: int
    allowed_code: str = "NOT_IN_CAPSULE"
    # Per day, "FORMALITY:<category>" for each formality range nothing owned meets
    # (``capsule.excused_for``). Unmeetable weather needs are already U1 unmet needs.
    excused: Mapping[int, frozenset[str]] = field(default_factory=dict)


def _day_problems(day: TripDayContext, item_ids: Sequence[int], checks: TripChecks) -> list[str]:
    outfit = Outfit(item_ids=list(item_ids), explanation="check")
    problems = outfit_problems(outfit, owned_ids(checks.closet))
    outside = sorted(set(item_ids) - checks.allowed - (set(item_ids) - owned_ids(checks.closet)))
    if outside:
        problems.append(f"{checks.allowed_code}: items not allowed for this trip: {outside}")
    needs = OutfitNeeds(weather_requires_outerwear=day.needs.outerwear_required)
    problems += [str(i) for i in check_composition(item_ids, checks.closet, needs)]
    excused = checks.excused.get(day.day_number, frozenset())
    fit = check_weather_fit(outfit, checks.closet, day.combined, checks.sensitivity)
    problems += [f"{v.code.value}: {v.message}" for v in fit.violations]
    by_id = {item.id: item for item in checks.closet}
    for item_id in dict.fromkeys(item_ids):
        item = by_id.get(item_id)
        if item is None or item.category is Category.ACCESSORY:
            continue
        if f"FORMALITY:{item.category.value}" in excused:
            continue
        if not formality_fits(item, day.formality_min, day.formality_max):
            problems.append(
                f"FORMALITY_OUT_OF_RANGE: item {item_id} (formality {item.formality}) doesn't "
                f"suit the day's places (range {day.formality_min} to {day.formality_max})"
            )
    return [f"day {day.day_number}: {p}" for p in problems]


def trip_problems(outfits: Sequence[tuple[int, Sequence[int]]], checks: TripChecks) -> list[str]:
    """Every problem of a whole-trip assignment of outfits to days."""
    expected = [d.day_number for d in checks.days]
    given = [day for day, _ in outfits]
    problems: list[str] = []
    if sorted(given) != expected:
        missing = sorted(set(expected) - set(given))
        extra = sorted(set(given) - set(expected))
        repeated = sorted({d for d in given if given.count(d) > 1})
        problems.append(
            f"DAYS_NOT_COVERED: give exactly one outfit for each day {expected[0]} to "
            f"{expected[-1]}; missing {missing}, unknown {extra}, repeated {repeated}"
        )
    by_day = dict(outfits)
    for day in checks.days:
        if day.day_number in by_day:
            problems += _day_problems(day, by_day[day.day_number], checks)
    categories = {item.id: item.category for item in checks.closet}
    for conflict in conflicts(outfits, categories, checks.rules):
        problems.append(
            f"REWEAR_RULE: item {conflict.item_id} is worn on days {conflict.days[0]} and "
            f"{conflict.days[1]}, but its category may {conflict.rule.label}"
        )
    bases = distinct_bases((ids for _, ids in outfits), categories)
    if bases < checks.distinct_target:
        problems.append(
            f"NOT_ENOUGH_VARIETY: {bases} different outfits (top and bottom, or dress); "
            f"at least {checks.distinct_target} are possible, so vary the bases"
        )
    return problems


def trip_validator(checks: TripChecks) -> Callable[[TripOutput], list[str]]:
    def validate(output: TripOutput) -> list[str]:
        return trip_problems([(d.day_number, d.item_ids) for d in output.days], checks)

    return validate


def swap_outfit_item(
    outfit: TripDayOutfit, original: ClosetItem, replacement: ClosetItem
) -> TripDayOutfit:
    """Replace one slot while keeping every other item in order."""
    if original.id not in outfit.item_ids:
        raise ClosetCastError(code="TRIP_PLAN_CHANGED")
    if replacement.deleted:
        raise ValidationFailedError("That item is no longer available. Choose another item.")
    if replacement.category != original.category or replacement.id in outfit.item_ids:
        raise ValidationFailedError("Choose a different item from the same category.")
    position = outfit.item_ids.index(original.id)
    return outfit.model_copy(
        update={
            "item_ids": (
                *outfit.item_ids[:position],
                replacement.id,
                *outfit.item_ids[position + 1 :],
            ),
            "explanation": f"You chose {replacement.description} for this outfit.",
            "changed_reason": "Swapped a closet item.",
        }
    )


def validate_swap(
    before: Sequence[TripDayOutfit], after: Sequence[TripDayOutfit], checks: TripChecks
) -> None:
    """Reject new rule violations without requiring the traveler to fix existing ones."""
    previous = trip_problems([(day.day_number, day.item_ids) for day in before], checks)
    revised = trip_problems([(day.day_number, day.item_ids) for day in after], checks)
    introduced = set(revised).difference(previous)
    if any(problem.startswith("REWEAR_RULE:") for problem in introduced):
        raise ValidationFailedError(
            "That item is worn too soon on another day under your packing rules."
        )
    if any("FORMALITY_OUT_OF_RANGE:" in problem for problem in introduced):
        raise ValidationFailedError("That item doesn't suit this day's dress level.")
    # The replacement is already checked for ownership. A saved outfit can still
    # contain other deleted items, and replacing one changes the list of missing IDs.
    if any(": UNKNOWN_CLOSET_ITEM:" not in problem for problem in introduced):
        raise ValidationFailedError("That item doesn't fit this day's outfit or weather.")


# --------------------------------------------------------------- refinement (BR-TR2, TR4)


def merge_changed(
    outfits: Sequence[TripDayOutfit], changed: Sequence[ChangedDay]
) -> tuple[TripDayOutfit, ...]:
    """The saved outfits with the changed days replaced; every other day stays identical
    (P7). Which reasons the page shows comes from the plan's ``last_changed_days``."""
    updates = {c.day_number: c for c in changed}
    merged = []
    for outfit in outfits:
        change = updates.get(outfit.day_number)
        if change is None:
            merged.append(outfit)
        else:
            merged.append(
                TripDayOutfit(
                    day_number=outfit.day_number,
                    item_ids=tuple(change.item_ids),
                    explanation=change.explanation,
                    changed_reason=change.reason,
                )
            )
    return tuple(merged)


def refinement_problems(
    output: TripRefinementOutput,
    saved: Sequence[TripDayOutfit],
    checks: TripChecks,
    named: frozenset[int],
) -> list[str]:
    """Checks on the merged plan, plus the day scope when the feedback names days.

    Per-day checks judge only the changed days: unchanged days stay exactly as saved
    (BR-TR2), and may hold an item deleted since or weather refreshed since, which the
    AI must not be asked to fix outside the feedback's scope. Trip-wide checks (re-wear
    rules, variety) judge the whole merged plan.
    """
    problems: list[str] = []
    days = [c.day_number for c in output.changed_days]
    unknown = sorted({d for d in days if d not in {o.day_number for o in saved}})
    repeated = sorted({d for d in days if days.count(d) > 1})
    if unknown or repeated:
        problems.append(f"CHANGED_DAYS_INVALID: unknown days {unknown}, repeated {repeated}")
        return problems
    if named:
        outside = sorted(set(days) - named)
        if outside:
            problems.append(
                f"OUT_OF_SCOPE: the feedback is about days {sorted(named)}; don't change "
                f"days {outside}"
            )
    merged = merge_changed(saved, output.changed_days)
    unchanged = {o.day_number for o in saved} - set(days)
    problems += [
        p
        for p in trip_problems([(o.day_number, o.item_ids) for o in merged], checks)
        if not any(p.startswith(f"day {n}: ") for n in unchanged)
    ]
    return problems


_WEEKDAYS = {
    "monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
}  # fmt: skip
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}  # fmt: skip
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DAY_NUMBER = re.compile(r"\bday\s*(\d{1,2})\b")
_WEEKDAY = re.compile(r"\b(" + "|".join(sorted(_WEEKDAYS, key=len, reverse=True)) + r")\b")
_MONTH_DAY = re.compile(r"\b" + _MONTH + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b")
_DAY_MONTH = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH)
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_SLASH = re.compile(r"\b(\d{1,2})/(\d{1,2})\b")


def named_days(feedback: str, days: Sequence[tuple[int, date]]) -> frozenset[int]:
    """Trip days the feedback names: "day 2", a weekday, or a date in the trip (BR-TR4)."""
    text = feedback.lower()
    found: set[int] = set()
    numbers = {n for n, _ in days}
    found |= {int(m) for m in _DAY_NUMBER.findall(text) if int(m) in numbers}
    for word in _WEEKDAY.findall(text):
        found |= {n for n, d in days if d.weekday() == _WEEKDAYS[word]}
    month_days = [(_MONTHS[m[:3]], int(d)) for m, d in _MONTH_DAY.findall(text)]
    month_days += [(_MONTHS[m[:3]], int(d)) for d, m in _DAY_MONTH.findall(text)]
    month_days += [(int(m), int(d)) for _, m, d in _ISO.findall(text)]
    month_days += [(int(m), int(d)) for m, d in _SLASH.findall(text)]
    for month, day_of_month in month_days:
        found |= {n for n, d in days if (d.month, d.day) == (month, day_of_month)}
    return frozenset(found)
