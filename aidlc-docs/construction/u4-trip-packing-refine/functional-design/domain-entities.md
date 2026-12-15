# Domain Entities: U4 Trip, Packing & Trip Refinement

**Unit**: U4 (owner: Emma Dai) · **Stage**: Functional Design · **Plan**: `construction/plans/u4-trip-packing-refine-functional-design-plan.md` (Q1 to Q20, FQ1 = A, FQ2 = C)

All entities are **additive** to `domain/models.py`. No U1, U2 or U3 model changes. Entities reuse `Category`, `ClosetItem`, `DailyWeather`, `WeatherNeeds`, `GeoLocation`, `PlanRef`, `PlanKind.TRIP`, `DayNeeds`, `GapSuggestion` and `Outfit` as they are.

---

## 1. Itinerary (parsing and review)

| Entity | Fields | Rules |
| --- | --- | --- |
| `ItineraryDay` | `day_number: int (1–14)`, `date: date \| None`, `cities: list[str]` (1 or 2, each 1–100 chars), `places: list[str]` (0–10, each ≤ 100 chars), `activities: list[str]` (0–10, each ≤ 60 chars), `travel_day: bool` | `cities` has 2 entries only when `travel_day` is true, in order **from → to** (FQ1 = A, BR-TD1) |
| `ParsedItinerary` | `days: list[ItineraryDay]` (0–14), `start_date_found: bool`, `cut_after_day_14: bool`, `notes: list[str]` (≤ 5, e.g. "Day 3 is a travel day") | Output of `parse_itinerary` (fast model). Zero days means `ITINERARY_UNPARSEABLE`, but the empty review page still opens (Q14 = A) |
| `ConfirmedItinerary` | `start_date: date`, `days: list[ItineraryDay]` (1–14, every `date` set), `luggage: LuggageSize`, `rewear_rules: RewearRules` | Produced by the review page. Dates consecutive, no duplicates (Q13 = A, BR-IT5). Every city geocoded on confirm |

## 2. Luggage and packing inputs

| Entity | Fields | Rules |
| --- | --- | --- |
| `LuggageSize` (enum) | `personal_item`, `carry_on`, `checked` | Chosen on the new-trip form; editable on the review page |
| `LuggageBudget` | `size: LuggageSize`, `budget: float` | Defaults 12 / 24 / 48 bulk points (Q4 = A, BR-BK2) |
| `BulkScore` (function, not stored) | `bulk(item) -> float` | Table in BR-BK1. Deterministic, from `category`, `subcategory` and `warmth` only |
| `RewearRule` | `kind: free \| after_days \| never`, `days: int \| None` (1–7, only for `after_days`) | `after_days` N: an item worn on day *i* may be worn again on day *j* only if *j − i ≥ N* (BR-RW2) |
| `RewearRules` | one `RewearRule` per `Category` (top, bottom, dress, outerwear, shoes, accessory) | Defaults: top after 2 days, dress after 2 days, the rest free (Q6 = A). Stored per trip; changing them never changes other trips (US-6.3) |

## 3. Trip plan

| Entity | Fields | Rules |
| --- | --- | --- |
| `TripDayContext` | `day_number`, `date`, `cities: list[GeoLocation]` (1–2), `weather: list[DailyWeather]` (one per city), `needs: WeatherNeeds` (combined, BR-TD2), `formality_min: int \| None`, `formality_max: int \| None`, `place_norms: list[str]`, `activities` | Built by `ContextBuilder.for_trip`. Weather source per city and day: forecast or typical (BR-TW1) |
| `Capsule` | `item_ids: list[int]` (sorted), `bulk_total: float`, `distinct_bases_possible: int`, `uncovered: list[DayNeeds]` | Output of `select_capsule` (plain code, BR-CA1 to BR-CA8). The AI may only use these items when planning (Q1 = A) |
| `TripDayOutfit` | `day_number`, `item_ids: list[int]` (1–10), `explanation: str` (1–1,000 chars), `changed_reason: str \| None` (set by the last refinement) | One per day, always (never dropped, FR-6.6) |
| `TripPlan` | `id`, `title` (cities joined, ≤ 100 chars), `start_date`, `end_date`, `luggage`, `rewear_rules`, `days: list[TripDayContext]`, `outfits: list[TripDayOutfit]`, `packing: PackingResult`, `gaps: list[GapSuggestion]`, `weather_as_of: datetime`, `status: draft \| planning \| ready \| failed`, `last_changed_days: list[int]`, `updated_at` | `outfits` covers every day of `days`. The trip keeps this plan as current and at most one `PreviousVersion` (BR-PV1; D16 updated by U4 NFR Design FQ1 = A) |
| `PreviousVersion` | `itinerary: ConfirmedItinerary`, `plan: TripPlan` content, `saved_at: datetime` | Read-only; restorable (BR-PV3) |

