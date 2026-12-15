"""Capsule selection: the smallest set of owned items that covers a trip (U4 BR-CA1 to BR-CA8).

Plain code, no AI, deterministic (P3). U4 NFR design section 3:

1. Slots per day: a base (top and bottom, or a dress), shoes, and outerwear when the
   day's combined weather needs it (a rain-suitable layer covers rain too). Accessories
   are never required.
2. Needs nothing owned can meet are relaxed and reported as ``uncovered`` (BR-CA8): the
   formality range first, then the slot itself.
3. Candidates: per category, the 10 best-ranked items that fit at least one day.
4. The variety target: the most different bases the candidates allow, up to one per day
   (FQ2 = C). If even the whole candidate pool can't meet the re-wear rules, the rules
   are relaxed to "repeat freely" and ``rules_relaxed`` is set.
5. Search by total size, smallest first. Within a size, splits across categories in a
   fixed order, then combinations in rank order. Cheap checks run first, then a
   backtracking assignment over days in date order. Among feasible sets of the first
   feasible size: lowest bulk, then best ranks, then lowest IDs (BR-CA6). Sets with more
   bulk than the best found so far are skipped without checking.
6. Every checked set counts toward ``limit`` (200,000). At the limit, the best feasible
   set so far is kept, or the whole candidate pool, which is always feasible.
"""

from __future__ import annotations

import itertools
import logging
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace

from closetcast.domain.bulk import packed_bulk
from closetcast.domain.models import (
    Capsule,
    Category,
    ClosetItem,
    RewearKind,
    RewearRules,
    TripDayContext,
    WeatherNeeds,
)
from closetcast.domain.rewear import ALL_FREE, can_rewear, max_wears
from closetcast.domain.trip_checks import formality_fits

logger = logging.getLogger(__name__)

CANDIDATES_PER_CATEGORY = 10
DEFAULT_LIMIT = 200_000
NODE_LIMIT = 5_000  # backtracking steps in one feasibility check
# Backtracking steps in one whole selection. A set that looks possible but is not (the
# cheap bounds can't see every clash of re-wear gaps) costs a full check, so many of them
# could take seconds; past this budget the best set found so far is used, or every
# candidate. Either way the plan stays valid: the AI's answer is still validated.
TOTAL_NODE_LIMIT = 300_000
SLOT_CATEGORIES = (
    Category.TOP,
    Category.BOTTOM,
    Category.DRESS,
    Category.SHOES,
    Category.OUTERWEAR,
)


@dataclass(frozen=True)
class DaySlots:
    """What one day requires of the capsule. Ranges of None mean no limit."""

    day_number: int
    needs: WeatherNeeds
    formality_min: int | None = None
    formality_max: int | None = None
    need_base: bool = True
    need_shoes: bool = True
    need_outerwear: bool = False
    relax_base_formality: bool = False
    relax_shoes_formality: bool = False

    @classmethod
    def from_context(cls, day: TripDayContext) -> DaySlots:
        return cls(
            day_number=day.day_number,
            needs=day.needs,
            formality_min=day.formality_min,
            formality_max=day.formality_max,
            need_outerwear=day.needs.outerwear_required,
        )


def _in_range(item: ClosetItem, day: DaySlots, relaxed: bool) -> bool:
    return relaxed or formality_fits(item, day.formality_min, day.formality_max)


def outerwear_fits(item: ClosetItem, day: DaySlots) -> bool:
    """U1 BR-W8: outerwear, rain-suitable when rain needs it, light when the day is hot."""
    needs = day.needs
    if item.category is not Category.OUTERWEAR:
        return False
    if needs.rain_layer_required and not item.rain_suitable:
        return False
    if needs.light_layer_only and not item.is_light_layer:
        return False
    return formality_fits(item, day.formality_min, day.formality_max)


def fits_slot(item: ClosetItem, day: DaySlots) -> bool:
    """Can ``item`` fill its category's slot on ``day``?"""
    category = item.category
    if category is Category.OUTERWEAR:
        return day.need_outerwear and outerwear_fits(item, day)
    if category is Category.SHOES:
        return day.need_shoes and _in_range(item, day, day.relax_shoes_formality)
    if category in (Category.TOP, Category.BOTTOM, Category.DRESS):
        return day.need_base and _in_range(item, day, day.relax_base_formality)
    return False


# ------------------------------------------------------------------------- relaxation


