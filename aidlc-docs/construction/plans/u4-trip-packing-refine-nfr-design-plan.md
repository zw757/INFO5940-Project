# NFR Design Plan: U4 Trip, Packing & Trip Refinement

**Stage**: CONSTRUCTION - NFR Design (U4)
**Unit**: U4 Trip, Packing & Trip Refinement (owner: Emma Dai)
**Inputs**:
- U4 NFR requirements (approved 2026-12-15T00:15:42Z) and functional design (approved 2026-12-14T23:57:43Z);
- U1, U2 and U3 NFR design;
- the code on `main` (`d28a530`). Already there:
  - `JobRunner` with `PLAN_TRIP` (concurrency 1, 3 attempts), progress as a number 0 to 100 (`update_progress`), re-queue at startup;
  - U3's `PlanRepository` pattern: one row per plan with `format_version` and checked JSON `content`, plus the shared index tables `plan_items` and `plan_needs` keyed by `plan_kind`;
  - one Nominatim `MinIntervalLimiter` shared through `PlaceLookup` ("U4 uses the same limiter"), `CacheRepository`, the shared HTTP client;
  - `ContextBuilder`, `AgentEngine`, `UseCaseRegistry`, U2 `GapService` and `PlanSources`, U3 `check_composition` and the compact `ClosetItemSummary`;
  - a hand-built test PDF helper in `tests/unit/security/test_uploads.py`.

**Extensions in force**: Security Baseline (enabled), Property-Based Testing (enabled, full)

---

## Part A: Category Review

| Category | Pattern already decided | Still open |
| --- | --- | --- |
| Resilience | U1 timeouts, retries, job attempts and re-queue; last good plan kept on failure (U4-R2); one transaction per save; labeled fallbacks for weather and places (U4-R7) | Where the last good plan lives while a new one is planned: **Q2**. Unreadable saved trips: **Q6** |
| Scalability | Not applicable: one local user, trips up to 14 days, one planning job at a time | None |
| Performance | Capsule only in the planning call; one Open-Meteo call per city and date range; capsule search limit of 200,000 (U4-P3 to P6) | How the capsule search is organized: **Q4**. Place lookups inside the job: **Q5** |
| Security | U1 middleware, delimited user data, no tools, strict output models, logging rules (U4-S1 to S8) | None beyond U4-S4's tests, designed below |
| Logical components | U1 to U3 components listed above. No new queue, cache, circuit breaker or library | Trip storage: **Q1**. Job progress steps: **Q3**. Live measurement: **Q7** |

### Assumptions (tell Claude if any is wrong)

1. U4 registers **one** `PlanUsage` and **one** `PlanNeedsSource` with U2's `PlanSources`, reading the shared `plan_items` and `plan_needs` tables with `plan_kind = "trip"`. Draft trips write no index rows.
2. The `plan_trip` job handler runs the pure steps (capsule, validator, packing) on the event loop: they take 2 s or less in the worst case and the app has one user.
3. Test PDFs (2 of the 10 sample itineraries) are built in code by the same hand-built writer U1's tests use, moved to a shared test helper. No binary PDFs are committed and no PDF library is added.
4. Each U4 request or job writes one log line at the end with the U4-S5 fields, following U3's logging helper.
5. "Refresh weather" (FD F5) is a normal request without the AI, within U1's 60 s deadline. It updates the stored weather in one transaction.

---

## Part B: Checklist

- [ ] B1. Analyze answers; create a clarification file if any answer is unclear (answers received 2026-12-15; follow-up FQ1 in `u4-trip-packing-refine-nfr-design-clarification-questions.md`)
- [ ] B2. Check the decisions against earlier documents; list and apply needed updates
- [ ] B3. `nfr-design-patterns.md`: planning job pipeline and progress, last-good-plan pattern, capsule search, place lookups in the job, refinement merge and retry, storage and transactions, prompt-injection defenses, logging, measurement harness, testing seams
- [ ] B4. `logical-components.md`: U4 components, locations, interfaces, startup wiring, shared-file changes (U4 PR and the separate timezone PR)
- [ ] B5. Validate diagrams; Security Baseline and PBT compliance summary; present the completion message

---

## Part C: Questions

Write the letter after each `[Answer]:` tag. The recommended option comes first and is only a suggestion.

## Question 1 (Logical components: storing trips)
How should trips be stored?

