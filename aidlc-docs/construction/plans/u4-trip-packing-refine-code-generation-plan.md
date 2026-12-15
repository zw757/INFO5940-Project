# Code Generation Plan: U4 Trip, Packing & Trip Refinement

**Stage**: CONSTRUCTION - Code Generation (U4), Part 1 Planning
**This plan is the single source of truth for U4 Code Generation.** Part 2 runs these steps in order and checks each box as soon as the step is done. Nothing outside this plan is generated.

---

## 1. Unit Context

| Item | Value |
| --- | --- |
| Workspace root | The repository root (Emma Dai) |
| Code location | `src/closetcast/`, `tests/`, following U1's layered structure. **Never** inside `aidlc-docs/` |
| Documentation | Summaries in `aidlc-docs/construction/u4-trip-packing-refine/code/` |
| Design inputs | U4 functional design (approved 2026-12-14T23:57:43Z), NFR requirements (approved 2026-12-15T00:15:42Z), NFR design (approved 2026-12-15T00:24:49Z) |
| Depends on | U1, U2 and U3 (complete); their interfaces are used unchanged. Additive changes only, listed in Step 1 and Step 7 |
| Tables owned | `trips` (new). Writes rows with `plan_kind = "trip"` into U3's shared `plan_items` and `plan_needs` |
| New dependencies | None |
| Migrations | None. The new table is created at startup; no existing table changes |
| Branch | `u4-trip-packing-refine`; merged to `main` by a pull request reviewed by May Wu and Katherine Yang |
| Out of scope | Anything not in the approved design; full version history (D16); non-clothing packing items (D15). US-9.5 (partial answer at the tool-call cap) doesn't apply: U4's use cases have no tools, so the cap can't be reached |

### Stories

- [x] **US-5.1** Paste an itinerary and see the parsed days: Steps 1, 8, 12, 15, 17, 18, 19, 24 (Step 1, the timezone change, is deferred: the stories work with the `TZ=` start command)
- [x] **US-5.2** Upload an itinerary PDF: Steps 8, 15, 17, 18, 19, 24
- [x] **US-5.3** Review and correct parsed days (incl. two-city travel days): Steps 1, 2, 9, 12, 15, 17, 18, 19, 24 (Step 1, the timezone change, is deferred: the stories work with the `TZ=` start command)
- [x] **US-5.4** Weather for every day and city: Steps 2, 7, 10, 12, 15, 18, 19, 24
- [x] **US-5.5** Dress norms for the places I visit (trip-day acceptance; U3 owns the capability): Steps 10, 11, 15, 21, 24
- [x] **US-5.6** Get my day-by-day trip plan: Steps 3, 5, 11, 12, 15, 17, 18, 19, 21, 24
- [x] **US-5.7** Revisit my saved trips: Steps 6, 9, 12, 17, 18, 19, 24
- [x] **US-6.1** Get a packing checklist that fits my luggage: Steps 2, 3, 4, 12, 15, 18, 19, 24
- [x] **US-6.2** See which items I wear on which day: Steps 4, 18, 19, 24
- [x] **US-6.3** Change re-wear rules for a trip: Steps 2, 3, 12, 15, 17, 18, 19, 24
- [x] **US-6.4** Understand when my clothes don't fit the luggage: Steps 4, 18, 19, 24
- [x] **US-6.5** See what to buy before I go: Steps 3, 12, 18, 19, 24
- [x] **US-8.1** Refine a trip plan with plain-language feedback: Steps 5, 6, 11, 13, 15, 17, 18, 19, 21, 24
- [x] **US-8.3** Revised plans stay valid and packing stays in sync: Steps 4, 5, 13, 15, 21, 24

---

## 2. Steps

