# NFR Design Patterns: U4 Trip, Packing & Trip Refinement

**Stage**: CONSTRUCTION - NFR Design (U4)
**Decisions applied**: U4 NFR Design plan Q1 and Q3 to Q7 = A; Q2 as answered, clarified by FQ1 = A (one previous version); assumptions 1 to 5. Builds on U1 to U3 NFR design, which applies unchanged unless stated.

---

## 1. Planning Job Pipeline (U4-P1, U4-R1 to R4, Q3, Q5)

The `plan_trip` job handler runs fixed steps and reports progress with U1's number (no U1 change, Q3):

| Progress | Step shown | Work |
| --- | --- | --- |
| 10 | Checking weather | One Open-Meteo call per city and date range (forecast and historical separately), cache first (U4-P4). U1's `WeatherService` fetches one day per call today, so U4 adds an **additive** range method that makes one call and stores each day under U1's existing per-day cache keys; the per-day methods are unchanged |
| 30 to 59 | Looking up places (n of N) | Places de-duplicated, cache first, then the shared Nominatim limiter one by one; each result cached as it arrives; failures give generic labeled guidance (Q5) |
| 60 | Choosing what to pack | `select_capsule` (section 3) |
| 70 | Planning outfits | One `trip` use case call, no tools, one validation retry (BR-TP3) |
| 90 | Packing | `pack`, gaps via U2 `GapService` |
| 100 | Done | Save (section 2) |

```mermaid
flowchart LR
    W[Weather 10] --> P[Places 30 to 59]
    P --> C[Capsule 60]
    C --> A[AI outfits 70]
    A --> V{Valid?}
    V -- retry once --> A
    V -- yes --> K[Pack and gaps 90]
    K --> S[Save in one transaction 100]
    V -- still invalid --> F[Attempt fails; job retries]
```

Text alternative: the job checks weather, looks up places, chooses the capsule, asks the AI for outfits (retrying once if the checks fail), packs and finds gaps, then saves everything in one transaction. If the AI output is still invalid, the attempt fails and U1's job retries apply.

- Interrupted job: re-queued at startup and restarted from the first step; weather and places come from the cache (U4-R3).
- The page polls the job every 2 s with HTMX and maps the number to the step name (U4-U1).

## 2. Storage, Versions and Transactions (Q1, Q2, FQ1, Q6)