@dataclass(frozen=True)
class _Owned:
    tops: bool
    bottoms: bool
    dresses: bool
    shoes: bool

    @classmethod
    def of(cls, items: Iterable[ClosetItem]) -> _Owned:
        kinds = {item.category for item in items}
        return cls(
            Category.TOP in kinds,
            Category.BOTTOM in kinds,
            Category.DRESS in kinds,
            Category.SHOES in kinds,
        )


def _base_coverable(day: DaySlots, items: Sequence[ClosetItem], owned: _Owned) -> bool:
    def any_fit(category: Category) -> bool:
        return any(i.category is category and fits_slot(i, day) for i in items)

    if any_fit(Category.DRESS):
        return True
    top_ok = any_fit(Category.TOP) if owned.tops else True
    body_ok = any_fit(Category.BOTTOM) if owned.bottoms else owned.tops
    return top_ok and body_ok and (owned.tops or owned.bottoms)


def _weather_word(needs: WeatherNeeds) -> str:
    if needs.rain_layer_required:
        return "light rain layer" if needs.light_layer_only else "rain layer"
    return "light layer" if needs.light_layer_only else "outerwear"


def relax(
    days: Sequence[DaySlots], items: Sequence[ClosetItem]
) -> tuple[list[DaySlots], list[str]]:
    """BR-CA8: turn off what the closet can't meet, and say so per day."""
    owned = _Owned.of(items)
    relaxed: list[DaySlots] = []
    uncovered: list[str] = []
    for day in days:
        n = day.day_number
        day = replace(
            day,
            need_base=owned.tops or owned.bottoms or owned.dresses,
            need_shoes=owned.shoes,
        )
        if day.need_outerwear and not any(outerwear_fits(i, day) for i in items):
            # BR-CA8: the closest owned outerwear (any layer for rain), else none.
            word = _weather_word(day.needs)
            any_layer = replace(
                day,
                needs=day.needs.model_copy(
                    update={"rain_layer_required": False, "light_layer_only": False}
                ),
            )
            any_formality = replace(any_layer, formality_min=None, formality_max=None)
            if any(outerwear_fits(i, any_layer) for i in items):
                day = any_layer
            elif any(outerwear_fits(i, any_formality) for i in items):
                day = any_formality
            else:
                day = replace(day, need_outerwear=False)
            uncovered.append(f"day {n}: {word}")
        if day.need_base and not _base_coverable(day, items, owned):
            day = replace(day, relax_base_formality=True)
            uncovered.append(f"day {n}: clothes at the places' dress level")
        if day.need_shoes and not any(
            i.category is Category.SHOES and fits_slot(i, day) for i in items
        ):
            day = replace(day, relax_shoes_formality=True)
            uncovered.append(f"day {n}: shoes at the places' dress level")
        relaxed.append(day)
    return relaxed, uncovered


def formality_excuse(category: Category) -> str:
    return f"FORMALITY:{category.value}"


def excuses(before: DaySlots, after: DaySlots) -> frozenset[str]:
    """Formality checks one day must not be held to, because nothing owned meets them.

    Exactly the formality ranges ``relax`` turned off for the day (BR-CA8). Weather needs
    need no excuse: U1's ``check_weather_fit`` already reports a need no closet item can
    meet as an unmet need, not a violation.
    """
    found: set[str] = set()
    if (before.formality_min, before.formality_max) != (after.formality_min, after.formality_max):
        found.add(formality_excuse(Category.OUTERWEAR))
    if after.relax_base_formality:
        found |= {formality_excuse(c) for c in (Category.TOP, Category.BOTTOM, Category.DRESS)}
    if after.relax_shoes_formality:
        found.add(formality_excuse(Category.SHOES))
    return frozenset(found)


def excused_for(
    day_contexts: Sequence[TripDayContext], items: Sequence[ClosetItem]
) -> dict[int, frozenset[str]]:
    """Per day, what the closet can't meet (for the trip validator, BR-TP3 with BR-CA8)."""
    before = [DaySlots.from_context(d) for d in day_contexts]
    after, _ = relax(before, [i for i in items if not i.deleted])
    found = {b.day_number: excuses(b, a) for b, a in zip(before, after, strict=True)}
    return {n: codes for n, codes in found.items() if codes}


