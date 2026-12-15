"""Example tests for the trip validator and refinement scope (U4 BR-TP3, BR-TR3 to TR5).

Hostile AI output (unknown IDs, items outside the capsule, missing or repeated days,
changes outside the named days) is rejected with a reason the corrective retry can use.
"""

from __future__ import annotations

from datetime import date

from closetcast.domain.capsule import excused_for
from closetcast.domain.models import (
    Category,
    ClosetItem,
    RewearRules,
    TemperatureSensitivity,
    TripDayOutfit,
    TripRefinementOutput,
)
from closetcast.domain.trip_checks import (
    TripChecks,
    named_days,
    refinement_problems,
    trip_problems,
)
from tests.strategies.u4 import trip_day

START = date(2027, 3, 15)


def item(
    item_id: int, category: Category, rain: bool = False, formality: int = 3, warmth: int = 2
) -> ClosetItem:
    return ClosetItem(
        id=item_id, category=category, warmth=warmth, rain_suitable=rain, formality=formality
    )


CLOSET = [
    item(1, Category.TOP),
    item(2, Category.TOP),
    item(3, Category.BOTTOM),
    item(4, Category.SHOES),
    item(5, Category.OUTERWEAR, rain=True),
    item(6, Category.TOP),  # owned, outside the capsule
    item(7, Category.TOP).model_copy(update={"deleted": True}),
]
DAYS = [trip_day(1, 15, 22, 0, START), trip_day(2, 15, 22, 80, START)]
SAVED = (
    TripDayOutfit(day_number=1, item_ids=(1, 3, 4), explanation="Mild day."),
    TripDayOutfit(day_number=2, item_ids=(2, 3, 4, 5), explanation="Rain."),
)


def planning(**changes: object) -> TripChecks:
    values: dict[str, object] = {
        "days": DAYS,
        "closet": CLOSET,
        "allowed": frozenset({1, 2, 3, 4, 5}),
        "rules": RewearRules(),
        "sensitivity": TemperatureSensitivity.NORMAL,
        "distinct_target": 2,
    }
    values.update(changes)
    return TripChecks(**values)  # type: ignore[arg-type]


def refining() -> TripChecks:
    owned = frozenset(i.id for i in CLOSET if not i.deleted)
    return planning(allowed=owned, allowed_code="NOT_OWNED", distinct_target=0)


def refinement(*days: tuple[int, tuple[int, ...]]) -> TripRefinementOutput:
    return TripRefinementOutput.model_validate(
        {
            "changed_days": [
                {"day_number": n, "item_ids": list(ids), "explanation": "New.", "reason": "Asked"}
                for n, ids in days
            ]
        }
    )


def test_hostile_ids_are_rejected() -> None:
    problems = trip_problems([(1, [1, 3, 4, 999]), (2, [6, 3, 4, 5])], planning())
    text = "\n".join(problems)
    assert "day 1: UNKNOWN_CLOSET_ITEM" in text
    assert "day 2: NOT_IN_CAPSULE: items not allowed for this trip: [6]" in text


def test_deleted_items_are_rejected() -> None:
    problems = trip_problems([(1, [7, 3, 4]), (2, [2, 3, 4, 5])], planning())
    assert any(p.startswith("day 1:") and "7" in p for p in problems)


def test_missing_and_repeated_days_are_rejected() -> None:
    problems = trip_problems([(1, [1, 3, 4]), (1, [2, 3, 4])], planning())
    assert problems[0] == (
        "DAYS_NOT_COVERED: give exactly one outfit for each day 1 to 2; "
        "missing [2], unknown [], repeated [1]"
    )


def test_a_weather_need_the_closet_cannot_meet_is_not_a_violation() -> None:
    """No rain layer owned: U1 reports an unmet need, so no retry asks for one."""
    closet = [i for i in CLOSET if i.id != 5] + [item(8, Category.OUTERWEAR)]
    assert excused_for(DAYS, closet) == {}
    checks = planning(closet=closet, allowed=frozenset({1, 2, 3, 4, 8}))
    assert trip_problems([(1, [1, 3, 4]), (2, [2, 3, 4, 8])], checks) == []


def test_an_owned_rain_layer_is_required() -> None:
    problems = trip_problems([(1, [1, 3, 4]), (2, [2, 3, 4])], planning())
    assert problems == [
        "day 2: MISSING_RAIN_LAYER: The day needs rain layer; suitable closet items: [5]"
    ]


def test_formality_excuse_is_per_category() -> None:
    office = trip_day(1, 15, 22, 0, START).model_copy(update={"formality_min": 5})
    closet = [item(1, Category.TOP, formality=1), item(3, Category.BOTTOM, formality=1)]
    closet += [item(4, Category.SHOES, formality=5)]
    excused = excused_for([office], closet)
    assert excused == {1: frozenset({"FORMALITY:top", "FORMALITY:bottom", "FORMALITY:dress"})}
    checks = planning(days=[office], closet=closet, allowed=frozenset({1, 3, 4}), distinct_target=1)
    assert trip_problems([(1, [1, 3, 4])], checks)  # strict: formality too low
    lenient = planning(
        days=[office],
        closet=closet,
        allowed=frozenset({1, 3, 4}),
        distinct_target=1,
        excused=excused,
    )
    assert trip_problems([(1, [1, 3, 4])], lenient) == []


def test_refinement_may_use_any_owned_item() -> None:
    problems = refinement_problems(refinement((1, (6, 3, 4))), SAVED, refining(), frozenset({1}))
    assert problems == []


def test_refinement_outside_the_named_days_is_rejected() -> None:
    output = refinement((1, (6, 3, 4)), (2, (1, 3, 4, 5)))
    problems = refinement_problems(output, SAVED, refining(), frozenset({1}))
    assert problems == ["OUT_OF_SCOPE: the feedback is about days [1]; don't change days [2]"]


def test_refinement_without_named_days_may_change_any_day() -> None:
    output = refinement((1, (6, 3, 4)), (2, (1, 3, 4, 5)))
    assert refinement_problems(output, SAVED, refining(), frozenset()) == []


def test_refinement_with_unknown_or_repeated_days_is_rejected() -> None:
    for output in (refinement((3, (1, 3, 4))), refinement((1, (1, 3, 4)), (1, (2, 3, 4)))):
        problems = refinement_problems(output, SAVED, refining(), frozenset())
        assert len(problems) == 1 and problems[0].startswith("CHANGED_DAYS_INVALID")


def test_refined_plan_is_checked_as_a_whole() -> None:
    """A change that breaks a re-wear rule with an unchanged day is caught (US-8.3)."""
    output = refinement((2, (1, 3, 4, 5)))  # top 1 again on day 2
    problems = refinement_problems(output, SAVED, refining(), frozenset({2}))
    assert problems == [
        "REWEAR_RULE: item 1 is worn on days 1 and 2, but its category may repeat after 2 days"
    ]


def test_refinement_judges_only_the_changed_days() -> None:
    """An unchanged day holding an item deleted since saving is not the AI's to fix
    (BR-TR2): only the changed day's own problems count."""
    saved = (SAVED[0].model_copy(update={"item_ids": (7, 3, 4)}), SAVED[1])
    assert refinement_problems(refinement((2, (6, 3, 4, 5))), saved, refining(), frozenset()) == []
    bad = refinement_problems(refinement((2, (6, 3, 4))), saved, refining(), frozenset())
    assert bad and all(p.startswith("day 2: ") for p in bad)  # no rain layer on day 2


def test_named_days_for_the_refinement_page() -> None:
    days = [(1, START), (2, date(2027, 3, 16))]
    assert named_days("Make Tuesday warmer", days) == {2}