## 4. Packing result

| Entity | Fields | Rules |
| --- | --- | --- |
| `ChecklistItem` | `item_id`, `category`, `description`, `bulk: float`, `wear_on_travel_day: bool`, `removed_from_closet: bool` | Only owned items, only items used in some day's outfit (US-6.1, US-8.3) |
| `PackingResult` | `checklist: list[ChecklistItem]` (sorted by category, then id), `matrix: dict[item_id, list[day_number]]`, `bulk_packed: float` (travel-day items excluded), `budget: LuggageBudget`, `over_budget_by: float` (0 when it fits), `overflow: OverflowExplanation \| None`, `distinct_outfits: int`, `rewear_conflicts: list[RewearConflict]` | Deterministic: the same plan and settings give an identical result (US-6.1). Every matrix row has at least one day (US-6.2) |
| `OverflowExplanation` | `items_over: list[int]` (bulkiest packed items that make up the excess), `next_size_that_fits: LuggageSize \| None`, `best_rule_change: str \| None` (e.g. "Let tops repeat after 1 day: saves 2 points"), `message: str` | Computed by code, never by the AI (BR-OV2) |
| `RewearConflict` | `item_id`, `days: tuple[int, int]`, `rule: RewearRule` | Only possible after a refinement or a closet change; shown as a warning |
| `BuyBeforeYouGo` | `suggestions: list[GapSuggestion]` | From U2 `GapService.find` on the trip's `DayNeeds`. Hidden when empty (US-6.5) |

## 5. Refinement

| Entity | Fields | Rules |
| --- | --- | --- |
| `TripRefinementRequest` | `trip_id`, `feedback: str` (1–2,000 chars) | Feedback passed to the AI as delimited data (FR-9.4) |
| `TripRefinementOutput` (AI schema) | `changed_days: list[{day_number, item_ids, explanation, reason}]` (1–14) | The AI returns **only** changed days. Code merges them, so unchanged days stay identical by construction (Q15 = A, BR-TR2) |

## 6. Error codes (additive)

| Code | HTTP | User message |
| --- | --- | --- |
| `ITINERARY_UNPARSEABLE` (exists) | 422 | "We couldn't find trip days in this text." (wording updated to match US-5.1 exactly; meaning unchanged) |
| `TRIP_START_DATE_REQUIRED` | 422 | "Add a start date: this itinerary doesn't give full dates." |
| `TRIP_DATES_INVALID` | 422 | "Trip days must have consecutive dates with no repeats." |
| `TRIP_TOO_LONG` | 422 | "Trips can be up to 14 days." (only when the user adds a 15th day on the review page) |
| `TRIP_NOT_READY` | 409 | "This trip is still being planned." (refine or re-pack while a job runs) |
| `REFINEMENT_OUT_OF_SCOPE` | 422 | "Your feedback named specific days, but other days changed. Your previous plan was kept." (after one retry, BR-TR4) |

Existing codes reused: `PDF_TOO_LARGE`, `PDF_NO_TEXT`, `CITY_NOT_FOUND`, `CLOSET_EMPTY`, `PROFILE_MISSING`, `UNKNOWN_CLOSET_ITEM`, `LLM_*`, `WEATHER_UNAVAILABLE`, `PLAN_NOT_FOUND`, `VALIDATION_ERROR`.

## 7. Relationships

```text
ConfirmedItinerary --(plan_trip job)--> TripPlan
TripPlan 1--* TripDayContext 1--1 TripDayOutfit
TripPlan 1--1 PackingResult 1--* ChecklistItem --> ClosetItem
TripPlan 1--* GapSuggestion   (PlanRef kind=trip)
TripPlan uses RewearRules, LuggageBudget
select_capsule(TripDayContext[], ClosetItem[], LuggageBudget, RewearRules) -> Capsule
```

Text alternative: a confirmed itinerary becomes a trip plan through the background job. A trip plan has one context and one outfit per day, one packing result whose checklist items point to closet items, and gap suggestions referenced by the trip. The capsule is computed from the day contexts, the closet, the budget and the re-wear rules.