def candidates(
    days: Sequence[DaySlots], items: Sequence[ClosetItem], per_category: int
) -> dict[Category, list[ClosetItem]]:
    """Per slot category, the best-ranked items that fit at least one day (rank order kept)."""
    found: dict[Category, list[ClosetItem]] = {c: [] for c in SLOT_CATEGORIES}
    for item in items:
        pool = found.get(item.category)
        if pool is None or len(pool) >= per_category:
            continue
        if any(fits_slot(item, day) for day in days):
            pool.append(item)
    return found


# ---------------------------------------------------------------------- feasibility


def enough(
    counts: Mapping[Category, int],
    days: Sequence[DaySlots],
    rules: RewearRules,
    owned: _Owned,
    target: int = 0,
) -> bool:
    """A cheap upper bound: can ``counts`` items per category cover every slot at all,
    with at least ``target`` different bases?

    Each item can be worn at most ``max_wears`` times under its category's rule, so a
    category's slots need at least that much capacity. Tops and bottoms pair up, and a
    dress covers a day on its own. Different separates bases are at most the pairs that
    exist and at most the wears either side allows; different dress bases are at most
    the dresses.
    """

    def capacity(category: Category, slot_days: list[int]) -> int:
        return counts.get(category, 0) * max_wears(rules.rule(category), slot_days)

    base_days = [d.day_number for d in days if d.need_base]
    if base_days:
        unlimited = len(base_days)
        tops = capacity(Category.TOP, base_days) if owned.tops else unlimited
        bottoms = capacity(Category.BOTTOM, base_days) if owned.bottoms else unlimited
        separates = min(tops, bottoms) if (owned.tops or owned.bottoms) else 0
        dresses = capacity(Category.DRESS, base_days)
        if separates + dresses < len(base_days):
            return False
        pairs = (counts.get(Category.TOP, 0) if owned.tops else 1) * (
            counts.get(Category.BOTTOM, 0) if owned.bottoms else 1
        )
        distinct_separates = min(pairs, separates) if (owned.tops or owned.bottoms) else 0
        if distinct_separates + min(counts.get(Category.DRESS, 0), dresses) < target:
            return False
    elif target > 0:
        return False
    for category, needed in (
        (Category.SHOES, [d.day_number for d in days if d.need_shoes]),
        (Category.OUTERWEAR, [d.day_number for d in days if d.need_outerwear]),
    ):
        if needed and capacity(category, needed) < len(needed):
            return False
    return True


@dataclass
class _Budget:
    nodes: int = 0

    @property
    def spent(self) -> bool:
        return self.nodes > TOTAL_NODE_LIMIT


def _day_options(
    day: DaySlots, chosen: Sequence[ClosetItem], owned: _Owned
) -> tuple[list[tuple[int, ...]], list[int | None], list[int | None]] | None:
    """(bases, shoes, outerwear) the day can use from ``chosen``; None if a slot is empty."""
    fit: dict[Category, list[int]] = {c: [] for c in SLOT_CATEGORIES}
    for item in chosen:
        if item.category in fit and fits_slot(item, day):
            fit[item.category].append(item.id)
    return _slot_options(day, fit, owned)


def _slot_options(
    day: DaySlots, fit: Mapping[Category, Sequence[int]], owned: _Owned
) -> tuple[list[tuple[int, ...]], list[int | None], list[int | None]] | None:
    bases: list[tuple[int, ...]] = []
    if day.need_base:
        bases = [(i,) for i in fit[Category.DRESS]]
        tops: list[int | None] = list(fit[Category.TOP]) if owned.tops else [None]
        bottoms: list[int | None] = list(fit[Category.BOTTOM]) if owned.bottoms else [None]
        for top, bottom in itertools.product(tops, bottoms):
            base = tuple(i for i in (top, bottom) if i is not None)
            if base:
                bases.append(base)
        if not bases:
            return None
    else:
        bases = [()]
    shoes: list[int | None] = [None]
    if day.need_shoes:
        shoes = list(fit[Category.SHOES])
        if not shoes:
            return None
    outer: list[int | None] = [None]
    if day.need_outerwear:
        outer = list(fit[Category.OUTERWEAR])
        if not outer:
            return None
    return bases, shoes, outer


_Options = list[tuple[int, list[tuple[int, ...]], list[int | None], list[int | None]]]