- [ ] **Step 1: Timezone cross-unit pull request** (U4-X1 to X3; `timezone-proposal.md`)
  - **Status (2026-12-15)**: not built; recorded as **future work** by team decision (Emma Dai: "recording the timezone as future work"). The `TZ=` start command in the README stays the documented workaround. Left unticked because the step was not done.
  - **Gate**: starts only when all three sign-offs in `timezone-proposal.md` section 4 are ticked by their owners (May Wu's is open). If not ticked when Part 2 starts, this step is skipped and done later; U4 code uses the `Clock` protocol and does not depend on it. **Merge order**: the timezone PR merges before the U4 PR.
  - On a separate branch from `main`: `config.py` (`CLOSETCAST_TIMEZONE`), `domain/clock.py` (`SystemClock.today()` in the effective zone), `container.py`, `.env.example`, time display helper, `pyproject.toml` (`tzdata; sys_platform == "win32"`), U1 BR-F1 wording, startup warning and `/today` note when UTC; property test for `today()` around daylight-saving changes; example tests for validation and the warning. README: replace the interim `TZ=` instruction.
- [x] **Step 2: Shared models and errors** (FD domain-entities; BR-TD1, BR-RW, BR-BK)
  - `domain/models.py` (additive): itinerary models, `LuggageSize`, `LuggageBudget`, `RewearRule(s)` with defaults, `TripDayContext`, `Capsule`, `TripDayOutfit`, `TripPlan`, `PreviousVersion`, `ChecklistItem`, `PackingResult`, `OverflowExplanation`, `RewearConflict`, `TripRefinementRequest`, `TripRefinementOutput`, AI output models; all with the FD limits.
  - `domain/errors.py` (additive): `TRIP_START_DATE_REQUIRED`, `TRIP_DATES_INVALID`, `TRIP_TOO_LONG`, `TRIP_NOT_READY`, `REFINEMENT_OUT_OF_SCOPE`; `ITINERARY_UNPARSEABLE` message aligned with US-5.1.
  - `domain/bulk.py` (BR-BK1 to BK3), `domain/rewear.py` (BR-RW2), `domain/trip_checks.py` `combined_needs` and formality range (BR-TD2, TD3).
  - Tests: `tests/strategies/u4.py`; properties P8 (JSON round trips) and P9 (bulk); examples for each rule.
  - Done 2026-12-15: 39 example tests (`tests/unit/domain/test_u4_rules.py`). Notes for the Step 16 summary: budgets are the `BUDGETS` table in `domain/bulk.py` rather than a `LuggageBudget` model; on a formality conflict between places the more formal side wins (places carry no city, so FD BR-TD3's "destination wins" can't be applied); formality ranges come only from matched place types.
- [x] **Step 3: Capsule search** (BR-CA1 to CA8; U4-P5; NFR design section 3)
  - `domain/capsule.py`: candidates, lower bounds, search by size, cheap checks, re-wear backtracking, tie-break, limit parameter (default 200,000), uncovered needs.
  - Tests: P1, P2, P3; **P4 brute-force oracle** on small inputs (PBT-05); limit test with a small value; timing test (2 s, 14 days, 500 items); NFR-Q.5 sample closet test (U4-Q2).
  - Done 2026-12-15: 9 example tests (`tests/unit/domain/test_u4_capsule.py`, sample closet `tests/fixtures/u4/sample_closet.json`, 40 invented items; the 5-day carry-on capsule is 7 items with 5 bases) and 5 properties (`tests/unit/property/test_u4_capsule_props.py`; P2 checked by an independent assignment search). 500 items and 14 days: 0.13 s, strict rules included. Notes for the Step 16 summary: a per-category capacity bound (`enough`, from `rewear.max_wears`) skips splits before any combination is tried; a 50,000-step cap per feasibility check (`NODE_LIMIT`); a missing rain layer falls back to any owned outerwear (BR-CA8), so the validator in Step 5 must use the capsule's relaxed day needs.
- [x] **Step 4: Packing and overflow** (BR-PK1 to PK4, BR-OV1, OV2)
  - `domain/packing.py`: checklist, matrix, travel-day items, bulk total, distinct outfits, overflow with next size and best re-wear loosening.
  - Tests: P5, P6, determinism; examples for the US-6.1 and US-6.4 criteria; timing test with the validator (U4-P6).
  - Done 2026-12-15: `domain/packing.py` (`pack`, `overflow`, `best_rule_change`) and `capsule.capsule_bulk`, which re-runs the capsule search for each one-step loosening. 7 example tests (`tests/unit/domain/test_u4_packing.py`, including the 10-day winter personal-item case and the 100 ms timing) and properties P5, P6 and packing determinism. Note for the Step 16 summary: re-wear conflicts in a plan are reported in `rewear_conflicts`, never hidden.
- [x] **Step 5: Trip validator and day scope** (BR-TP3, BR-TR3 to TR5)
  - `domain/trip_checks.py`: `validate_trip` (ownership, allowed IDs, composition, weather, formality, re-wear, distinct bases); `named_days(feedback, days)`; `merge_changed_days`.
  - Tests: P7 (unchanged days identical after merge); hostile-output examples (unknown IDs, out-of-capsule IDs); day-scope examples.
  - Done 2026-12-15: names in code are `trip_problems`/`trip_validator`, `refinement_problems`, `named_days` and `merge_changed`. 12 example tests (`tests/unit/domain/test_u4_validator.py`) and property P7. Notes for the Step 16 summary: `TripChecks.excused` (from `capsule.excused_for`) skips only the formality ranges nothing owned meets; unmeetable weather needs need no excuse because U1's `check_weather_fit` already reports them as unmet needs. Unchanged days keep their earlier `changed_reason`, so P7 holds exactly; the page shows reasons only for `last_changed_days`.
- [x] **Step 6: Trip versions** (BR-PV1 to PV4)
  - `domain/trip_versions.py`: `save_new`, `restore`.
  - Tests: P10 (one previous version; restoring twice returns to the start).
  - Done 2026-12-15: `domain/trip_versions.py` (`save_new`, `restore`, and `used_item_ids` for BR-PV4). 5 example tests and property P10 (`tests/unit/domain/test_u4_versions.py`). Rule for Steps 12 and 13: `trip.itinerary` is always what the current plan was planned from, so a re-plan or refinement carries its new itinerary in the job payload and only `save_new` changes the trip; a failed attempt changes nothing.
- [x] **Step 7: Weather range method** (U4-P4; NFR design section 1)
  - `tools/weather.py` (additive): `get_weather_range(location, days, today)`: one forecast call and one historical call per city and range, stored under U1's per-day cache keys, with U1's fallbacks and labels. Existing methods unchanged.
  - Tests: one call per range (mocked HTTP), cache reuse by the per-day methods, fallback across the 16-day boundary.
  - Done 2026-12-15: `WeatherService.get_weather_range(location, days, today) -> dict[date, DailyWeather]` with private `_forecast_range` and `_typical_range`; existing methods unchanged. A day missing from the forecast falls back to typical weather on its own. The archive call spans all the days' 5-year windows in one request. 8 tests (`tests/unit/tools/test_weather_range.py`); U1's weather tests still pass.
- [x] **Step 8: Itinerary parsing** (BR-IT1 to IT7; U4-S3, S4)
  - `services/itinerary.py`, `agent/prompts/parse_itinerary.md`: fast model, structured output, no tools, delimited data; 14-day cut; travel days; PDF through `extract_pdf_text`.
  - Tests with the fake LLM: parse results, cut at 14, nothing found, start date rule, **injection layers 1 and 2**. Shared PDF test helper moved from `tests/unit/security/test_uploads.py` to `tests/support/pdf.py` (assumption 3).
  - Done 2026-12-15: `services/itinerary.py` (`check_itinerary_text`, `pdf_itinerary_text`, `ItineraryParser`, `draft_from` → `ItineraryDraft`). The prompt is `agent/prompts/trip.py` (`itinerary_prompt`), following the codebase's convention of prompts as Python modules rather than `parse_itinerary.md`. PDF text is cut to the 20,000-character itinerary limit. The start date is set only when all dated days agree; otherwise the dates are kept for review. 14 tests (`tests/unit/services/test_u4_itinerary.py`); `tests/support/pdf.py` now also writes several lines; upload tests import it and still pass.
- [x] **Step 9: Trip storage** (NFR design section 2; U4-R4, Q6)
  - `db/tables.py` (additive) `TripRow`; `db/trips.py` `TripRepository` with one transaction per write and index rows; `TripPlanSource` for U2 (`is_item_used` over current and previous, `upcoming_needs` over current days).
  - Tests: round trips, version swap in storage, index rows, unreadable content and format version, drafts write no index rows; stateful `PlanUsage` test (PBT-06).
  - Done 2026-12-15: `TripRow` in `db/tables.py`; `db/trips.py` `TripRepository` (`create`, `update_draft`, `start_planning`, `mark_failed`, `save_plan(trip_id, build)`, `restore_previous(trip_id, regap)`, `get`, `get_trip`, `summaries`, `ids_with_status`). **Deviation** (for the Step 16 summary): no `TripPlanSource` is registered. U3's `PlanRepository.is_item_used` and `upcoming_needs` already read every plan kind from the shared `plan_items` and `plan_needs` tables, so trip rows count through them; a second source would count trips twice. BR-ST4 holds and is tested. `db/plans.py` gains a public `replace_index` alias (additive). 12 example tests (`tests/unit/db/test_u4_trips.py`) and a stateful test (`tests/unit/property/test_u4_trips_stateful.py`).
- [x] **Step 10: Trip context** (BR-TW1 to TW3, BR-TD2, TD3; U4-P3; NFR design section 1)
  - `services/trip_context.py`: weather per city via Step 7; places de-duplicated, cache first, shared limiter, progress callback, generic guidance on failure; place norms (U3); combined needs per day.
  - Tests: fake clock and limiter, cached places skip the limiter, a failed place doesn't stop the job, travel-day combination.
  - Done 2026-12-15: `services/trip_context.py` (`TripContextBuilder.build`/`locations`/`weather`/`place_norms`/`refetch`, pure `day_contexts` and `refresh_weather`). Note for the Step 16 summary: a travel day's places are looked up in the destination city (the itinerary doesn't say which city a place is in), and places are de-duplicated by (place, city). 6 tests (`tests/unit/services/test_u4_trip_context.py`).
