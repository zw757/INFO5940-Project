# U4 Trip, Packing & Trip Refinement: Code Index

**Unit**: U4 Trip, Packing & Trip Refinement
**Owner**: Emma Dai
**Plan**: [`u4-trip-packing-refine-code-generation-plan.md`](../../plans/u4-trip-packing-refine-code-generation-plan.md)
**Created**: 2026-12-15

Application code is in `src/closetcast/` and tests are in `tests/` at the repository root. This folder holds Markdown summaries only.

## 1. Code Summaries

| Summary | Covers |
|---|---|
| [business-logic.md](business-logic.md) | Domain rules (bulk, re-wear, capsule, packing, trip checks, versions), parsing, context building, the planning job, refinement, deviations (Steps 2 to 8, 10 to 13, 15) |
| [storage.md](storage.md) | The `trips` table, `TripRepository`, the shared plan index, unreadable content (Step 9) |
| [api.md](api.md) | JSON routes, security, wiring (Steps 14, 17) |
| [frontend.md](frontend.md) | Pages, components, page tests (Steps 18, 19) |

Step 24 (run by Emma Dai): [live-results.md](live-results.md) and [browser-check-results.md](browser-check-results.md), with result fields still empty.

No database migration scripts and no new dependencies. The app starts the same way as in U1 to U3.

## 2. Story-to-Code Map

Test paths are under `tests/`. The route and page tests (`integration/test_u4_api.py`, `integration/test_u4_pages.py`) cover every story below, so they are not repeated.

| Story | Code | Tests | Left to Step 24 |
|---|---|---|---|
| **US-5.1** Paste an itinerary | `services/itinerary.py`, `agent/prompts/trip.py` (parse), `services/trips.py` (`parse`), `trips/new.html` | `unit/services/test_u4_itinerary.py`, `unit/agent/test_u4_usecases.py` | Live samples |
| **US-5.2** Upload a PDF | `services/itinerary.py` (`pdf_itinerary_text`), `/trips/parse`, `/api/trips/parse-pdf` | `unit/services/test_u4_itinerary.py::test_pdf_text_is_read_and_cut_to_the_limit`; 2 PDF samples in `unit/services/test_u4_trips.py` | Live samples 03, 07 |
| **US-5.3** Review and correct days | `services/trips.py` (`save_draft`, `confirm`), `web/trip_views.py` (review form), `trips/review.html` | `unit/services/test_u4_trips.py::test_confirm_checks_cities_and_dates`, `unit/services/test_u4_itinerary.py` | AI-judged travel day; browser J3 |
| **US-5.4** Weather for every day and city | `services/trip_context.py`, U1 `WeatherService` range method | `unit/services/test_u4_trip_context.py` | Live timing (real weather) |
| **US-5.5** Place dress norms | `services/trip_context.py` (places once per trip), U3 `tools/places.py` | `unit/services/test_u4_trip_context.py` | AI-judged Sagrada Família |
| **US-5.6** Day-by-day plan | `services/trip_planning.py`, `domain/trip_checks.py`, `trips/plan.html` (day cards) | `unit/domain/test_u4_validator.py`, `unit/services/test_u4_trips.py` (10 samples, job) | AI-judged explanations |
| **US-5.7** Saved trips | `db/trips.py`, `trips/list.html` | `unit/db/test_u4_trips.py`, `property/test_u4_trips_stateful.py` | Browser |
| **US-6.1** Packing checklist | `domain/capsule.py`, `domain/packing.py`, `domain/bulk.py` | `unit/domain/test_u4_capsule.py`, `unit/domain/test_u4_packing.py`, properties P1 to P6, P9 | Browser over-budget luggage |
| **US-6.2** Items worn each day | `domain/packing.py` (matrix), day cards in `web/trip_views.py` (`DayView`) | `unit/domain/test_u4_packing.py`, property P5 | — |
| **US-6.3** Re-wear rules | `domain/rewear.py`, `services/trips.py` (`update_settings`) | `unit/domain/test_u4_rules.py`, `unit/services/test_u4_trips.py::test_a_rewear_change_replans_without_fetching_weather` | Browser re-wear change |
| **US-6.4** Over the luggage budget | `domain/packing.py` (overflow) | `unit/domain/test_u4_packing.py`, property P6 | Browser |
| **US-6.5** What to buy | U2 `GapService` from the plan's needs; "Buy before you go" | `unit/services/test_u4_trips.py::test_missing_clothes_become_gaps_on_the_trip` (added in Step 22) | — |
| **US-8.1** Refine a trip | `services/refinement.py` (`TripRefinementService`), `domain/trip_checks.py` (`refinement_problems`) | `unit/services/test_u4_trips.py` (refinement tests), `unit/domain/test_u4_validator.py::test_refinement_judges_only_the_changed_days`, property P7 | AI-judged one-day change |
| **US-8.3** Plans stay valid, packing in sync | Refinement re-packs the merged plan; `domain/trip_versions.py` | `unit/domain/test_u4_versions.py` (P10), `unit/services/test_u4_trips.py::test_restore_swaps_with_the_previous_version` | AI-judged sweater |
| U4's part of **US-1.6** | `db/trips.py` (plan index), `web/trip_views.py` ("removed from closet") | `unit/services/test_u4_trips.py::test_a_deleted_item_still_shows_until_replanned`, `property/test_u4_trips_stateful.py` | Browser deleted item |

