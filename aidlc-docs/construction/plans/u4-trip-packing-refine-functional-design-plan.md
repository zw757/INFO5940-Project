# Functional Design Plan: U4 Trip, Packing & Trip Refinement

**Stage**: CONSTRUCTION - Functional Design (U4)
**Unit**: U4 Trip, Packing & Trip Refinement (owner and driver: Emma Dai)
**Branch**: `u4-trip-packing-refine`
**Stories**: US-5.1 to US-5.4, US-5.6, US-5.7, US-6.1 to US-6.5, US-8.1, US-8.3 (13). U4 also calls U3's place norms (US-5.5) during trip planning and places U2's components (US-1.6, US-2.2, US-7.1) on its outfit cards.
**Inputs**:
- inception: `unit-of-work.md` (U4), `unit-of-work-story-map.md`, `unit-of-work-dependency.md`, `requirements.md` (FR-5, FR-6, FR-8.2, FR-8.3, D3, D5, D11 to D16), `stories.md`, `component-methods.md`, `services.md`;
- the approved U1, U2 and U3 design documents;
- the U1, U2 and U3 code on `main` (merge commit `d28a530`);
- the cross-unit timezone proposal (`construction/u3-daily-occasion-refine/timezone-proposal.md`), whose review by Emma Dai is pending.

**Extensions in force**: Security Baseline (enabled) and Property-Based Testing (enabled, full). PBT-01 (identify testable properties) applies at this stage. Resiliency Baseline is disabled.

Functional Design covers entities, rules and logic. The 90-second budget for a 7-day plan, job progress reporting and rate limits belong to U4 NFR Requirements and NFR Design, so they are not asked here.

---

## Part A: Unit Context (Step 1)

### What U4 delivers

| Area | U4 delivers | Used by |
| --- | --- | --- |
| Itinerary input | Paste text (≤ 20,000 characters) or upload a PDF (≤ 5 MB, ≤ 20 pages); start date; luggage size | J3 |
| Itinerary parsing | `parse_itinerary(text, start_date)` with the `fast` model → `ParsedItinerary` (days, one city per day, places, activities) | J3 |
| Review | Edit, add and remove parsed days before planning (US-5.3) | J3 |
| Trip planning | `TRIP` use case, `TripService.plan` as the `plan_trip` background job handler, `ContextBuilder.for_trip` (weather per day and city, place norms, dress-code guidance, ranked closet) | J3 |
| Packing | Domain optimizer `optimize_packing` (plain code, deterministic), bulk scores, luggage budgets, re-wear rules, over-capacity explanation; `PackingService` adds "Buy before you go" from gaps | J3 |
| Trip storage | PlanRepository trip parts (`save_trip`, `get_trip`, `list_trips`, `save_packing`); U4's `PlanUsage` and `PlanNeedsSource` | U2 (delete, gaps page) |
| Trip refinement | `refine_trip` use case and `RefinementService.refine_trip` (keep unaffected days, re-validate, re-pack, keep the previous plan on failure) | J3 |
| Pages | `/trips` (list and new trip), review page, trip plan page (day cards, outfit matrix, packing checklist, "Buy before you go", refine box) | J3 |

### What U4 reuses (already on `main`)

| Existing piece | Where | How U4 uses it |
| --- | --- | --- |
| `JobType.PLAN_TRIP`, retries (3 attempts, 10 s and 20 s), `job_concurrency_plan_trip` | `domain/jobs.py`, `config.py` | Trip planning job |
| Job runner and `/jobs/{id}` status, `partials/job_status.html` | `jobs/runner.py`, `api/routes/jobs.py` | Progress updates (US-5.6) |
| `PlanKind.TRIP` | `domain/models.py` | Plan references for gaps and usage |
| `AgentEngine.run`, `UseCaseRegistry` | `agent/` | `trip` and `refine_trip` configs |
| `ContextBuilder.build(city, days, ...)`, `wardrobe()` | `services/context_builder.py` | Called per city segment of the trip |
| `extract_pdf_text` (size and page limits) | `security/uploads.py` | US-5.2 |
| `get_dress_code_guidance`, `lookup_place`, place norms | `tools/`, `domain/places.py` (U3) | Place norms per trip day (US-5.5) |
| `check_composition`, `validate_outfit`, `check_weather_fit`, variety rules | `domain/` (U1, U3) | Validator for every trip day |
| `GapService.find(needs)`, `to_buy_card`, `rating_form` | U2 | "Buy before you go" (US-6.5) and outfit cards |
| `RefinementService` (daily and occasion) | `services/refinement.py` (U3) | U4 adds `refine_trip` in the same structure |
| Typical weather (5-year average) and forecast labels | `domain/typical_weather.py`, `tools/weather.py` | US-5.4 |

