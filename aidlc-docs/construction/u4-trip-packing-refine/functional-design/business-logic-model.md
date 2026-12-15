# Business Logic Model: U4 Trip, Packing & Trip Refinement

**Unit**: U4 (owner: Emma Dai) · Rules referenced from `business-rules.md`.

## 1. Flows

### F1. New trip: parse and review (US-5.1, US-5.2, US-5.3)

1. The user pastes text or uploads a PDF, optionally sets a start date, and picks a luggage size (`/trips/new`). The privacy-notice gate and `LLM_NOT_CONFIGURED` check run first (U1 `ensure_ai_allowed`).
2. PDF: `extract_pdf_text` (size and page limits, `PDF_NO_TEXT`) (BR-IT1).
3. `TripService.parse(text, start_date)` calls `parse_itinerary` with the fast model, no tools, itinerary as delimited data (BR-IT2). It returns a `ParsedItinerary`, cut at 14 days (BR-IT4), with travel days marked (BR-TD1).
4. A **draft** trip is saved with the parsed days, so the review page survives a reload.
5. Review page: the user edits days, cities (keep both or remove one on travel days, BR-TD4), places and activities, adds or removes days, sets a start date if required (BR-IT3), and can change luggage and re-wear rules.
6. Confirm: dates checked (BR-IT5), cities geocoded (BR-IT6). The result is a `ConfirmedItinerary`, and a `plan_trip` job is enqueued; the trip status becomes `planning`.
7. Nothing found: error message, text kept, empty review page for manual days (BR-IT7).

### F2. Plan the trip (`plan_trip` job; US-5.4, US-5.6, US-6.1, US-6.5)

1. **Context** (`ContextBuilder.for_trip`): for each day and each of its cities, weather (forecast or typical, BR-TW1, cached BR-TW2), place norms and dress-code guidance (U3 code), then combined needs and formality range per day (BR-TD2, BR-TD3). Progress: "Checking weather", "Looking up places".
2. **Capsule** (`select_capsule`, plain code): slots per day, fit, re-wear, variety, objective, exact search over the top 10 candidates per category (BR-CA1 to BR-CA7). Uncovered needs recorded (BR-CA8). Progress: "Choosing what to pack".
3. **Outfits** (one AI call, `trip` use case, agent model, no tools; BR-TP1, BR-TP2). The validator checks ownership, capsule membership, composition, weather, formality, re-wear and variety (BR-TP3); one corrective retry; job retries apply. Progress: "Planning outfits".
4. **Packing** (`pack`, plain code): checklist of used items, matrix, bulk with travel-day items excluded (BR-BK1 to BR-BK3), distinct outfits (BR-PK3), overflow and suggestions (BR-OV1, BR-OV2). Progress: "Packing".
5. **Gaps**: the trip's `DayNeeds` go to U2 `GapService.find`, giving "Buy before you go" (owned-only checklist, D14) and the to-buy chips on affected days (D13).
6. **Save**: the trip plan, weather snapshot ("as of"), packing and gaps; status `ready`. Failure after all job attempts: status `failed`, with "Try again".

```mermaid
flowchart TD
    A[Paste text or upload PDF] --> B[parse_itinerary - fast model]
    B --> C[Review and correct days]
    C --> D[Confirm: dates and geocoding checked]
    D --> E[plan_trip job]
    E --> F[Context: weather and places per day and city]
    F --> G[select_capsule - plain code]
    G --> H[One AI call: outfit per day from the capsule]
    H --> I{Validator passes?}
    I -- no, first time --> H
    I -- yes --> J[pack - plain code]
    J --> K[Gaps: Buy before you go]
    K --> L[Save trip]
```

Text alternative: the itinerary is parsed by the fast model, then reviewed and confirmed by the user. A background job gathers weather and place norms per day and city, picks the capsule in plain code, asks the AI once for an outfit per day from the capsule (with one retry if the validator finds a problem), packs in plain code, adds "Buy before you go" from the gaps and saves the trip.

### F3. Refine a trip (US-8.1, US-8.3)