**Trip row** (U3's pattern): plain columns `id`, `title`, `start_date`, `end_date`, `luggage`, `status` (draft, planning, ready, failed), `job_id`, `error_code`, `format_version`, `created_at`, `updated_at`; checked JSON columns:

| Column | Holds | Written when |
| --- | --- | --- |
| `itinerary` | The confirmed (or draft) days and settings to plan from | Review confirmed; re-wear or luggage changed |
| `plan` | The **current** plan: outfits, packing, gaps, weather snapshot, `last_changed_days` | Only when planning, refinement or restore **succeeds** |
| `previous` | The **one previous version**: its itinerary, its plan and `saved_at` (FQ1 = A) | When `plan` is replaced |

**Last-good-plan pattern** (Q2): a job or refinement never touches `plan` until it succeeds. While a re-plan runs, the page shows `plan` with "Re-planning…"; after a failure, `plan` with "Planning failed" and "Try again". A draft that never succeeded shows the job status only.

**Version swap** (BR-PV1 to PV3), in **one transaction** with the index rows:
- Save a new plan: `previous` ← the old (`itinerary`, `plan`) if `plan` existed; `plan` ← new.
- Restore: swap (`itinerary`, `plan`) with `previous`, recompute gaps, refresh index rows. Restoring twice returns to the start (P10).

**Index rows** (assumption 1): shared `plan_items` gets every item in `plan` or `previous` (`plan_kind = "trip"`); shared `plan_needs` gets the current plan's days only. Drafts write none.

**Unreadable content** (Q6): if `format_version` differs or a JSON column fails its model, the page shows "This trip can't be displayed. Plan it again." with "Re-plan this trip" when `itinerary` still reads; the list still shows title and dates from plain columns; the trip ID alone is logged; nothing is deleted. An unreadable `previous` only hides "View previous version".

## 3. Capsule Search (U4-P5, Q4)

1. **Candidates**: per category, the top 10 ranked items (U2 ranking) that fit at least one day's slot.
2. **Lower bounds**: for each slot category, the fewest items any valid capsule needs given the days that need it and the re-wear rule: with "after N days" and D days needing the slot, at least `min(N, D)`; with "never", D; with "free", 1. Bases add the distinct-bases bound: tops × bottoms + dresses ≥ days (or the closet's maximum).
3. **Search by total size** from the sum of lower bounds upward. For each size, splits across categories in a fixed order, then `itertools.combinations` of each category's candidates in rank order.
4. **Checks, cheapest first**: every day has a fitting item for each slot; enough distinct bases; then a re-wear assignment by backtracking over days (most constrained day first).
5. **Tie-break** within the first feasible size: lowest bulk, then best ranks, then lowest IDs (BR-CA6).
6. **Limit**: each candidate checked counts toward 200,000; at the limit the best feasible capsule so far is kept and a warning with the count is logged. With no feasible capsule, the uncovered-needs path applies (BR-CA8).

The order is fixed, so the result is deterministic (P3). The oracle test (P4) runs a plain brute force over all subsets on small inputs and compares size and bulk.

## 4. Refinement Merge and Retry (BR-TR2 to TR5)

- The AI returns only changed days. Code copies the current plan, replaces those days, and validates the **merged** plan (ownership, composition, weather, formality, re-wear across all days).
- Day scope: a small pure function finds day references in the feedback ("day 2", weekday names, dates in the trip); if any are found and other days changed, the attempt is rejected.
- One corrective retry with the specific problem; then the error is shown and the current plan is kept. On success: pack, gaps, version swap, all in one transaction.

## 5. Prompt-Injection Defenses (U4-S3, U4-S4)

| Layer | Pattern |
| --- | --- |
| Input | Itinerary, PDF text and feedback are passed as one delimited user-data block; the system prompt says the block is data. Field limits apply to everything parsed |
| No tools | `trip`, `refine_trip` and parsing have empty `allowed_tools`; the AI can't fetch or act |
| Output | Strict Pydantic models; IDs must be in the capsule (planning) or the closet (refinement); explanations are length-limited and rendered with autoescaping |
| Tests | CI tests for each layer with the fake LLM returning hostile output; one live adversarial run (section 7) |

## 6. Logging (U4-S5)

One line per request or job, via U3's logging helper: use case, outcome, error code, latency, per-step times for jobs, token counts, retry flag, day count, place count, item counts, capsule checks used. Never itinerary text, cities, places, activities, feedback, explanations or prompts.

## 7. Measurement Harness (U4-P1, U4-Q1, U4-Q5, U4-S4; Q7)

A live module `tests/live/test_u4_live.py` (`@pytest.mark.live`, `RUN_LIVE_TESTS=1`) with a fixed synthetic closet and profile and invented itineraries:
- **Timing**: a 7-day, 2-city itinerary planned 5 times with real weather and places; prints the median, per-step times, token counts and place count. Parsing and refinement timed the same way.
- **Scenarios**: AI-judged scenarios and the adversarial itinerary use a fake weather service with fixed conditions.
- Prints no prompt or response text.

## 8. Testing Seams

| Seam | Used for |
| --- | --- |
| U1 fake LLM | Every non-live test, including hostile outputs |
| Fake `Clock` | 16-day boundary, "Past" labels, limiter timing |
| Fake weather and mocked HTTP; recorded Nominatim responses | Context building, place lookups, refresh |
| Pure domain functions | `select_capsule`, `pack`, bulk, re-wear, day-scope detection, version swap: Hypothesis properties P1 to P10 and the oracle |
| Shared PDF test helper (moved from U1's upload tests) | The 2 PDF sample itineraries (assumption 3) |
| Capsule limit as a parameter | Testing the 200,000 limit with a small number |

## 9. Compliance Summary

| Rule | Status | Note |
| --- | --- | --- |
| SECURITY-03 | Compliant | Section 6 |
| SECURITY-05, -08 | Compliant | U1 middleware and limits on every U4 route (U4-S1, S2) |
| SECURITY-10 | Compliant | No new dependency; `itertools` is standard library |
| SECURITY-11 | Compliant | Sections 5 and 1 (bounded job, bounded search, shared limiter) |
| SECURITY-13, -15 | Compliant | Strict models; fail closed; last good plan kept |
| SECURITY-01, -02, -04, -06, -07, -09, -12, -14 | N/A or unchanged | Provided by U1; fixtures invented (U4-S8) |
| PBT-01 | Compliant | P1 to P10 |
| PBT-02 to PBT-10 | Planned | Section 8 seams; applied at Code Generation |