**Shared contracts.** U4 is expected to add to `domain/models.py`, `domain/errors.py`, `container.py`, `db/tables.py`, `agent/usecases.py` and `agent/prompts/`. Under the working model these changes are **additive only** and need a review by all three members. A non-additive change is called out at the gate before it is made.

---

## Part B: Functional Design Steps (Steps 2 and 6)

- [x] B1. Answer the questions in Part C; resolve any follow-ups (answers received 2026-12-14; follow-ups FQ1 and FQ2 in `u4-trip-packing-refine-functional-design-clarification-questions.md`)
- [x] B2. `domain-entities.md`: `ItineraryDay`, `ParsedItinerary`, `ConfirmedItinerary`, `LuggageSize`, `LuggageBudget`, `BulkScore`, `RewearRules`, `TripDay`, `TripDayOutfit`, `TripPlan`, `PackingResult` (checklist, matrix, overflow), `BuyBeforeYouGo`, new error codes
- [x] B3. `business-logic-model.md`: parse → review → plan (job) → pack → gaps → save; refine → validate → re-pack → save; re-wear change; list and view saved trips offline
- [x] B4. `business-rules.md`: parsing and review rules, travel-day city, weather source per day, outfit validation per day, packing algorithm, bulk scores and budgets, re-wear rules, over-capacity handling, refinement scope, closet changes after saving
- [x] B5. `frontend-components.md`: trips list, new trip form, review page, plan page with job progress, outfit matrix, checklist, "Buy before you go", refine box
- [x] B6. Testable properties for PBT-01 (optimizer, itinerary round-trip, refinement keeps unaffected days)
- [x] B7. Notes for shared documents (`component-methods.md`, `services.md`) and the timezone item
- [x] B8. Security Baseline and PBT compliance summary; present for approval

---

## Part C: Questions (Step 3)

Answer each question with the letter and, ideally, a short reason, for example "A — keeps the AI from counting". Never leave an `[Answer]:` blank.

### Planning and packing

#### Question 1: Who picks the clothes, the AI or the packing optimizer?
FR-6.1 says plain code selects the smallest set of items that covers every day. US-6.1 says the checklist holds every item used in the plan and nothing else. US-8.3 says refinement can bring in a new item (a sweater) and drop an unused one (the blazer). How should the AI's outfits and the optimizer fit together?

A) **Capsule first**: code picks the smallest "trip capsule" from the closet that covers every day's needs (weather, activities, formality) within the re-wear rules and the luggage budget. The AI then builds each day's outfit only from the capsule and writes the explanations. The checklist is the items actually used. Refinement may bring in any closet item, then packing re-runs. The AI never counts; the optimizer is easy to property-test.

B) **AI first, then consolidate**: the AI picks each day's outfit from the whole closet. The optimizer then swaps items for equivalent ones already packed (same category, still meets that day's needs) to shrink the set. This matches the original `optimize_packing(days, items, ...)` signature, but explanations can mention an item that was swapped out, and the swap logic is more complex.

C) **AI first, optimizer only checks**: the AI picks outfits; the optimizer lists the items used, checks re-wear rules and budget, and reports overflow. Simplest, but nothing makes the set small, so the US-6.1 target (≤ 12 items for 5 days in a carry-on) is often missed.

X) Other (please describe after [Answer]: tag below)

[Answer]: A — the AI is bad at counting; the capsule makes packing testable

#### Question 2: How many AI calls does one trip plan use?

A) **One call for the whole trip**: the AI sees all days (with weather, places and the capsule or closet) and returns every day's outfit at once, so it can spread items across days

B) **One call per day**, in order, each told what earlier days used

C) **One call per city segment** (for example, Barcelona days, then Madrid days)

