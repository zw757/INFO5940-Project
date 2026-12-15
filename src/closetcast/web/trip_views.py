"""What U4's pages show, computed in code from saved trips (FD frontend-components).

Weather figures and labels come from the saved day contexts; the AI never writes them.
Items are read with deleted ones included, so a saved trip shows them as "removed from
closet" (BR-ST3). Nothing here calls the AI or the network.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from closetcast.container import AppContainer
from closetcast.domain.bulk import BUDGETS, LUGGAGE_LABELS
from closetcast.domain.errors import FieldProblem
from closetcast.domain.models import (
    Category,
    GapSuggestion,
    ItineraryDay,
    LuggageSize,
    PlaceNorms,
    Rating,
    RewearConflict,
    RewearKind,
    RewearRule,
    RewearRules,
    TemperatureUnit,
    TripDayContext,
    TripItinerary,
    TripPlan,
)
from closetcast.domain.packing import CHECKLIST_ORDER
from closetcast.web.u3_views import ItemView, OutfitViews, WeatherView, weather_view

CATEGORY_WORDS = {
    Category.TOP: "Tops",
    Category.BOTTOM: "Bottoms",
    Category.DRESS: "Dresses",
    Category.OUTERWEAR: "Outerwear",
    Category.SHOES: "Shoes",
    Category.ACCESSORY: "Accessories",
}
REWEAR_CATEGORIES = (
    Category.TOP,
    Category.BOTTOM,
    Category.DRESS,
    Category.OUTERWEAR,
    Category.SHOES,
    Category.ACCESSORY,
)
STATUS_WORDS = {"draft": "Draft", "planning": "Planning", "ready": "Ready", "failed": "Failed"}
MISFIT_TEXT = "After the weather update, this outfit may no longer suit the day."


def day_text(day: date) -> str:
    return f"{day:%a %b} {day.day}, {day.year}"


def range_text(start: date | None, end: date | None) -> str:
    if start is None:
        return "Dates not set"
    if end is None or end == start:
        return day_text(start)
    return f"{day_text(start)} to {day_text(end)}"


def luggage_choices() -> list[tuple[str, str, str]]:
    """(value, label, budget) for the luggage radio cards."""
    return [(size.value, LUGGAGE_LABELS[size], f"{BUDGETS[size]:g} points") for size in LuggageSize]


# --------------------------------------------------------------------- review form


@dataclass
class DayRow:
    """One editable day on the review page, numbered from 1."""

    number: int
    date: str = ""
    city_1: str = ""
    city_2: str = ""
    places: str = ""
    activities: str = ""

    @property
    def travel_day(self) -> bool:
        return bool(self.city_2.strip())

    @classmethod
    def of(cls, number: int, day: ItineraryDay) -> DayRow:
        return cls(
            number=number,
            date=day.day.isoformat() if day.day else "",
            city_1=day.cities[0],
            city_2=day.cities[1] if len(day.cities) > 1 else "",
            places=", ".join(day.places),
            activities=", ".join(day.activities),
        )


def rows_of(itinerary: TripItinerary) -> list[DayRow]:
    return [DayRow.of(n, d) for n, d in enumerate(itinerary.days, start=1)]


def _split(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def rows_from_form(form: Mapping[str, Any], count: int) -> list[DayRow]:
    def value(name: str) -> str:
        sent = form.get(name)
        return sent.replace("\r\n", "\n").strip() if isinstance(sent, str) else ""

    return [
        DayRow(
            number=n,
            date=value(f"day-{n}-date"),
            city_1=value(f"day-{n}-city-1"),
            city_2=value(f"day-{n}-city-2"),
            places=value(f"day-{n}-places"),
            activities=value(f"day-{n}-activities"),
        )
        for n in range(1, count + 1)
    ]


def itinerary_from_rows(
    rows: Sequence[DayRow],
    start: date | None,
    luggage: LuggageSize,
    base: TripItinerary,
) -> tuple[TripItinerary | None, list[FieldProblem]]:
    """The reviewed itinerary, or the problems per field (``day-N-...``)."""
    problems: list[FieldProblem] = []
    days: list[ItineraryDay] = []
    for row in rows:
        cities = tuple(c for c in (row.city_1, row.city_2) if c)
        if not row.city_1:
            problems.append(FieldProblem(field=f"day-{row.number}-city-1", problem="Enter a city."))
            continue
        try:
            when = date.fromisoformat(row.date) if row.date else None
        except ValueError:
            problems.append(
                FieldProblem(field=f"day-{row.number}-date", problem="Enter a valid date.")
            )
            continue
        try:
            days.append(
                ItineraryDay(
                    day=when,
                    cities=cities,
                    places=tuple(p[:100] for p in _split(row.places)[:10]),
                    activities=tuple(a[:60] for a in _split(row.activities)[:10]),
                    travel_day=len(cities) == 2,
                )
            )
        except ValueError:
            problems.append(
                FieldProblem(field=f"day-{row.number}-city-1", problem="Check this day's cities.")
            )
    if problems:
        return None, problems
    itinerary = base.model_copy(
        update={
            "days": tuple(days),
            "start_date": start,
            "luggage": luggage,
            "start_date_found": base.start_date_found and start == base.start_date,
        }
    )
    return itinerary, []


# --------------------------------------------------------------------- re-wear rules


@dataclass(frozen=True)
class RuleRow:
    category: str
    label: str
    kind: str
    days: int


def rule_rows(rules: RewearRules) -> list[RuleRow]:
    rows = []
    for category in REWEAR_CATEGORIES:
        rule = rules.rule(category)
        rows.append(
            RuleRow(category.value, CATEGORY_WORDS[category], rule.kind.value, rule.days or 2)
        )
    return rows


def rules_from_form(form: Mapping[str, Any]) -> tuple[RewearRules | None, list[FieldProblem]]:
    values: dict[str, RewearRule] = {}
    problems: list[FieldProblem] = []
    for category in REWEAR_CATEGORIES:
        name = category.value
        kind_raw = form.get(f"rewear-{name}-kind")
        days_raw = form.get(f"rewear-{name}-days")
        try:
            kind = RewearKind(kind_raw if isinstance(kind_raw, str) else "")
            days = None
            if kind is RewearKind.AFTER_DAYS:
                days = int(days_raw) if isinstance(days_raw, str) else 0
                if not 1 <= days <= 7:
                    raise ValueError
            values[name] = RewearRule(kind=kind, days=days)
        except ValueError:
            problems.append(
                FieldProblem(field=f"rewear-{name}", problem="Choose a rule; days are 1 to 7.")
            )
    if problems:
        return None, problems
    return RewearRules.model_validate(values), []


# --------------------------------------------------------------------- the plan


@dataclass(frozen=True)
class PlaceView:
    venue: str | None
    label: str
    recommendation: str

    @classmethod
    def of(cls, norms: PlaceNorms) -> PlaceView:
        return cls(norms.venue, norms.label, norms.recommendation)


@dataclass(frozen=True)
class DayWeatherRow:
    """One compact weather line on a day card: short city name and its source tag."""

    city: str
    weather: WeatherView
    source: str


@dataclass(frozen=True)
class DayView:
    number: int
    date_text: str
    route: str
    travel_day: bool
    weather: list[DayWeatherRow]
    labels: list[str]  # notes other than the per-city weather source (stale places, conflicts)
    places: list[PlaceView]
    activities: list[str]
    items: list[ItemView]
    item_ids: list[int]
    explanation: str
    changed_reason: str | None
    uncovered: list[str]
    misfit: bool
    rating: Rating | None


@dataclass(frozen=True)
class ChecklistLine:
    item: ItemView
    bulk: str


@dataclass(frozen=True)
class ChecklistGroup:
    label: str
    key: str
    lines: list[ChecklistLine]


@dataclass(frozen=True)
class MatrixView:
    days: list[int]
    rows: list[tuple[ItemView, list[bool], str]]  # item, worn per day, text summary


@dataclass(frozen=True)
class OverflowView:
    message: str
    items_over: list[ItemView]


@dataclass
class PlanView:
    days: list[DayView]
    groups: list[ChecklistGroup]
    travel_group: list[ChecklistLine]
    packed_text: str
    distinct_text: str
    over_budget: OverflowView | None
    matrix: MatrixView
    gaps: list[GapSuggestion]
    weather_as_of: str
    changed: list[tuple[int, str]]
    notes: list[str]
    removed_items: bool = False
    conflicts: list[str] = field(default_factory=list)


def _uncovered(plan: TripPlan, number: int) -> list[str]:
    prefix = f"day {number}: "
    return [u.removeprefix(prefix) for u in plan.capsule.uncovered if u.startswith(prefix)]


def _day_view(
    day: TripDayContext,
    plan: TripPlan,
    views: OutfitViews,
    container: AppContainer,
    unit: TemperatureUnit,
    today: date,
    misfits: frozenset[int],
) -> DayView:
    outfit = next(o for o in plan.outfits if o.day_number == day.day_number)
    # The first labels are the per-city weather sources (BR-F8), "<typed city>: label" on
    # two-city days (city text has no colon); each becomes a tag on its weather line.
    count = len(day.weather)
    sources = [label.partition(": ")[2] if count == 2 else label for label in day.labels[:count]]
    weather = [
        DayWeatherRow(loc.name, weather_view(w, loc, (), unit, today), source)
        for w, loc, source in zip(day.weather, day.locations, sources, strict=True)
    ]
    return DayView(
        number=day.day_number,
        date_text=day_text(day.day),
        route=" → ".join(loc.name for loc in day.locations),
        travel_day=day.travel_day,
        weather=weather,
        labels=list(day.labels[count:]),
        places=[PlaceView.of(n) for n in day.place_norms],
        activities=list(day.activities),
        items=[views.item(i) for i in outfit.item_ids],
        item_ids=list(outfit.item_ids),
        explanation=outfit.explanation,
        changed_reason=outfit.changed_reason if day.day_number in plan.last_changed_days else None,
        uncovered=_uncovered(plan, day.day_number),
        misfit=day.day_number in misfits,
        rating=container.profile.rating_for(outfit.item_ids),
    )


def _and_list(numbers: Sequence[int]) -> str:
    words = [str(n) for n in numbers]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def conflict_lines(found: Iterable[RewearConflict], describe: Callable[[int], str]) -> list[str]:
    """One line per item and rule, naming every day involved (Step 24 browser check).

    The domain reports each pair of wears; an item worn on four days would otherwise get
    three notices.
    """
    grouped: dict[tuple[int, str], set[int]] = {}
    for conflict in found:
        grouped.setdefault((conflict.item_id, conflict.rule.label), set()).update(conflict.days)
    return [
        f"{describe(item_id)}: days {_and_list(sorted(days))} (rule: {label})"
        for (item_id, label), days in grouped.items()
    ]


def plan_view(
    container: AppContainer, plan: TripPlan, misfits: frozenset[int] = frozenset()
) -> PlanView:
    views = OutfitViews(container)
    unit = container.profile.get().unit
    today = container.clock.today()
    days = [_day_view(d, plan, views, container, unit, today, misfits) for d in plan.days]
    packing = plan.packing
    by_category: dict[Category, list[ChecklistLine]] = {}
    travel: list[ChecklistLine] = []
    for entry in packing.checklist:
        line = ChecklistLine(views.item(entry.item_id), f"{entry.bulk:g}")
        if entry.wear_on_travel_day:
            travel.append(line)
        else:
            by_category.setdefault(entry.category, []).append(line)
    groups = [
        ChecklistGroup(CATEGORY_WORDS[c], c.value, by_category[c])
        for c in CHECKLIST_ORDER
        if c in by_category
    ]
    numbers = [d.day_number for d in plan.days]
    matrix_rows = []
    for row in packing.matrix:
        item = views.item(row.item_id)
        worn = [n in row.days for n in numbers]
        summary = f"{item.description}: day{'s' if len(row.days) > 1 else ''} " + ", ".join(
            str(n) for n in row.days
        )
        matrix_rows.append((item, worn, summary))
    over = None
    if packing.overflow is not None:
        over = OverflowView(
            message=packing.overflow.message,
            items_over=[views.item(i) for i in packing.overflow.items_over],
        )
    changed = [(d.number, d.changed_reason) for d in days if d.changed_reason is not None]
    conflicts = conflict_lines(
        packing.rewear_conflicts, lambda item_id: views.item(item_id).description
    )
    return PlanView(
        days=days,
        groups=groups,
        travel_group=travel,
        packed_text=f"{packing.bulk_packed:g} of {packing.budget:g} points",
        distinct_text=f"{packing.distinct_outfits} different outfit"
        + ("" if packing.distinct_outfits == 1 else "s"),
        over_budget=over,
        matrix=MatrixView(numbers, matrix_rows),
        gaps=list(plan.gaps),
        weather_as_of=f"{plan.weather_as_of.astimezone():%b} {plan.weather_as_of.astimezone().day}",
        changed=changed,
        notes=list(plan.notes),
        removed_items=any(i.removed for d in days for i in d.items),
        conflicts=conflicts,
    )