- [x] **Step 11: Prompts and use cases** (BR-TP1, TP2; U4-SC3, U4-P8)
  - `agent/prompts/trip.md`, `agent/prompts/refine_trip.md`; `agent/usecases.py` (additive) `trip`, `refine_trip` with empty `allowed_tools`; context builders: capsule only for `trip`, whole closet in compact `ClosetItemSummary` form for `refine_trip`.
  - Tests: empty tools; context contains only allowed items; user text only in the delimited block.
  - Done 2026-12-15: prompts and the `TRIP`/`REFINE_TRIP` configs (`U4_USE_CASES`) live in `agent/prompts/trip.py`, following U3's convention (prompts and configs as Python modules, registered by the container in Step 14) rather than `.md` files and edits to `agent/usecases.py`. Additive models `TripContextCity`, `TripContextPlace`, `TripContextDay` and `TripPlanningContext` (compact: no coordinates or fetch times). `services/trip_context.trip_ai_context` builds the context; the caller passes the capsule (planning) or the whole closet (refinement) in U3's `compact_items` form. 4 tests (`tests/unit/agent/test_u4_usecases.py`).
- [x] **Step 12: Services and the planning job** (FD flows F1, F2, F4 to F6; U4-R2 to R5; NFR design sections 1 and 2)
  - `services/packing.py` `PackingService`; `services/trips.py` `TripService` (`parse`, `save_draft`, `confirm`, `get`, `list`, `delete`, `replan`, `update_rules`, `refresh_weather`, `restore_previous`; `TRIP_NOT_READY`); `services/trip_job.py` handler with progress values 10, 30 to 59, 60, 70, 90, 100; last-good-plan behaviour; logging per U4-S5.
  - Done 2026-12-15 (tests in Step 15, as planned):
    - `services/trip_planning.py` holds `plan_outfits` (capsule → `trip` AI call with the validator), `finish_plan` (packing, needs, gaps), `trip_needs`, `weather_as_of` and `trip_log` (U4-S5: counts only). It replaces the planned `services/packing.py`, because packing is one pure call.
    - `services/trips.py` holds `TripService`: `parse`, `new_blank`, `save_draft`, `confirm`, `replan`, `update_settings` (the planned `update_rules`, also luggage), `view`, `get_trip`, `summaries`, `delete`, `refresh_weather`, `restore_previous`, and `run_planning`, the `plan_trip` handler body with payload `PlanTripPayload`. That replaces the planned `services/trip_job.py`.
    - `services/itinerary.py` gained `with_start_date`, `check_day_count` and `check_confirmed` (BR-IT3 to IT5).
    - `TripRepository` gained `replace_current` (weather refresh, no new version) and `delete`.
  - **Deviations** for the Step 16 summary:
    - The job runner has no last-failure hook, so a `planning` trip whose job ended `failed` is marked `failed` with the job's error code when it is next read (`view`, `get_trip`, `summaries`).
    - The trips list is newest first per BR-ST1; Step 9 had sorted it by start date.
