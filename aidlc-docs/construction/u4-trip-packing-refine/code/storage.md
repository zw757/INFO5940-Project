# U4 Storage Summary

**Unit**: U4 Trip, Packing & Trip Refinement
**Plan steps**: 10 (table and repository), 12 (writes from the services)
**Created**: 2026-12-15

Trips live in one SQLite table, `trips`, created by `create_all` like every other table (no migrations). Plain columns hold what the trips list needs; the itinerary, the current plan and the one previous version are JSON. Code: `db/tables.py` (`TripRow`) and `db/trips.py` (`TripRepository`).

## 1. Table `trips`

| Column | Type | Notes |
|---|---|---|
| `id` | integer, primary key | |
| `title` | text (210) | Cities joined with " · ", or "New trip" |
| `start_date`, `end_date` | date | Indexed start date; used for "Past" (BR-ST1) |
| `luggage` | text (20) | `carry_on`, `checked`, ... |
| `status` | text (10) | `draft`, `planning`, `ready`, `failed` |
| `job_id` | integer | The latest `plan_trip` job |
| `error_code` | text (40) | Set when planning failed for good |
| `format_version` | integer | 1. Another value reads as unreadable |
| `itinerary` | JSON | What the current plan was planned from |
| `plan` | JSON | Written only when planning, refinement or restore succeeds |
| `previous` | JSON | The one previous version (itinerary and plan) |
| `created_at`, `updated_at` | UTC datetime | The list is newest first by `created_at` |

## 2. Repository Operations

| Operation | Used by | Effect |
|---|---|---|
| `create` | Parse, blank trip | A draft with no plan |
| `update_draft` | Review page, settings on a draft | `TRIP_NOT_READY` while planning; a planned trip changes only through a job |
| `start_planning` | Confirm, re-plan, settings change | Status `planning`, job ID |
| `mark_failed` | Read after the job failed for good | Status `failed`, error code; the last good plan stays |
| `save_plan(trip_id, build)` | Job, refinement | One transaction: new current plan, previous version, index rows. If `build` raises, nothing changes |
| `replace_current(trip_id, update)` | Refresh weather | Current plan only; no new version |
| `restore_previous(trip_id, regap)` | Restore | Swaps the two versions; gaps recomputed |
| `get`, `get_trip` | Every read | `get` may return `UnreadableTrip`; `get_trip` raises `NOT_FOUND` |
| `summaries(today)` | Trips list | Newest first, with `past` and `readable` |
| `ids_with_status`, `delete` | Failure sync, delete | |

## 3. Shared Plan Index (BR-ST4, BR-PV4)

Every write refreshes the trip's rows in U3's shared `plan_items` and `plan_needs` tables:

- `plan_items`: the items of both versions, so U2's delete warning names trips that use the item.
- `plan_needs`: the current plan's days only, so the gaps page counts upcoming trip days.

U3's `PlanRepository` is already registered with U2's `PlanSources` and reads every plan kind from these tables, so no separate `TripPlanSource` is registered (a second source would count trips twice). This differs from BR-ST4's wording; the behaviour is the same and is tested.

## 4. Unreadable Content

If the itinerary or the current plan can't be read, or the format version is unknown, the trip reads as `UnreadableTrip` (ID, title and dates from the plain columns, and the itinerary when it can be read). The list still shows it, marked unreadable (`readable` is false), and `TripService.replan` can plan it again from the surviving itinerary; the page for this comes in Step 18. If only the previous version is unreadable, the trip opens without it, which hides "View previous version". Each case logs a warning with the trip ID only.

## 5. Closet Changes (BR-ST3)

A closet item deleted after a trip was saved stays in the plan and checklist, because the plan stores item IDs and packing reads deleted items too. The page marks it "removed from closet" and offers "Re-plan this trip". Nothing changes automatically.

## 6. Privacy (U4-S5)

The feedback text is never stored. Itinerary text is stored only as the reviewed days (cities, places, activities). Logs carry counts only.

## 7. Tests

`tests/unit/db/test_u4_trips.py` (round trips, versions, index rows, unreadable content, order) and `tests/unit/property/test_u4_trips_stateful.py` (PBT-06: random sequences of creating trips, saving plans, restoring, starting and failing jobs; after every step U2's `is_item_used` matches both versions' items and `upcoming_needs` matches the current plans' days only). Deletion is covered in `tests/unit/services/test_u4_trips.py`.
