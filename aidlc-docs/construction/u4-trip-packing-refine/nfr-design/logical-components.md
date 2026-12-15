# Logical Components: U4 Trip, Packing & Trip Refinement

**Stage**: CONSTRUCTION - NFR Design (U4)
No new queue, cache, circuit breaker or library. U4 adds domain functions, services, one repository, one table, a job handler, routes and pages on top of U1 to U3.

## 1. New Components

| Component | Location | Interface | Notes |
| --- | --- | --- | --- |
| Bulk and budgets | `domain/bulk.py` | `bulk(item) -> float`, `BUDGETS` | BR-BK1 to BK3 |
| Re-wear rules | `domain/rewear.py` | `can_wear(rule, last_day, day) -> bool`, `conflicts(outfits, rules)` | BR-RW2 |
| Capsule search | `domain/capsule.py` | `select_capsule(days, items, budget, rules, *, limit=200_000) -> Capsule` | Section 3 of the patterns |
| Packing | `domain/packing.py` | `pack(outfits, items, budget, rules) -> PackingResult`, `overflow(...)` | BR-PK, BR-OV |
| Trip checks | `domain/trip_checks.py` | `combined_needs(weathers)`, `validate_trip(outfits, days, allowed_ids, rules) -> list[Issue]`, `named_days(feedback, days)` | BR-TD2, BR-TP3, BR-TR4 |
| Trip versions | `domain/trip_versions.py` | `save_new(state, plan) -> state`, `restore(state) -> state` | BR-PV1 to PV3; pure, for P10 |
| Trip models | `domain/models.py` (additive) | FD entities | No changes to existing models |
| Itinerary parsing | `services/itinerary.py` | `parse(text, start_date) -> ParsedItinerary` | Fast model, structured, no tools |
| Trip context | `services/trip_context.py` | `for_trip(itinerary) -> list[TripDayContext]` | Weather per city and range, places through `PlaceLookup` |
| TripService | `services/trips.py` | `parse`, `save_draft`, `confirm`, `get`, `list`, `delete`, `replan`, `update_rules`, `refresh_weather`, `restore_previous` | Orchestrates; enforces `TRIP_NOT_READY` |
| PackingService | `services/packing.py` | `capsule(...)`, `pack(...)`, `gaps(...)` | Wraps domain functions and U2 `GapService` |
| Plan-trip job | `services/trip_job.py` | `handle(job, payload, report_progress)` | Registered for `JobType.PLAN_TRIP` |
| Trip refinement | `services/refinement.py` (additive) | `refine_trip(trip_id, feedback)` | Section 4 of the patterns |
| Trip repository | `db/trips.py` | `get`, `list`, `save_draft`, `save_itinerary`, `save_plan` (version swap), `restore`, `set_status`, `delete`; `TripPlanSource` (`is_item_used`, `upcoming_needs`) | One transaction per write, index rows included |
| Trip table | `db/tables.py` (additive) | `TripRow` | Columns in patterns section 2 |
| Use cases and prompts | `agent/usecases.py` (additive), `agent/prompts/trip*.md` | `trip`, `refine_trip`, `parse_itinerary` | Empty `allowed_tools` |
| Routes and pages | `web/routes/trips.py`, `web/templates/trips/` | FD frontend pages | Origin check, body limits, `ensure_ai_allowed` |

## 2. Reused Components

`JobRunner` and `JobRepository` (U1), `AgentEngine`, `LLMClient`, `UseCaseRegistry` (U1), `ContextBuilder` and `extract_pdf_text` (U1), `WeatherService` (plus the additive range method) and `CacheRepository` (U1), `PlaceLookup` with the shared Nominatim limiter (U3), place norms (U3), `check_composition` (U3), `check_weather_fit` (U1), `ClosetItemSummary` and ranking (U2), `GapService` and `PlanSources` (U2), `rating_form` and `to_buy_card` macros (U2/U3), U3 logging helper.

## 3. Wiring and Startup

```text
container:
  trips_repo   = TripRepository(db)
  packing      = PackingService(gaps)
  trip_ctx     = TripContext(weather, places, place_norms, clock)
  trips        = TripService(trips_repo, itinerary_parser, job_runner, packing, clock)
  refinement   += refine_trip(engine, trips_repo, closet, packing)
  plan_sources.add_usage(TripPlanSource) ; plan_sources.add_needs(TripPlanSource)
  job_runner.register(PLAN_TRIP, PlanTripPayload, trip_job.handle)
  use_cases.register(trip, refine_trip)
startup: tables created -> job runner re-queues running jobs -> runner starts
```

Text alternative: the container creates the trip repository, packing service, trip context builder and trip service; adds `refine_trip` to the refinement service; registers the trip plan source with U2's plan sources, the `plan_trip` job handler and the two use cases. At startup, tables are created, running jobs are re-queued, then the runner starts.

## 4. Shared Files (team review)

| Pull request | Files |
| --- | --- |
| **Timezone** (first, separate, after all sign-offs) | `config.py`, `domain/clock.py`, `container.py`, `.env.example`, time display helper, `pyproject.toml` (`tzdata`, Windows only), U1 BR-F1 |
| **U4** | `tools/weather.py` (additive `get_weather_range(location, days, today)`: one call per range, same per-day cache keys and fallbacks), `container.py`, `db/tables.py`, `domain/models.py`, `domain/errors.py`, `services/refinement.py`, `agent/usecases.py`, `main.py` and `NAV`; the PDF test helper moved from `tests/unit/security/test_uploads.py` into a shared test helper |

All changes are additive; existing signatures, protocols and model fields stay the same.