X) Other (please describe after [Answer]: tag below)

[Answer]: A

#### Question 3: Does the trip AI get tools?
U3 gave its daily and occasion AI **no tools**: code puts weather, place norms, guidance and the ranked closet in the context.

A) **No tools**, like U3: code gathers everything first (weather per day, place norms, guidance, closet or capsule)

B) Allow `get_dress_code_guidance` and `lookup_place`, so the AI can look up places code missed

X) Other (please describe after [Answer]: tag below)

[Answer]: A — same as U3

#### Question 4: Bulk scores and luggage budgets (D11)
Capacity uses a bulk score per item and a budget per luggage size. Proposed defaults:

| Item | Bulk score |
| --- | --- |
| Top (t-shirt, shirt, blouse) | 1 (warmth 4–5 sweater: 2) |
| Bottom (pants, jeans, skirt, shorts) | 2 (shorts and skirts: 1) |
| Dress or one-piece | 2 |
| Outerwear | warmth 1–2: 2, warmth 3: 3, warmth 4–5: 5 |
| Shoes (pair) | 3 |
| Accessory | 0.5 |

| Luggage size | Budget |
| --- | --- |
| Personal item | 12 |
| Carry-on | 24 |
| Checked bag | 48 |

A) Use these defaults as they are

B) Use these defaults, but count **items** instead of bulk (personal item 8, carry-on 14, checked 30)

X) Other: change specific numbers (please describe after [Answer]: tag below)

[Answer]: A

#### Question 5: Clothes worn while traveling
People usually wear their bulkiest shoes and coat on the plane.

A) **Count it**: the bulkiest outerwear and the bulkiest pair of shoes are listed as "Wear on travel day" and don't count toward the budget

B) Count every item toward the budget

X) Other (please describe after [Answer]: tag below)

[Answer]: A — people wear their bulkiest coat and shoes on the plane

#### Question 6: Re-wear rules (D12, US-6.3)
Defaults: bottoms and outerwear repeat freely; tops repeat after 2 days. Which categories can the user edit per trip, and with which choices?

A) Every category (tops, bottoms, dresses, outerwear, shoes, accessories) with three choices: "repeat freely", "repeat after N days" (N = 1 to 7) and "never repeat". Defaults: tops after 2 days; dresses after 2 days; bottoms, outerwear, shoes and accessories freely

B) Only tops, bottoms and dresses are editable; outerwear, shoes and accessories always repeat freely. Same three choices

X) Other (please describe after [Answer]: tag below)

[Answer]: A

#### Question 7: When the plan doesn't fit the luggage (FR-6.6, US-6.4)

A) **Keep every day's outfit, report the overflow**: show the checklist marked "over budget by X", list which items push it over, and suggest the next luggage size and the re-wear rule that would help most (both computed by code). Nothing is removed silently

B) Like A, and also offer a one-click "Re-plan to fit": it re-runs packing with looser re-wear rules and shows the result for the user to accept or discard

X) Other (please describe after [Answer]: tag below)

[Answer]: A — never drop days, just explain

#### Question 8: Underwear, socks and sleepwear
US-6.1 excludes them from the item count, and D15 limits the list to closet items.

A) Leave them out completely

B) Add one reminder line under the checklist, such as "Also pack: underwear, socks and sleepwear for 5 days", with no items or bulk

X) Other (please describe after [Answer]: tag below)

[Answer]: A

#### Question 9: What counts as a "distinct outfit" (US-6.1: ≥ 5 distinct outfits)?

A) Two outfits are distinct if their **top + bottom, or dress,** differ. Shoes, outerwear and accessories don't count

B) Two outfits are distinct if **any** item differs

X) Other (please describe after [Answer]: tag below)

[Answer]: as long as any item is different in the combination that is not socks or underwear, which shouldn't be considered anyway. for example, A shirt + B pant is a different outfit from B shirt + B pant

### Itinerary and review

#### Question 10: Start date and dates in the text
US-5.1 has a start date field. Many itineraries already contain dates.

A) Start date is **optional**: if the text has full dates, they are used; if it only says "Day 1, Day 2", the start date is required, and the review page asks for it

B) Start date is **always required**; dates in the text are ignored

X) Other (please describe after [Answer]: tag below)