A) **(Recommended)** Follow U3's pattern. One `trips` row per trip with plain columns for what lists need (`title`, `start_date`, `end_date`, `luggage`, `status`, `job_id`, `error_code`, `format_version`, timestamps) and checked JSON columns for the rest. Items used and day needs go into the **shared** `plan_items` and `plan_needs` tables with `plan_kind = "trip"`, written in the same transaction.

B) Fully split tables (trip days, outfits, outfit items, checklist rows). More tables and code for data that is always read whole.

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 2 (Resilience: keeping the last good plan)
U4-R2 says a working plan stays visible while a re-plan runs or after it fails. How is that stored?

A) **(Recommended)** Two JSON columns on the trip row. `itinerary` holds the confirmed days and settings to plan from (luggage, re-wear rules). `plan` holds the last good plan (outfits, packing, gaps, weather snapshot), or is empty before the first success. A job writes `plan` **only on success**, in one transaction with the index rows. Re-wear and luggage changes update `itinerary` and enqueue the job; the page shows the old `plan` with a "Re-planning…" banner, or "Planning failed" with "Try again".

B) A separate table of plan versions, keeping every version. More than needed; only the latest is kept (D16).

C) Other (please describe after [Answer]: tag below)

[Answer]: default is the last good plan but if the user wants to look up for the most recent version theres an option for that as well

## Question 3 (Logical components: progress steps)
U1's job progress is a number from 0 to 100. The trip page shows named steps.

A) **(Recommended)** No U1 change. The handler sets fixed values: 10 "Checking weather", 30 "Looking up places", 60 "Choosing what to pack", 70 "Planning outfits", 90 "Packing", 100 done. The page turns the number into the step name. Inside "Looking up places", progress moves from 30 to 59 as places finish.

B) Add a `step` text field to U1's job model (a shared-contract change).

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 4 (Performance: how the capsule search runs)
The search must find the smallest capsule, stay deterministic, and stop at 200,000 checks (U4-P5).

A) **(Recommended)**
1. **Lower bounds first**: from the days and re-wear rules, compute the fewest tops, bottoms, dresses, shoes and outerwear any valid capsule needs (for example, 5 days with tops "after 2 days" need at least 3 tops), and start the search at that size.
2. **Search by total size**: for each size, try the ways to split it across categories, then each category's combinations in rank order (`itertools.combinations`).
3. **Check each candidate**: cheap checks first (every day has a fitting item per slot, enough distinct bases), then the re-wear assignment by backtracking over days.
4. **Limit**: every candidate checked counts toward 200,000.

The brute-force oracle test compares the result on small inputs.

B) Plain search by size without lower bounds. Simpler, but it wastes checks on sizes that can't work.

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 5 (Performance: place lookups inside the job)
With every place looked up (Q2 = B in NFR Requirements), a trip could wait a minute or more on Nominatim.

A) **(Recommended)** Inside the job:
- Remove duplicate places across days, then check the cache for each before waiting for the limiter.
- Look up the rest one after another through the shared limiter; progress shows "Looking up places (12 of 40)".
- A failed lookup gives generic guidance for that place, and the job continues.
- Place results are saved to the cache as they arrive, so an interrupted job doesn't repeat them.

B) Look up places when the user confirms the itinerary, before the job starts, so the browser waits.

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 6 (Resilience: a saved trip that can't be read)
If a later code change makes an old trip's JSON unreadable, what happens?

A) **(Recommended)** Same as U3 (U3 NFR Design Q2 = A): the row stores `format_version`. An unreadable trip shows "This trip can't be displayed. Plan it again." with "Re-plan this trip" if its `itinerary` can still be read. It is logged with its ID only. The trips list still shows its title and dates. Nothing is deleted automatically.

B) Show the generic error page.

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 7 (Performance and quality: live measurement)
U4-P1 needs the median of 5 live runs; U4-Q1, U4-Q5 and U4-S4 need live scenarios.

A) **(Recommended)** A live test module (`@pytest.mark.live`, `RUN_LIVE_TESTS=1`) with a fixed synthetic closet and profile and invented itineraries:
- **Timing**: a 7-day, 2-city itinerary planned 5 times with **real** weather and places (they are part of the 90 s), printing the median and the time per step (weather, places, AI, packing), token counts and place count. Parsing and refinement are timed the same way.
- **AI-judged scenarios and the adversarial itinerary**: **fixed, injected** weather (as U3 NFR Design Q6 = A), so the conditions are repeatable.
- No prompt or response text is printed or recorded.

B) Time trips by hand in the browser.

C) Other (please describe after [Answer]: tag below)

[Answer]: A
