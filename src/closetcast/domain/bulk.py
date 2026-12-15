"""Bulk scores, luggage budgets and travel-day items (U4 BR-BK1 to BR-BK3). Pure."""

from __future__ import annotations

from collections.abc import Iterable

from closetcast.domain.models import Category, ClosetItem, LuggageSize

BUDGETS: dict[LuggageSize, float] = {
    LuggageSize.PERSONAL_ITEM: 12.0,
    LuggageSize.CARRY_ON: 24.0,
    LuggageSize.CHECKED: 48.0,
}
LUGGAGE_LABELS: dict[LuggageSize, str] = {
    LuggageSize.PERSONAL_ITEM: "Personal item",
    LuggageSize.CARRY_ON: "Carry-on",
    LuggageSize.CHECKED: "Checked bag",
}
_SMALL_BOTTOM_WORDS = ("short", "skirt")


def bulk(item: ClosetItem) -> float:
    """BR-BK1, from category, subcategory and warmth only."""
    category = item.category
    if category is Category.TOP:
        return 2.0 if item.warmth >= 4 else 1.0
    if category is Category.BOTTOM:
        name = (item.subcategory or "").lower()
        return 1.0 if any(word in name for word in _SMALL_BOTTOM_WORDS) else 2.0
    if category is Category.DRESS:
        return 2.0
    if category is Category.OUTERWEAR:
        if item.warmth <= 2:
            return 2.0
        return 3.0 if item.warmth == 3 else 5.0
    if category is Category.SHOES:
        return 3.0
    return 0.5


def _bulkiest(items: Iterable[ClosetItem], category: Category) -> int | None:
    found = [item for item in items if item.category is category]
    if not found:
        return None
    return min(found, key=lambda item: (-bulk(item), item.id)).id


def travel_day_items(items: Iterable[ClosetItem]) -> frozenset[int]:
    """BR-BK3: the bulkiest outerwear and the bulkiest shoes; ties go to the lower ID."""
    packed = list(items)
    chosen = (_bulkiest(packed, Category.OUTERWEAR), _bulkiest(packed, Category.SHOES))
    return frozenset(i for i in chosen if i is not None)


def packed_bulk(items: Iterable[ClosetItem]) -> float:
    """Bulk that counts toward the budget: everything but the travel-day items."""
    packed = list(items)
    worn = travel_day_items(packed)
    return sum(bulk(item) for item in packed if item.id not in worn)


def next_size_that_fits(luggage: LuggageSize, bulk_needed: float) -> LuggageSize | None:
    """BR-OV2 (a): the smallest larger luggage whose budget fits, if any."""
    sizes = list(LuggageSize)
    for size in sizes[sizes.index(luggage) + 1 :]:
        if BUDGETS[size] >= bulk_needed:
            return size
    return None
