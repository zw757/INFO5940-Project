# U4 Business Logic Summary

**Unit**: U4 Trip, Packing & Trip Refinement
**Plan steps**: 2 to 6 (models and domain rules), 7 (weather range), 8 (itinerary), 9 (trip context), 11 (prompts), 12 and 13 (services and refinement), 14 (wiring), 15 (tests)
**Stories**: US-5.1 to US-5.4, US-5.7, US-6.1 to US-6.3, US-8.1, US-8.3, with U4's part of US-2.3 and US-7.1
**Created**: 2026-12-15

The rules in `domain/` are pure Python with no I/O. Packing is "capsule first": plain code picks the smallest set of owned items that can cover the trip, one `trip` AI call assigns them to days, a validator checks the answer (one corrective retry), and plain code packs. Refinement returns only the changed days, and code merges them. Rule IDs refer to `functional-design/business-rules.md`; P1 to P10 are its testable properties.

## 1. Modules

| Module | Purpose |
|---|---|
| `domain/models.py` (additive) | Trip enums, re-wear rules, itinerary, day context, capsule, AI outputs (`TripOutput`, `TripRefinementOutput`), packing result, `TripPlan`, `Trip`, `TripSummary`, `UnreadableTrip`, `TripPlanningContext` |
| `domain/errors.py` (additive) | `TRIP_START_DATE_REQUIRED`, `TRIP_DATES_INVALID`, `TRIP_TOO_LONG`, `TRIP_NOT_READY` (409), `REFINEMENT_OUT_OF_SCOPE` |
| `domain/bulk.py` | Bulk scores, the 12 / 24 / 48 budgets, travel-day items, next size that fits |
| `domain/rewear.py` | `can_rewear`, `max_wears`, `conflicts`, `loosen`, `with_rule`, `ALL_FREE` |
| `domain/trip_checks.py` | Combined weather and formality range per day, distinct bases, the trip validator, refinement merge, scope and `named_days` |
| `domain/capsule.py` | Day slots, relaxation, candidates, capacity and variety bounds, feasibility search, `select_capsule`, `capsule_bulk` |
| `domain/packing.py` | `pack`, `overflow`, `best_rule_change` |
| `domain/trip_versions.py` | `save_new`, `restore`, `used_item_ids` |
| `tools/weather.py` (additive) | `get_weather_range`: one forecast call and one archive call per place for all its days |
| `services/itinerary.py` | Text and PDF checks, `ItineraryParser` (fast model), `draft_from`, start-date and day checks |
| `services/trip_context.py` | `TripContextBuilder` (cities, weather, place norms, refetch) and the compact AI context |
| `agent/prompts/trip.py` | Itinerary prompt; `TRIP` and `REFINE_TRIP` use cases, no tools |
| `services/trip_planning.py` | `plan_outfits`, `finish_plan`, `trip_needs`, `trip_log` |
| `services/trips.py` | `TripService` (parse, review, confirm, re-plan, settings, view, list, delete, refresh weather, restore) and the `plan_trip` job body |
| `services/refinement.py` (additive) | `TripRefinementService.refine_trip` |
| `container.py` (additive) | Use cases, `plan_trip` handler, repository and services |

## 2. Rule-to-Function Map

| Rules | Function or type | Notes |
|---|---|---|
| BR-IT1 to BR-IT7 | `check_itinerary_text`, `pdf_itinerary_text`, `ItineraryParser`, `draft_from`, `with_start_date`, `check_confirmed`, `TripService.parse` / `confirm` | Length is checked before the AI gate. An unreadable answer gives an empty review page. Cities are geocoded at confirm (`CITY_NOT_FOUND` on `day-N-city-M`) |
| BR-TD1 to BR-TD4 | `ItineraryDay`, `combined_weather`, `formality_range` | Two cities only on a travel day. Combined weather: highest high, lowest low, highest rain chance |
| BR-TW1 to BR-TW3 | `get_weather_range`, `TripContextBuilder.weather`, `refresh_weather`, `TripService.refresh_weather` | Refresh changes numbers and labels only and lists days that no longer fit; never re-plans; no new version |
| BR-CA1 to BR-CA8 | `select_capsule`, `relax`, `candidates`, `enough`, `split_possible`, `feasible` | Deterministic (P3). Smallest bulk, then rank. Missing layers fall back to any owned outerwear, else reported as uncovered |
| BR-TP1 to BR-TP5 | `plan_outfits`, `trip_validator`, `TripChecks` | The AI sees only the capsule (U4-SC3). One corrective retry, then `LLM_OUTPUT_INVALID` |
| BR-BK1 to BR-BK3 | `bulk`, `BUDGETS`, `travel_day_items` | Bulkiest outerwear and shoes are worn on the travel day and don't count |
| BR-RW1 to BR-RW4 | `RewearRules`, `can_rewear`, `conflicts`, `TripService.update_settings` | Defaults: tops and dresses after 2 days, the rest free. A change on a planned trip re-plans from the saved days |
| BR-PK1 to BR-PK4 | `pack`, `finish_plan` | Checklist is exactly the used items (P5); re-run after every change |
| BR-OV1, BR-OV2 | `overflow`, `best_rule_change`, `capsule_bulk` | Never drops a day; names the next luggage size and the one rule change that saves most |
| BR-TR1 to BR-TR6 | `TripRefinementService.refine_trip`, `refinement_problems`, `merge_changed`, `named_days` | See section 4 |
| BR-ST1 to BR-ST4 | `TripRepository.summaries`, `TripService.view`, shared plan index rows | See `storage.md` |
| BR-PV1 to BR-PV4 | `save_new`, `restore`, `used_item_ids`, `TripRepository.save_plan` / `restore_previous` | One previous version; restore swaps the two and recomputes gaps |
| BR-TZ1 | Shared clock | Step 1 (timezone setting) waits for its sign-offs |