def _search(
    options: _Options,
    category: Mapping[int, Category],
    rules: RewearRules,
    target: int,
    total: _Budget,
) -> bool | None:
    """Backtracking over the days' options: True, False, or None when the step limit
    stopped it before an answer."""
    if target > len({b for _, bases, _, _ in options for b in bases if b}):
        return False
    base_days_after = [0] * (len(options) + 1)
    for i in range(len(options) - 1, -1, -1):
        base_days_after[i] = base_days_after[i + 1] + (1 if options[i][1] != [()] else 0)
    local = _Budget()
    last: dict[int, int] = {}
    used: set[tuple[int, ...]] = set()

    def wearable(item_id: int | None, day: int) -> bool:
        if item_id is None or item_id not in last:
            return True
        return can_rewear(rules.rule(category[item_id]), last[item_id], day)

    def go(index: int) -> bool:
        if len(used) + base_days_after[index] < target:
            return False
        if index == len(options):
            return True
        local.nodes += 1
        total.nodes += 1
        if local.nodes > NODE_LIMIT or total.spent:
            return False
        day, bases, shoes, outer = options[index]
        ordered = sorted(bases, key=lambda b: (b in used, b))  # new bases first
        for base in ordered:
            if not all(wearable(i, day) for i in base):
                continue
            for shoe in shoes:
                if not wearable(shoe, day):
                    continue
                for coat in outer:
                    if not wearable(coat, day):
                        continue
                    worn = [i for i in (*base, shoe, coat) if i is not None]
                    saved = {i: last.get(i) for i in worn}
                    new_base = bool(base) and base not in used
                    for i in worn:
                        last[i] = day
                    if new_base:
                        used.add(base)
                    if go(index + 1):
                        return True
                    if new_base:
                        used.discard(base)
                    for i, previous in saved.items():
                        if previous is None:
                            del last[i]
                        else:
                            last[i] = previous
        return False

    found = go(0)
    if found:
        return True
    return None if local.nodes > NODE_LIMIT or total.spent else False


_DayOptions = tuple[list[tuple[int, ...]], list[int | None], list[int | None]]


def _trimmed(rules: RewearRules, options: Sequence[tuple[int, _DayOptions]]) -> _Options:
    # An item that may repeat freely never blocks a later day, so any one fitting choice
    # is as good as another: trying them all only multiplies dead ends.
    free_shoes = rules.rule(Category.SHOES).kind is RewearKind.FREE
    free_outer = rules.rule(Category.OUTERWEAR).kind is RewearKind.FREE
    return [
        (n, bases, shoes[:1] if free_shoes else shoes, outer[:1] if free_outer else outer)
        for n, (bases, shoes, outer) in options
    ]


def feasible(
    chosen: Sequence[ClosetItem],
    days: Sequence[DaySlots],
    rules: RewearRules,
    target: int,
    owned: _Owned,
    budget: _Budget | None = None,
) -> bool:
    """Is there an assignment of ``chosen`` to every day's slots that keeps the re-wear
    rules and gives at least ``target`` different bases?"""
    counts: dict[Category, int] = {}
    for item in chosen:
        counts[item.category] = counts.get(item.category, 0) + 1
    if not enough(counts, days, rules, owned, target):
        return False
    found: list[tuple[int, _DayOptions]] = []
    for day in sorted(days, key=lambda d: d.day_number):
        day_options = _day_options(day, chosen, owned)
        if day_options is None:
            return False
        found.append((day.day_number, day_options))
    options = _trimmed(rules, found)
    category = {item.id: item.category for item in chosen}
    return _search(options, category, rules, target, budget or _Budget()) is True


def split_possible(
    counts: Mapping[Category, int],
    days: Sequence[DaySlots],
    rules: RewearRules,
    target: int,
    owned: _Owned,
    budget: _Budget,
) -> bool:
    """Could any set with these counts per category work? Checked once per split with
    idealized items that fit every day: real items have fewer options, so if these can't
    cover the trip, no real set of these counts can. Unknown (step limit) counts as yes."""
    fit: dict[Category, list[int]] = {}
    category: dict[int, Category] = {}
    next_id = 1
    for c in SLOT_CATEGORIES:
        fit[c] = list(range(next_id, next_id + counts.get(c, 0)))
        category.update({i: c for i in fit[c]})
        next_id += counts.get(c, 0)
    found: list[tuple[int, _DayOptions]] = []
    for day in sorted(days, key=lambda d: d.day_number):
        day_options = _slot_options(day, fit, owned)
        if day_options is None:
            return False
        found.append((day.day_number, day_options))
    return _search(_trimmed(rules, found), category, rules, target, budget) is not False