1. The user types feedback on the trip page (BR-TR1).
2. `RefinementService.refine_trip`: the `refine_trip` use case (agent model, no tools) gets the saved plan, every day's context, the whole ranked closet (BR-TR3) and the feedback as delimited data. The AI returns only the changed days, with reasons (BR-TR2).
3. Code merges the changed days into a copy of the plan, then validates the merged plan (BR-TR3), the day scope if the feedback names days (BR-TR4) and ownership (BR-TR5). One retry, then the previous plan is kept with an error.
4. Success: packing re-runs and gaps are recomputed; the page shows "Changed: day N — reason" (BR-TR6). The new plan replaces the old; the old one becomes the previous version (D16(updated 2026-12-15, U4 NFR Design FQ1 = A: the plan it replaces is kept as the one previous version, BR-PV1).

### F4. Change re-wear rules or re-plan (US-6.3, BR-RW4, BR-ST3)

The user changes rules on the trip page, or presses "Re-plan this trip" after a closet change. Either re-runs F2 from step 2 with the saved days and weather. The new plan replaces the old one.

### F5. Refresh weather (BR-TW3)

Fetches fresh weather for every day and city, updates the stored numbers, labels and "as of", re-checks each saved outfit with `check_weather_fit`, and lists the days that no longer fit, with "Refine" or "Re-plan" as next steps. No AI call.

### F6. View saved trips (US-5.7, BR-ST1, BR-ST2)

The trips list and the trip page read only stored data, so they work when the AI is unavailable. Deleted closet items are shown as "removed from closet" (BR-ST3).

## 2. Capsule algorithm (BR-CA1 to BR-CA8)

```text
input: days (combined needs, formality range), closet (not deleted), rules, budget
for each day: required slots = base, shoes, [outerwear], [rain layer]
for each category c in (top, bottom, dress, shoes, outerwear):
    candidates[c] = top 10 ranked items of c that fit at least one day
search:
    for size k = 1, 2, ... over combinations of candidates (per category, then combined):
        feasible if:
          every day's slots can be filled by fitting items        (BR-CA3)
          an assignment exists that respects re-wear rules       (BR-CA4, backtracking over days)
          distinct bases >= number of days, or the closet max    (BR-CA5)
        among feasible sets of the smallest size: lowest bulk, then ranking, then ids (BR-CA6)
uncovered slots -> closest owned item or empty rain slot, DayNeeds to gaps (BR-CA8)
```

Text alternative: for each day, the code works out which slots it needs. For each category it takes the 10 best-ranked items that fit at least one day. It then tries sets of items from the smallest size upward. A set works if every day's slots can be filled, an assignment respects the re-wear rules, and each day can have a different base when the closet allows. The first working size is the minimum; ties go to lower bulk, then ranking, then item id. Needs nothing in the closet can meet are sent to the gap finder.

**Worked example** (US-6.1): 5-day Barcelona trip, carry-on, mild with one rainy day, default rules. Tops after 2 days and 5 different bases give 3 tops and 2 bottoms (6 possible pairs). Add 2 pairs of shoes and 1 rain jacket: 8 items. Bulk: tops 3, bottoms 4, shoes 6, jacket 2 = 15, minus the travel-day jacket and the bulkier shoes (5) = 10 of 24. It fits, with 5 different outfits.

## 3. Use-case configs (additive to `UseCaseRegistry`)

| Config | Model | Tools | Output schema | Validator |
| --- | --- | --- | --- | --- |
| `trip` | agent | none | `days: list[{day_number, item_ids, explanation}]` | BR-TP3 |
| `refine_trip` | agent | none | `TripRefinementOutput` | BR-TR3 to BR-TR5 |
| itinerary parsing | fast | none (structured call, not the engine) | `ParsedItinerary` | schema, BR-IT4 |

## 4. Changes to shared documents (for review by all three members)

| Document | Change |
| --- | --- |
| `component-methods.md` | `optimize_packing(days, items, budget, rewear_rules)` is split into `select_capsule(day_contexts, items, budget, rewear_rules) -> Capsule` (before the AI) and `pack(plan, items, budget, rewear_rules) -> PackingResult` (after the AI). Both stay plain code and deterministic (Q1 = A) |
| `component-methods.md` | `TripService` adds `confirm(draft_id, edits) -> job_id`, `refresh_weather(id)` and `replan(id)` |
| `requirements.md` | **D3 and FR-5.2**: a travel day may have two cities (FQ1 = A). Carry back after this stage is approved, with US-5.3 |
| `requirements.md` / `stories.md` | US-6.1 "distinct outfits" defined as different top + bottom or dress (FQ2 = C) |
| Timezone proposal | Emma Dai's review recorded as approved for U4 (Q20 = A); all three units have now reviewed it |

## 5. Compliance summary

**Security Baseline (enabled)**: compliant at this stage. Inputs have length and size limits (BR-IT1, BR-TR1); user text goes to the AI only as delimited data with no tools (BR-IT2, BR-TP1); AI output is checked by code before anything is saved (BR-TP3, BR-TR3 to BR-TR5); PDFs go through U1's checked extraction. Authentication, secrets, logging and headers: N/A at this stage (unchanged U1 components).

**Property-Based Testing (enabled, full)**: PBT-01 compliant. Testable properties P1 to P9 are listed in `business-rules.md`, including the brute-force oracle (P4, PBT-05) and determinism (P3). The remaining PBT rules apply at Code Generation.