## 3. Planning Job (`plan_trip`)

| Progress | Step |
|---|---|
| 10 | Started; saved days reused when only settings changed |
| 30 to 59 | Place lookups (Nominatim, 1 request a second) |
| 60 | Capsule selected |
| 70 | `trip` AI call |
| 90 | Packing and gaps |
| 100 | Saved |

The trip is not changed until the job succeeds: the itinerary to plan travels in the job payload, and `save_plan` writes the plan, the previous version and the index rows in one transaction. A temporary failure is retried after 10 s and 20 s (3 attempts). A trip whose job has failed for good shows "Planning failed" with the job's error code and keeps its last good plan; the service notices this when the trip is read, because the job runner has no failure hook. A job running when the app stops restarts at the next start.

## 4. How a Refinement Ends

| What happened | Saved plan | Shown |
|---|---|---|
| Trip is planning | Unchanged | `TRIP_NOT_READY` |
| Valid answer (possibly after one retry) | New current plan; the old one becomes previous | "Changed: day N — reason" for `last_changed_days` |
| Feedback names days, other days changed twice | Unchanged | `REFINEMENT_OUT_OF_SCOPE` |
| Unknown item or broken rule twice | Unchanged | `LLM_OUTPUT_INVALID` |

The context is the whole non-deleted closet (US-8.3) plus the named days; the feedback goes only in the delimited user data and is never stored.

## 5. Deviations from the Plan and Design

| Area | What changed | Why |
|---|---|---|
| Budgets | A `BUDGETS` table in `domain/bulk.py`, not a `LuggageBudget` model | Three fixed numbers |
| Formality on travel days | On a conflict between places, the more formal side wins | Places carry no city, so "destination wins" (BR-TD3) can't be applied; formality ranges come only from matched place types |
| Travel-day places | Looked up in the destination city; de-duplicated by (place, city) | The itinerary doesn't say which city a place is in |
| Validator excuses | `TripChecks.excused` skips only formality ranges nothing owned meets | Unmeetable weather needs are already U1 unmet needs, not violations |
| Changed reasons | Unchanged days keep their earlier `changed_reason`; the page shows reasons only for `last_changed_days` | Keeps P7 exact (unchanged days identical) |
| Refinement checks | Per-day rules judge only the changed days; re-wear and variety judge the whole merged plan. Re-wear rules are the trip's own unless the saved plan already needed them relaxed; the variety target is the lower of the capsule's and the saved plan's | An unchanged day holding an item deleted since (or weather refreshed since) must not force changes outside the feedback's scope |
| Refinement service | A separate `TripRefinementService` in `services/refinement.py` | U3's `RefinementService` has no trip or closet repository |
| Service files | `services/trip_planning.py` replaces `services/packing.py`; the job body is `TripService.run_planning`, not `services/trip_job.py`; `update_settings` (re-wear and luggage) replaces `update_rules` | Packing is one pure call; the job shares the service's dependencies |
| Prompts | Python module `agent/prompts/trip.py`, not `.md` files | U3's convention |
| Capsule search limits | Per-check limit 5,000 steps and 300,000 per selection (`limit_reached`); a variety bound in `enough`; `split_possible` rules out whole splits with idealized items; free-repeat shoes and coats try one fitting item | Found in Step 15: strict re-wear rules with an outer layer every day made the search hang. Now 7 ms for that case; the brute-force oracle (P4) still passes |
| Weather refresh | Goes through U1's 3-hour forecast cache | U1's freshness policy: a refresh within 3 hours of planning shows the same numbers |
| Wiring | No `TripPlanSource`; the `/trips` routes come with Steps 17 and 18 | See `storage.md` |

## 6. Tests

| Area | Tests |
|---|---|
| Domain rules, capsule, packing, validator, versions | `tests/unit/domain/test_u4_*.py` |
| Properties P1 to P10, stateful trips (PBT-06) | `tests/unit/property/test_u4_capsule_props.py`, `test_u4_trips_stateful.py` |
| Weather range | `tests/unit/tools/test_weather_range.py` |
| Itinerary, trip context, use cases, repository | `tests/unit/services/test_u4_itinerary.py`, `test_u4_trip_context.py`, `tests/unit/agent/test_u4_usecases.py`, `tests/unit/db/test_u4_trips.py` |
| End to end with a fake AI: 10 sample itineraries, job, refinement, injection layer 3, privacy | `tests/unit/services/test_u4_trips.py` |
