"""Packing: checklist, outfit matrix, bulk and overflow (U4 BR-PK1 to PK4, BR-OV1, OV2).

Plain code, deterministic (P3, P5, P6). It reads the planned outfits, never the capsule:
the checklist is exactly what the days use. When the packed bulk is over the luggage
budget, every day keeps its outfit and the overflow explains why and what would help.
The re-wear suggestion re-runs the capsule search through ``capsule_bulk``, so this
module doesn't depend on how the capsule was built.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from closetcast.domain.bulk import (
    BUDGETS,
    LUGGAGE_LABELS,
    bulk,
    next_size_that_fits,
    packed_bulk,
    travel_day_items,
)
from closetcast.domain.models import (
    Category,
    ChecklistItem,
    ClosetItem,
    LuggageSize,
    MatrixRow,
    OverflowExplanation,
    PackingResult,
    RewearRules,
    TripDayOutfit,
)
from closetcast.domain.rewear import conflicts, loosen, with_rule
from closetcast.domain.trip_checks import distinct_bases

CHECKLIST_ORDER = (
    Category.TOP,
    Category.BOTTOM,
    Category.DRESS,
    Category.OUTERWEAR,
    Category.SHOES,
    Category.ACCESSORY,
)
LOOSEN_ORDER = (
    Category.TOP,
    Category.BOTTOM,
    Category.DRESS,
    Category.OUTERWEAR,
    Category.SHOES,
)
_PLURAL = {
    Category.TOP: "tops",
    Category.BOTTOM: "bottoms",
    Category.DRESS: "dresses",
    Category.OUTERWEAR: "outerwear",
    Category.SHOES: "shoes",
}

CapsuleBulk = Callable[[RewearRules], float]


def _items_over(packed: Sequence[ClosetItem], worn: frozenset[int], over_by: float) -> list[int]:
    """The bulkiest packed items whose bulk together covers the excess (BR-OV1)."""
    ranked = sorted((i for i in packed if i.id not in worn), key=lambda i: (-bulk(i), i.id))
    chosen: list[int] = []
    total = 0.0
    for item in ranked:
        if total >= over_by:
            break
        chosen.append(item.id)
        total += bulk(item)
    return sorted(chosen)


def best_rule_change(rules: RewearRules, capsule_bulk: CapsuleBulk) -> tuple[str, float] | None:
    """The one-step loosening that saves the most bulk, and the bulk saved (BR-OV2 b).

    The saving compares the capsule search under the current rules with the same search
    under the looser rule, so it is the rule's own effect. Comparing the planned outfits
    with the search would also credit the rule with lighter items the search picks under
    the current rules (found in Emma Dai's browser check, 2026-12-15).
    Tried per category in a fixed order; ties keep the earlier category.
    """
    baseline = capsule_bulk(rules)
    best: tuple[str, float] | None = None
    for category in LOOSEN_ORDER:
        looser = loosen(rules.rule(category))
        if looser is None:
            continue
        saved = baseline - capsule_bulk(with_rule(rules, category, looser))
        if saved > 0 and (best is None or saved > best[1]):
            best = (f"Let {_PLURAL[category]} {looser.label}", saved)
    return best


def overflow_message(
    luggage: LuggageSize, next_size: LuggageSize | None, rule_change: str | None
) -> str:
    """BR-OV1, BR-OV2 in words. Bulk scores are estimates, so they are never shown."""
    parts = [
        f"This may not fit your {LUGGAGE_LABELS[luggage].lower()}.",
        "Every day still has its outfit.",
    ]
    if next_size is not None:
        parts.append(f"A {LUGGAGE_LABELS[next_size].lower()} should fit.")
    if rule_change is not None:
        parts.append(f"{rule_change} to free up space.")
    return " ".join(parts)


def overflow(
    packed: Sequence[ClosetItem],
    luggage: LuggageSize,
    rules: RewearRules,
    capsule_bulk: CapsuleBulk | None = None,
) -> OverflowExplanation | None:
    """None when the packed bulk fits; otherwise what is over and what would help."""
    budget = BUDGETS[luggage]
    packed_now = packed_bulk(packed)
    if packed_now <= budget:
        return None
    over_by = packed_now - budget
    next_size = next_size_that_fits(luggage, packed_now)
    change = best_rule_change(rules, capsule_bulk) if capsule_bulk else None
    rule_change = change[0] if change else None
    return OverflowExplanation(
        over_by=over_by,
        items_over=tuple(_items_over(packed, travel_day_items(packed), over_by)),
        next_size=next_size,
        best_rule_change=rule_change,
        message=overflow_message(luggage, next_size, rule_change),
    )


def pack(
    outfits: Sequence[TripDayOutfit],
    items: Sequence[ClosetItem],
    luggage: LuggageSize,
    rules: RewearRules,
    capsule_bulk: CapsuleBulk | None = None,
) -> PackingResult:
    """The packing result for planned ``outfits`` (BR-PK1 to PK4, BR-OV1, OV2).

    ``items`` is the closet; IDs the outfits use that aren't in it are left out (the
    validator has rejected them before this runs).
    """
    by_id = {i.id: i for i in items}
    worn_on: dict[int, list[int]] = {}
    for outfit in outfits:
        for item_id in outfit.item_ids:
            if item_id in by_id:
                days = worn_on.setdefault(item_id, [])
                if outfit.day_number not in days:
                    days.append(outfit.day_number)
    packed = [by_id[i] for i in worn_on]
    worn = travel_day_items(packed)
    order = {c: n for n, c in enumerate(CHECKLIST_ORDER)}
    packed.sort(key=lambda i: (order[i.category], i.id))
    categories = {i.id: i.category for i in packed}
    day_outfits = [(o.day_number, [i for i in o.item_ids if i in by_id]) for o in outfits]
    return PackingResult(
        luggage=luggage,
        budget=BUDGETS[luggage],
        checklist=tuple(
            ChecklistItem(
                item_id=i.id,
                category=i.category,
                description=i.description[:200],
                bulk=bulk(i),
                wear_on_travel_day=i.id in worn,
            )
            for i in packed
        ),
        matrix=tuple(MatrixRow(item_id=i.id, days=tuple(sorted(worn_on[i.id]))) for i in packed),
        bulk_packed=packed_bulk(packed),
        overflow=overflow(packed, luggage, rules, capsule_bulk),
        distinct_outfits=distinct_bases([ids for _, ids in day_outfits], categories),
        rewear_conflicts=tuple(conflicts(day_outfits, categories, rules)),
    )