## 3. Property-to-Test Map (PBT-01)

Files are in `tests/unit/` unless a path is given. Properties are from `functional-design/business-rules.md` (P1 to P9) and the plan (P10).

| Property | Category | Test |
|---|---|---|
| P1, P2: every day covered or listed uncovered; re-wear rules hold | Invariant (PBT-03) | `property/test_u4_capsule_props.py::test_p1_p2_every_day_is_covered_within_the_rules` |
| P3: same inputs, same capsule and packing | Determinism | `property/test_u4_capsule_props.py::test_p3_same_inputs_same_capsule`, `::test_p3_packing_is_deterministic` |
| P4: capsule equals brute force on small closets | Oracle (PBT-05) | `property/test_u4_capsule_props.py::test_p4_capsule_matches_brute_force` |
| P5, P6: checklist equals the items worn; budget kept or overflow explained | Invariant | `property/test_u4_capsule_props.py::test_p5_p6_checklist_matches_outfits_and_overflow_is_explained` |
| P7: unchanged days identical after a refinement merge | Invariant | `property/test_u4_capsule_props.py::test_p7_unchanged_days_are_identical_after_a_merge` |
| P8: itinerary and rules survive JSON | Round trip (PBT-02) | `property/test_u4_capsule_props.py::test_p8_itinerary_and_rules_round_trip_through_json` |
| P9: bulk never negative; travel-day items free | Invariant | `property/test_u4_capsule_props.py::test_p9_bulk_is_never_negative_and_travel_day_items_are_free` |
| P10: one previous version; restoring twice is the identity | Idempotence (PBT-04) | `domain/test_u4_versions.py::test_p10_one_previous_version_and_restore_twice_is_identity` |
| Storage and the plan index match a model | Stateful (PBT-06) | `property/test_u4_trips_stateful.py::TripStorage` |

Generators are in `tests/strategies/u4.py` (PBT-07). Hypothesis runs with the `dev` profile locally and the `ci` profile in the quality gate (PBT-08). Example tests sit beside every property (PBT-10).

## 4. Rule-to-Test Map (other NFR checks)

| Check | Test |
|---|---|
| U4-S4 layer 1: delimited text, no tools for parsing | `unit/services/test_u4_itinerary.py::test_parse_uses_the_fast_model_without_tools_and_delimits_the_text`, `unit/agent/test_u4_usecases.py` |
| U4-S4 layer 2: instruction-like text stays plain text | `unit/services/test_u4_itinerary.py::test_instruction_like_text_stays_plain_text` |
| U4-S4 layer 3: nothing outside the capsule or closet is saved | `unit/services/test_u4_trips.py::test_hostile_planning_output_is_rejected_then_corrected`, `::test_hostile_planning_output_twice_fails_the_job`, `::test_an_unknown_item_twice_keeps_the_plan` |
| U4-S5: logs and storage carry no user text | `unit/services/test_u4_trips.py::test_logs_and_storage_carry_no_user_text` |
| U4-R2: a failed re-plan keeps the last good plan; retries | `unit/services/test_u4_trips.py::test_a_failed_replan_keeps_the_last_good_plan`, `::test_a_temporary_failure_is_retried_later`, `::test_an_interrupted_job_restarts_after_a_restart` |
| U4-P3: places once per trip, through the limiter | `unit/services/test_u4_trip_context.py::test_weather_once_per_city_and_places_once_per_trip`, `::test_cached_places_skip_the_limiter` |
| Capsule search stays bounded | `unit/domain/test_u4_capsule.py::test_sample_closet_strict_rules_are_fast_and_exact` |
| U4-P7: pages under 1 s with 50 trips and a 14-day trip | `integration/test_u4_pages.py::test_pages_are_fast_with_50_trips_and_a_14_day_trip` |
| U4-Q1: the 10 samples in CI | `unit/services/test_u4_trips.py::test_sample_itinerary_plans_end_to_end` |
| U4-P1, U4-Q1 live, U4-Q5, U4-S4 live (Step 24) | `live/test_u4_timing.py`, `live/test_u4_scenarios.py` |