[Answer]: A

#### Question 11: Maximum trip length

A) **14 days**: longer itineraries are cut at day 14 on the review page with a clear message

B) **21 days**

C) **10 days**

X) Other (please describe after [Answer]: tag below)

[Answer]: A

#### Question 12: Travel days with two cities (D3: one city per day)
For example, "Day 3: morning in Barcelona, train to Madrid, dinner in Madrid".

A) The parser picks the city where **most of the day** is spent and notes the other ("travel day: Barcelona → Madrid"); the user can change it on the review page

B) Always the **destination** city

C) Always the **departure** city

X) Other (please describe after [Answer]: tag below)

[Answer]: user has the option to pick departure or destination, but best to accomodate both

#### Question 13: What can the user change on the review page (US-5.3)?

A) For each day: date, city, places and activities (add, edit, remove); add a day; remove a day. Dates must stay consecutive with no duplicates; city changes are geocoded when the user confirms

B) Like A, but dates may have gaps (for example, a trip with a free day at home in the middle)

X) Other (please describe after [Answer]: tag below)

[Answer]: A

#### Question 14: When parsing finds nothing (US-5.1)

A) Show "We couldn't find trip days in this text" with the text kept for editing, and offer an **empty review page** where the user can type days by hand

B) Show the message and keep the text only (no manual entry)

X) Other (please describe after [Answer]: tag below)

[Answer]: A

### Refinement

#### Question 15: Keeping unaffected days unchanged (US-8.1)
"Swap the blazer on day 2 for something warmer" must change only day 2. "No skirts this trip" may change several days.

A) The AI returns the revised days **and a list of the days it changed, with a reason each**. Code checks that every day not in that list is identical to before (else one retry, then keep the old plan). The page shows "Changed: day 2" after saving

B) The AI returns the whole plan; code compares old and new and shows the user which days changed, with no check

X) Other (please describe after [Answer]: tag below)

[Answer]: A — only the day I asked about should change

#### Question 16: Can refinement use items outside the packed set?

A) **Yes**, any closet item, as in US-8.3 (the sweater). Packing re-runs after saving; if the new set goes over budget, the overflow message from Question 7 appears

B) **No**, only items already in the checklist, so the luggage never changes

X) Other (please describe after [Answer]: tag below)

[Answer]: A — matches US-8.3 (the sweater)

#### Question 17: Changing re-wear rules on a saved trip (US-6.3)

A) It **re-runs trip planning** as a background job (the capsule and outfits may change), then shows the new plan. Only the latest plan is kept (D16)

B) It **only re-runs packing in code** (no AI): outfits stay; if they now break the new rule, the conflicting days are listed and the user can refine them

X) Other (please describe after [Answer]: tag below)

[Answer]: A

### Saved trips

#### Question 18: A closet item is deleted after a trip is saved (US-1.6)

A) The saved trip keeps the day, marks the item "removed from closet" (U2's display), and shows a "Re-plan this trip" button; the checklist still lists it, marked removed

B) Packing re-runs automatically without the deleted item; days that used it show a warning

X) Other (please describe after [Answer]: tag below)

[Answer]: A

#### Question 19: Weather in saved trips (US-5.7: works when the AI is unavailable)

A) Save the weather used for planning with the trip and show it with "Weather as of [date]". Add a "Refresh weather" button that only updates the numbers and labels, and warns if a day's outfit no longer fits the new weather (no automatic re-plan)

B) Save the weather and never refresh it

X) Other (please describe after [Answer]: tag below)

[Answer]: A

### Cross-unit item

#### Question 20: Timezone proposal review (pending Emma Dai)
U3 proposed an optional `CLOSETCAST_TIMEZONE` setting, with the computer's timezone as the fallback and a visible warning when that is UTC (Codespaces). For U4, it decides which date counts as "today" for the 16-day forecast boundary and for "past trip" labels. Trip day dates themselves come from the itinerary.

A) **Approve** the proposal for U4 as written; U4 uses the same clock

B) Approve with a change (please describe after [Answer]: tag below)

C) Do not approve; U4 uses the computer's date as it is today

X) Other (please describe after [Answer]: tag below)

[Answer]: A — Codespaces runs in UTC, so trip dates need the right timezone