- [x] **Step 13: Trip refinement** (FD flow F3; BR-TR1 to TR6)
  - `services/refinement.py` (additive) `refine_trip`: one call, merge, validate, day scope, one retry, then pack, gaps and version swap in one transaction.
  - Done: `TripRefinementService.refine_trip` and `refinement_checks` added to `services/refinement.py` (a separate class, because U3's `RefinementService` has no trip or closet repository). The context is the whole non-deleted closet plus the named days; the feedback goes in user data only. An `OUT_OF_SCOPE` problem that survives the retry becomes `REFINEMENT_OUT_OF_SCOPE`; any other invalid answer stays `LLM_OUTPUT_INVALID`; the saved plan is kept either way. Packing and gaps re-run through `finish_plan` with `last_changed_days`, and `save_plan` swaps versions in one transaction. Deviations: (1) `refinement_problems` now judges per-day rules on the changed days only, with re-wear and variety still on the whole merged plan, so an unchanged day holding an item deleted since (or weather refreshed since) can't force changes outside the feedback's scope; (2) the re-wear rules are the trip's own unless the saved plan already needed them relaxed (then free), and the variety target is the lower of the capsule's target and the saved plan's. Service tests come with Step 15, after the wiring.
- [x] **Step 14: Wiring** (NFR design logical-components section 3)
  - `container.py`, `main.py`, `NAV`: services, repository, `TripPlanSource` registration, job handler, use cases, routes; `/trips` placeholder replaced.
  - Done 2026-12-15: `container.py` registers `U4_USE_CASES` and the `plan_trip` handler (`TripService.run_planning`, payload `PlanTripPayload`), and builds `trip_store` (`TripRepository`), `trips` (`TripService`, enqueuing through the runner) and `trip_refinement` (`TripRefinementService`). Deviations: (1) no `TripPlanSource` is registered: `TripRepository` writes the shared plan index rows that U3's `PlanRepository` (already registered as usage and needs source) reads, as recorded in Step 10; (2) routes, `main.py` and the `/trips` page come with Steps 17 and 18: `add_placeholders` runs last, so the real `/trips` route replaces the placeholder with no change to `NAV`, which already lists Trips. U1's `test_startup_requeues_running_and_purges_old_rows` planted a `plan_trip` job on the basis that it had no handler yet; it now checks the requeue on the built container before the runner starts. Full suite: 1047 passed.
- [x] **Step 15: Service and job tests** (U4-Q1, Q3, Q4, S4)
  - The **10 sample itineraries** (`tests/fixtures/itineraries/`, invented; 2 built as PDFs in code) run end to end with the fake LLM: every day has an outfit, every used item packed and nothing else (NFR-Q.4); weather fit per day (NFR-Q.2); closet faithfulness (NFR-Q.3).
  - Job tests: progress values, failure keeps the last good plan, interrupted job restarts, re-wear change re-plans, deleted item shows "Re-plan".
  - Refinement tests: named day only, trip-wide feedback, unknown item twice keeps the plan, packing re-synced (US-8.3).
  - **Injection layer 3**: hostile AI output rejected in planning and refinement.
  - Done 2026-12-15: `tests/unit/services/test_u4_trips.py` (31 tests) on a real container (`tests/support/u4_app.py`): `U4Network` (15 invented cities, each with its own climate; multi-day forecasts; archive), the 40-item sample closet, and `SolvingLLM`, a fake AI that captures the engine's validator and answers with an assignment the real validator accepts (scripted replies come first, for hostile output). The 10 invented itineraries in `tests/fixtures/itineraries/` (2 to 14 days, 4 multi-city, 3 with travel days, 1 undated, 2 run as PDFs) each plan end to end: every day has an outfit, the checklist is exactly the used items (NFR-Q.4), every outfit fits its day's weather (NFR-Q.2), every item is owned (NFR-Q.3), one `trip` call. Job tests: progress 10, 30 to 59, 60, 70, 90, 100; a failed re-plan keeps the last good plan and "Try again" works; a temporary failure is retried after the back-off; a job running at shutdown restarts; a re-wear change re-plans with no weather or place calls; a deleted item stays shown until re-planned. Refinement: a named day only, trip-wide feedback, out-of-scope changes and an unknown item twice keep the plan, one bad answer is corrected, no refinement or settings change while planning, packing re-synced, the whole closet offered, the feedback only in user data. Other flows: unreadable parse gives an empty review page, start date and city checks, weather refresh lists days that no longer fit (no re-plan, no new version), restore swaps versions, list order and delete, and no user text in logs or the database (U4-S5).
  - **Bug found and fixed** (`domain/capsule.py`): the capsule search hung (minutes) on the sample closet when tops may not repeat or must rest and an outer layer is needed every day. Causes: (1) `enough` ignored the variety target, so splits such as "2 tops, 2 bottoms, 1 dress" passed although they can't give 5 different bases when tops can't repeat, and every set in them failed one by one; (2) sets that look possible but clash on rest days ran each check to its 50,000-step limit; (3) free-repeat shoes and coats were tried in every combination. Fixes: `enough` takes the target (different separates bases are at most the pairs and at most the wears either side allows); `split_possible` checks each split once with idealized items that fit every day, an exact rule-out since real items have fewer options; free-repeat shoes and coats try one fitting item; per-check limit 5,000 steps and a 300,000-step budget per selection (`limit_reached` if spent; the AI's answer is still validated). The case that hung now takes 7 ms; the 7-day re-plan 0.07 s (was 11.6 s). Regression test `test_sample_closet_strict_rules_are_fast_and_exact`; the brute-force oracle (P4) still passes.
  - U1's forecast cache (3 hours) also applies to "Refresh weather": a refresh within 3 hours of planning returns the same numbers. Kept as U1's freshness policy; noted for the Step 16 summary.
  - Full suite: 1078 passed, plus the regression test.
- [x] **Step 16: Business logic and storage summaries**
  - `aidlc-docs/construction/u4-trip-packing-refine/code/business-logic.md` and `storage.md`.
  - Done 2026-12-15: both written, with the rule-to-function map, the job's progress and failure behaviour, how a refinement ends, and every deviation recorded in Steps 2 to 15 (section 5 of `business-logic.md`).
- [x] **Step 17: JSON routes and tests** (US-5.1 to 5.3, 5.7, 6.3, 8.1)
  - `api/routes/trips.py`: parse, draft, confirm, get, list, delete, re-plan, rules, refresh weather, refine, restore. Origin check, body limits (PDF route 5 MB), `ensure_ai_allowed` on AI routes.
  - Tests: error codes and messages, limits, Origin, `TRIP_NOT_READY`.
  - Done 2026-12-15: `api/routes/trips.py` under `/api/trips`: `POST /parse` (text), `POST /parse-pdf` (multipart; gates checked before the upload is read; `PDF_BODY_LIMIT` registered in `main.py` by the new `add_trips` extension), `POST ""` (blank draft), `GET ""`, `GET /{id}` (trip with its live job; `unreadable` and `can_replan` when its content can't be read), `PUT /{id}/draft`, `POST /{id}/confirm` (202), `POST /{id}/replan` (202), `PUT /{id}/settings` (re-wear and luggage; 202 when it re-plans, 200 on a draft), `POST /{id}/refresh-weather`, `POST /{id}/refine`, `POST /{id}/restore`, `DELETE /{id}` (204). The planned "rules" route is `settings`, matching `update_settings`. `TripService` gained a public `require_ai_allowed`. The AI gates run inside the services, as in U3. 14 tests (`tests/integration/test_u4_api.py`, helper `tests/integration/u4_support.py`): full life cycle with the app's own job runner, PDF upload, every error code with the catalog's message (`PDF_NO_TEXT`, `PDF_TOO_LARGE`, `BODY_TOO_LARGE`, `VALIDATION_ERROR`, `PRIVACY_NOTICE_REQUIRED` before any upload is read, `TRIP_START_DATE_REQUIRED`, `TRIP_DATES_INVALID`, `CITY_NOT_FOUND` with its field, `TRIP_NOT_READY` on five routes while a job is queued, `REFINEMENT_OUT_OF_SCOPE`, `PLAN_NOT_FOUND`, `NOT_FOUND`), and Origin refusals. Integration folder: 200 passed.
- [x] **Step 18: Pages** (FD frontend-components; U4-U1 to U4)
  - `web/routes/trips.py`, `web/templates/trips/` (list, new, review, trip page with job progress, day cards, checklist, matrix, Buy before you go, packing rules, refine box, previous-version view and restore, "Jump to" bar). `data-testid` on every interactive element; no inline scripts.
  - [x] Day-card layout follow-up: place the day number and date above each card's left edge. Checked all five rendered headings and jump targets in the multi-city fixture. Trip-page and vendored-asset tests passed (20 tests).
  - [x] Add a short vertical connector near the left edge between consecutive day cards. Trip-page and vendored-asset tests passed (20 tests).
  - [x] Remove the weather timestamp and visible section heading above the trip day cards. Verified the rendered page and passed 20 focused tests.
  - [x] US-8.4. Persist a validated one-item same-category swap through the trip version transaction and recompute packing and gaps.
  - [x] US-8.4. Add accessible Edit links and a server-rendered chooser to the trip pages.
  - [x] US-8.4. Replace the visible Edit label with a pencil icon. Verified that the links retain their accessible names. All 22 focused tests passed.
  - [x] US-8.4. Open the same-category chooser as a dialog on the trip page with the standalone form as a fallback.
  - [x] Verified the dialog's HTML responses and successful save in integration tests. Confirmed the live chooser returns HTTP 200 after restarting ClosetCast.
  - [x] US-8.4. Verified the swap, invalid and stale requests, and restore. Property tests cover preserving the outfit size and the other item positions. The 188 focused tests, Ruff and strict mypy passed.
  - Done: `web/trip_views.py` (view models and form parsing, no AI or network), `web/routes/trips.py` (`TripPages`, `build_trips_router`; replaces the `/trips` placeholder), templates `trips/` (list, new, review, plan, progress, unreadable, macros). The web PDF route `/trips/parse` gets the PDF body limit. Progress partial sends `HX-Refresh` when planning ends. Deviation: gaps are shown once in the trip-level "Buy before you go" section; day cards show the uncovered notes. Full suite: 1093 passed; ruff and mypy strict clean.
- [x] **Step 19: Page tests** (U4-P7, U4-U1 to U3)
  - HTML checks on every page (alt, labels, one `h1`, `lang`), security headers, timing tests (trips list with 50 trips, saved 14-day trip, review page in 1 s or less), progress polling partial.
  - Done: `tests/integration/test_u4_pages.py`, 16 tests: paste, review, confirm and the trip page; refine, previous version and restore; "Save and re-plan" with the progress partial (runner paused, then `HX-Refresh` once done); form errors keep the page; refresh weather marks days; delete; PDF upload; new-trip errors; add, remove and save days, 14-day cap; undated itinerary needs a start date; typing days by hand; privacy notice first; escaping; security headers; unreadable trips; speed with 50 trips and a 14-day trip (list, trip, review and new pages under 1 s). Every full page passes `check_page`.
- [x] **Step 20: API and frontend summaries**
  - `code/api.md` and `code/frontend.md`.
  - Done: both written and checked against the code (routes, status codes, list order, body limits, the gaps deviation).
- [x] **Step 21: Live test modules** (U4-P1, U4-Q1, U4-Q5, U4-S4; NFR design section 7)
  - `tests/live/test_u4_timing.py` (7-day, 2-city trip 5 times with real weather and places; parsing and refinement timing), `tests/live/test_u4_scenarios.py` (5 AI-judged scenarios and the adversarial itinerary with fixed weather), `tests/live/u4_support.py`. No prompt or response text printed.
  - Done: `tests/live/u4_support.py`, `test_u4_timing.py` (5 runs of an invented 7-day Barcelona and Valencia itinerary with the real network and clock, a fresh database per run; parse, plan and refine medians, tokens, day and place counts; about 15 to 30 OpenAI calls), `test_u4_scenarios.py` (the 10 samples, the 5 AI-judged scenarios as facts computed in code, the adversarial itinerary; fake weather and fixed clock; about 27 to 54 calls). Skipped unless `RUN_LIVE_TESTS=1`. Dry-run with the fake AI: the 10 samples planned with no problems and every scenario printed its facts; no OpenAI call made. One deviation from NFR design section 7: two modules instead of one `test_u4_live.py`, as the plan lists.
- [x] **Step 22: Documentation**
  - README: trip features, "How to run" checked for trips, how to run the U4 live modules; `code/README.md`: story, rule and property map.
  - Done: README (Trips row in "What works today", itinerary and trip places under External services, U4 live checks with call counts, repository structure). `code/README.md` with the story, property (P1 to P10, stateful) and rule maps. Mapping found no trip test for US-6.5, so `test_missing_clothes_become_gaps_on_the_trip` was added to `tests/unit/services/test_u4_trips.py`. The privacy notice already lists itinerary text; trip places use the existing Nominatim disclosure (U4-S6).
- [x] **Step 23: Quality gate**
  - ruff, format check, `mypy --strict`, all tests with the `ci` profile, coverage limits and `pip-audit`. Fix anything that fails and record the results.
  - Done 2026-12-15, the CI commands run locally: ruff check passed; format check passed (283 files); `mypy --strict src tests` passed (281 files); `HYPOTHESIS_PROFILE=ci pytest --cov` 1110 passed, 13 deselected (live), 7 min 41 s; coverage 96.9% overall (limit 60%), `domain/` 98% and `tools/` 96% (limit 80%); `pip-audit --strict` found no known vulnerabilities. U4 modules: 92% to 99% each. Nothing failed, so nothing needed fixing.
- [x] **Step 24: Try it for real** (Checkpoint 4) — done 2026-12-15: live runs all passed (`code/live-results.md`; 5 scenarios judged Pass by May Wu and Katherine Yang); 7 browser checks passed (`code/browser-check-results.md`)
  - Live runs with the OpenAI key from `.env`: timing, the 10 sample itineraries once each, the AI-judged scenarios and the adversarial run. **Before running, the expected number of AI calls is shown and Emma Dai's go-ahead is asked**, because it costs credits.
  - Browser checks by Emma Dai with the port **Private**: journey J3 (multi-city trip end to end), a two-city travel day, over-budget luggage, re-wear change, refinement of one day, previous version and restore, a deleted item after saving.
  - Records in `code/browser-check-results.md` and `code/live-results.md` without keys, prompts, responses or photos; the timezone used is recorded; nothing is marked passed without Emma Dai's confirmation, and teammates judge the AI-judged scenarios.

---

## 3. Extension Compliance Planned

| Rule | Where |
| --- | --- |
| PBT-01 | Properties P1 to P10 mapped to Steps 2 to 6 and 9; listed in Step 22 |
| PBT-02, 03, 04, 05 | Round trips (2, 9), invariants (3, 4, 5), idempotence (6), oracle (3) |
| PBT-06 | Stateful `PlanUsage` test (9) |
| PBT-07, 08, 09 | `tests/strategies/u4.py` (2); U1's Hypothesis profiles |
| PBT-10 | Example tests beside every property test |
| SECURITY-03 | Log lines without user text (12, 15) |
| SECURITY-05, 08 | Limits, Origin and body limits on U4 routes (17, 19) |
| SECURITY-11 | Injection layers (8, 11, 15), bounded search (3), shared limiter (10) |
| SECURITY-12 | Invented fixtures; no keys or personal data in records (15, 21, 24) |
| SECURITY-13, 15 | Strict models, fail closed, last good plan, single transaction (5, 9, 12, 13) |
| SECURITY-10 | No new dependency (Step 1 adds `tzdata` on Windows only, pinned); `pip-audit` (23) |
| SECURITY-01, 04, 09, 14 | Unchanged from U1; headers tested on U4 pages (19) |
| SECURITY-02, 06, 07 | N/A |

## 4. Scope

24 steps, 14 stories. If time runs short, follow the cut order in `unit-of-work.md`: trip planning and packing are on the critical path and are not cut; the previous-version view (Step 18 part) and weather refresh would go first, with the team's agreement.