# --------------------------------------------------------------------------- search


@dataclass(frozen=True)
class CapsuleResult:
    capsule: Capsule
    days: tuple[DaySlots, ...]  # after relaxation
    rules: RewearRules  # after relaxation


def _base_pool(pool: dict[Category, list[ClosetItem]], owned: _Owned) -> int:
    tops = len(pool[Category.TOP]) if owned.tops else 1
    bottoms = len(pool[Category.BOTTOM]) if owned.bottoms else 1
    pairs = tops * bottoms if (owned.tops or owned.bottoms) else 0
    return pairs + len(pool[Category.DRESS])


def _splits(size: int, sizes: Sequence[int], minimum: Sequence[int]) -> Iterator[tuple[int, ...]]:
    """Ways to split ``size`` items across the categories, in a fixed order."""

    def go(index: int, left: int) -> Iterator[tuple[int, ...]]:
        if index == len(sizes) - 1:
            if minimum[index] <= left <= sizes[index]:
                yield (left,)
            return
        for count in range(minimum[index], min(sizes[index], left) + 1):
            for rest in go(index + 1, left - count):
                yield (count, *rest)

    yield from go(0, size)


def _key(chosen: Sequence[ClosetItem], rank: dict[int, int]) -> tuple[float, int, tuple[int, ...]]:
    ids = tuple(sorted(i.id for i in chosen))
    return packed_bulk(chosen), sum(rank[i] for i in ids), ids


@dataclass(frozen=True)
class _Combo:
    items: tuple[ClosetItem, ...]
    bulk: float  # this category's share of the packed bulk (travel-day item removed)
    rank: int


def _combos(
    category: Category, pool: Sequence[ClosetItem], n: int, rank: dict[int, int]
) -> list[_Combo]:
    """Combinations of ``n`` items, best first by (bulk, rank). Packed bulk adds up per
    category, because the travel-day items are the bulkiest outerwear and shoes."""
    found = [
        _Combo(combo, packed_bulk(combo), sum(rank[i.id] for i in combo))
        for combo in itertools.combinations(pool, n)
    ]
    return sorted(found, key=lambda c: (c.bulk, c.rank, tuple(i.id for i in c.items)))


Bound = tuple[float, int]


def _products(
    groups: Sequence[Sequence[_Combo]], ceiling: Callable[[], Bound | None]
) -> Iterator[list[ClosetItem]]:
    """Every pick of one combo per group whose (bulk, rank) could still reach ``ceiling()``.

    Each group is sorted by (bulk, rank), so the lower bound only grows along a group and
    the loop can stop at the first pick that can't beat the best so far.
    """
    floor_bulk = [0.0] * (len(groups) + 1)
    floor_rank = [0] * (len(groups) + 1)
    for i in range(len(groups) - 1, -1, -1):
        floor_bulk[i] = floor_bulk[i + 1] + (groups[i][0].bulk if groups[i] else 0.0)
        floor_rank[i] = floor_rank[i + 1] + min((c.rank for c in groups[i]), default=0)

    def go(
        index: int, bulk: float, rank: int, picked: list[ClosetItem]
    ) -> Iterator[list[ClosetItem]]:
        if index == len(groups):
            yield list(picked)
            return
        for combo in groups[index]:
            top = ceiling()
            bound = (
                bulk + combo.bulk + floor_bulk[index + 1],
                rank + combo.rank + floor_rank[index + 1],
            )
            if top is not None and bound > top:
                break
            picked.extend(combo.items)
            yield from go(index + 1, bulk + combo.bulk, rank + combo.rank, picked)
            del picked[len(picked) - len(combo.items) :]

    if all(groups):
        yield from go(0, 0.0, 0, [])


def select_capsule(
    day_contexts: Sequence[TripDayContext],
    items: Sequence[ClosetItem],
    rules: RewearRules,
    *,
    limit: int = DEFAULT_LIMIT,
    per_category: int = CANDIDATES_PER_CATEGORY,
) -> CapsuleResult:
    """The capsule for a trip. ``items`` is the ranked closet (best first)."""
    return select_capsule_for(
        [DaySlots.from_context(d) for d in day_contexts],
        items,
        rules,
        limit=limit,
        per_category=per_category,
    )


def prepare(
    days: Sequence[DaySlots], items: Sequence[ClosetItem], rules: RewearRules, per_category: int
) -> tuple[list[DaySlots], list[str], dict[Category, list[ClosetItem]], RewearRules, int, bool]:
    """Relaxation, candidates, the variety target and (if needed) relaxed rules."""
    owned_items = [i for i in items if not i.deleted]
    owned = _Owned.of(owned_items)
    slots, uncovered = relax(days, owned_items)
    pool = candidates(slots, owned_items, per_category)
    everything = [i for c in SLOT_CATEGORIES for i in pool[c]]
    base_days = sum(1 for d in slots if d.need_base)
    rules_relaxed = False
    for attempt_rules in (rules, ALL_FREE):
        target = min(base_days, _base_pool(pool, owned))
        while target > 0 and not feasible(everything, slots, attempt_rules, target, owned):
            target -= 1
        if feasible(everything, slots, attempt_rules, target, owned):
            return slots, uncovered, pool, attempt_rules, target, rules_relaxed
        rules_relaxed = True
    return slots, uncovered, pool, ALL_FREE, 0, True  # not reached with free rules


def select_capsule_for(
    days: Sequence[DaySlots],
    items: Sequence[ClosetItem],
    rules: RewearRules,
    *,
    limit: int = DEFAULT_LIMIT,
    per_category: int = CANDIDATES_PER_CATEGORY,
) -> CapsuleResult:
    owned_items = [i for i in items if not i.deleted]
    owned = _Owned.of(owned_items)
    rank = {item.id: index for index, item in enumerate(owned_items)}
    slots, uncovered, pool, used_rules, target, relaxed = prepare(
        days, owned_items, rules, per_category
    )
    everything = [i for c in SLOT_CATEGORIES for i in pool[c]]
    sizes = [len(pool[c]) for c in SLOT_CATEGORIES]
    minimum = [0, 0, 0, 1 if any(d.need_shoes for d in slots) else 0, 0]
    if any(d.need_outerwear for d in slots):
        minimum[4] = 1

    checks = 0
    spent = _Budget()
    best: tuple[float, int, tuple[int, ...]] | None = None
    best_items: list[ClosetItem] | None = None
    limit_reached = False

    def ceiling() -> Bound | None:
        # Read late on purpose: the bound tightens as better sets are found.
        return best[:2] if best is not None else None

    for size in range(sum(minimum), sum(sizes) + 1):
        for split in _splits(size, sizes, minimum):
            tops, bottoms, dresses = split[0], split[1], split[2]
            base_count = (tops if owned.tops else 1) * (bottoms if owned.bottoms else 1)
            if not (owned.tops or owned.bottoms):
                base_count = 0
            if base_count + dresses < target:
                continue
            counts = dict(zip(SLOT_CATEGORIES, split, strict=True))
            if not enough(counts, slots, used_rules, owned, target):
                continue
            if not split_possible(counts, slots, used_rules, target, owned, spent):
                continue
            groups = [
                _combos(c, pool[c], n, rank) if n else [_Combo((), 0.0, 0)]
                for c, n in zip(SLOT_CATEGORIES, split, strict=True)
            ]
            for chosen in _products(groups, ceiling):
                checks += 1
                if checks > limit:
                    limit_reached = True
                    break
                key = _key(chosen, rank)
                if best is not None and key >= best:
                    continue
                if feasible(chosen, slots, used_rules, target, owned, spent):
                    best, best_items = key, chosen
                if spent.spent:
                    limit_reached = True
                    break
            if limit_reached:
                break
        if best is not None or limit_reached:
            break

    if best_items is None:
        best_items = everything
    if limit_reached:
        logger.warning("capsule search limit reached", extra={"checks": checks})
    chosen_ids = tuple(sorted(i.id for i in best_items))
    capsule = Capsule(
        item_ids=chosen_ids,
        bulk_total=packed_bulk(best_items),
        distinct_target=target,
        uncovered=tuple(uncovered),
        checks_used=min(checks, limit),
        limit_reached=limit_reached,
        rules_relaxed=relaxed,
    )
    return CapsuleResult(capsule=capsule, days=tuple(slots), rules=used_rules)


def capsule_bulk(
    days: Sequence[DaySlots], items: Sequence[ClosetItem]
) -> Callable[[RewearRules], float]:
    """The capsule's packed bulk under other re-wear rules (for BR-OV2's suggestion)."""

    def run(rules: RewearRules) -> float:
        return select_capsule_for(days, items, rules).capsule.bulk_total

    return run
