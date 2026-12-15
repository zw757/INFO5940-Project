# Business Rules: U4 Trip, Packing & Trip Refinement

**Unit**: U4 (owner: Emma Dai) · Source answers in brackets: Q = plan question, FQ = follow-up.

## Itinerary parsing and review (US-5.1 to US-5.3)

| ID | Rule |
| --- | --- |
| BR-IT1 | Input is pasted text ≤ 20,000 characters, or a PDF ≤ 5 MB and ≤ 20 pages (U1 `extract_pdf_text`). A PDF with no extractable text gives `PDF_NO_TEXT` and asks the user to paste instead (US-5.2) |
| BR-IT2 | Parsing uses the `fast` model with structured output and **no tools**. The itinerary is passed as delimited data, never in the system prompt (FR-9.4) |
| BR-IT3 | The start date is optional when the text has full dates; if the text only says "Day 1, Day 2", the review page requires a start date (`TRIP_START_DATE_REQUIRED`) [Q10 = A]. A date without a year means its next occurrence on or after today |
| BR-IT4 | At most **14 days**. Longer itineraries are cut at day 14 and the review page says so; adding a 15th day gives `TRIP_TOO_LONG` [Q11 = A] |
| BR-IT5 | On the review page the user can edit each day's date, city or cities, places and activities, and add or remove days. On confirm, dates must be consecutive with no duplicates (`TRIP_DATES_INVALID`); removing a day renumbers the rest [Q13 = A] |
| BR-IT6 | Every city is geocoded when the user confirms; an unknown city gives `CITY_NOT_FOUND` on that day's field, and nothing is planned until it's fixed |
| BR-IT7 | Text with no recognizable days shows "We couldn't find trip days in this text", keeps the text for editing, and opens an empty review page for typing days by hand [Q14 = A] |

## Travel days with two cities (FQ1 = A; updates D3)

| ID | Rule |
| --- | --- |
| BR-TD1 | A day may have **one or two cities**. Two cities only on a travel day, stored in order from → to. The parser marks a day as a travel day when it mentions moving between cities |
| BR-TD2 | Weather is fetched for **both** cities. The day's combined needs are the stricter of the two: outerwear required if either requires it, using the colder city's threshold; a rain layer if either city's rain probability needs one |
| BR-TD3 | Place norms come from places in both cities. Formality range: the highest minimum and the lowest maximum of the two; if those conflict, the destination city's range wins and the day notes it |
| BR-TD4 | On the review page, the user can keep both cities or remove either one, leaving a normal one-city day |

## Weather per day (US-5.4)

| ID | Rule |
| --- | --- |
| BR-TW1 | For each day and city: forecast if the date is within 16 days of today (today per the timezone setting, BR-TZ1), otherwise the 5-year average of the same calendar dates, labeled "based on typical weather". Each day carries its own label, so a trip can cross the boundary (D5) |
| BR-TW2 | Repeated lookups for the same city and date use U1's cache |
| BR-TW3 | Weather used for planning and its fetch timestamp are saved with the trip. "Refresh weather" updates the numbers and labels, then re-checks each day's outfit with `check_weather_fit` and lists the days that no longer fit. It never re-plans automatically [Q19 = A, timestamp display removed in the U4 page follow-up] |

## Capsule selection (plain code, no AI) [Q1 = A]

| ID | Rule |
| --- | --- |
| BR-CA1 | Before the AI runs, `select_capsule` picks the set of closet items the AI may use. It never calls the AI and is deterministic: the same inputs always give the same capsule |
| BR-CA2 | **Slots per day**: a base (top + bottom, or a dress), shoes, outerwear if the day's needs require it, and a rain layer if needed. A rain-suitable outerwear item covers both. Accessories are never required |
| BR-CA3 | **Fit**: an item can fill a day's slot only if it meets that day's combined weather needs (BR-TD2) and is within the day's formality range |
| BR-CA4 | **Re-wear**: the chosen items must be able to cover every day without breaking the trip's re-wear rules (BR-RW) |
| BR-CA5 | **Variety**: the capsule must allow a different base on every day, where "different" means a different top + bottom pair or a different dress [FQ2 = C]. If the closet can't, the capsule maximizes the number of different bases, and the plan page says "Only N different outfits are possible with your closet" |
| BR-CA6 | **Objective**, in order: fewest items, then lowest total bulk, then items ranked higher by U2's ranking (preferences, avoided colors), then lowest item id |
| BR-CA7 | **Search**: per category, the top 10 ranked candidates that fit at least one day. Subsets are tried in order of size, so the first feasible size is the minimum. This is exact for those candidates and small enough to run in under a second |
| BR-CA8 | **Uncovered needs**: if no owned item can fill a slot for a day (for example, no rain layer), the capsule uses the closest owned item (the highest warmth for cold, any outerwear for rain) or leaves the rain slot empty. That day's `DayNeeds` goes to U2's `GapService`, and its outfit card shows the "to buy" suggestion (D13) |

## Trip planning (AI) [Q2 = A, Q3 = A]

| ID | Rule |
| --- | --- |
| BR-TP1 | **One AI call** for the whole trip with the `agent` model and **no tools**. The context holds every day's cities, weather, combined needs, place norms, activities, the capsule items (described, no photos) and the profile summary with comfort rules (e.g. "flat shoes on walking days") |
| BR-TP2 | The AI returns one outfit and explanation per day; each explanation mentions that day's weather and activities (US-5.6) |
| BR-TP3 | **Validator**, per day: every item is owned, not deleted, and in the capsule; composition passes (U3 `check_composition`); weather fit and formality pass; across days, re-wear rules hold and bases differ wherever the capsule allows (BR-CA5). Any problem gets one corrective retry (U1 engine); after that the job fails with `LLM_OUTPUT_INVALID` and the job runner's retries apply (3 attempts) |
| BR-TP4 | Every day always has an outfit. No day is dropped for any reason (FR-6.6) |
| BR-TP5 | Planning runs as the `plan_trip` background job, with progress steps "Checking weather", "Looking up places", "Choosing what to pack", "Planning outfits", "Packing" |

## Bulk and budget [Q4 = A, Q5 = A]

| ID | Rule |
| --- | --- |
| BR-BK1 | Bulk scores: top 1 (warmth 4–5: 2); bottom 2 (shorts and skirts: 1); dress 2; outerwear warmth 1–2: 2, warmth 3: 3, warmth 4–5: 5; shoes 3 per pair; accessory 0.5. Shorts and skirts are recognized from `subcategory` |
| BR-BK2 | Budgets: personal item 12, carry-on 24, checked bag 48 |
| BR-BK3 | The bulkiest packed outerwear and the bulkiest packed pair of shoes are marked **"Wear on travel day"** and don't count toward the budget. Ties go to the lower item id |

## Re-wear rules [Q6 = A]

| ID | Rule |
| --- | --- |
| BR-RW1 | Every category is editable per trip, with three choices: "repeat freely", "repeat after N days" (N = 1 to 7) and "never repeat" |
| BR-RW2 | "Repeat after N days": worn on day *i*, the item may be worn again on day *j* only if *j − i ≥ N*. With the default N = 2, a top worn on day 1 can be worn again on day 3 |
| BR-RW3 | Defaults: tops after 2 days, dresses after 2 days; bottoms, outerwear, shoes and accessories freely. Changing a trip's rules never changes the defaults or other trips |
| BR-RW4 | Changing the rules on a saved trip **re-runs planning** as a background job with the trip's saved days and weather; the new plan replaces the old one, which becomes the previous version (D16, BR-PV1) [Q17 = A] |

## Packing result and overflow [Q7 = A, Q8 = A]

| ID | Rule |
| --- | --- |
| BR-PK1 | The checklist holds exactly the owned items used in at least one day's outfit: no unused capsule items, no toiletries, no documents, no underwear, socks or sleepwear [Q8 = A, D15] |
| BR-PK2 | The outfit matrix has one row per checklist item and one column per day; every row has at least one marked day |
| BR-PK3 | "Distinct outfits" counts days with different bases (BR-CA5) [FQ2 = C] |
| BR-PK4 | Packing is plain code and deterministic, and re-runs after every refinement, re-wear change and re-plan |
| BR-OV1 | If packed bulk exceeds the budget, every day keeps its outfit. The page says "This may not fit your [luggage]", without points (updated 2026-12-15, Katherine Yang's change request), and lists the bulkiest packed items that make up the excess |
| BR-OV2 | Code suggests (a) the smallest larger luggage size that fits, if any, and (b) the one-step re-wear loosening that saves the most bulk (never → after 2 days → after 1 day → freely, tried per category). The saving is the capsule search under the current rules minus the same search under the looser rule, so it is the rule's own effect (clarified 2026-12-15 after Emma Dai's browser check: comparing the planned outfits with the search overstated it). The AI writes none of this |

## Trip refinement [Q15 = A, Q16 = A]

| ID | Rule |
| --- | --- |
| BR-TR1 | Feedback is 1–2,000 characters (US-8.1). Refinement is not allowed while a job runs (`TRIP_NOT_READY`) |
| BR-TR2 | The AI returns **only the days it changes**, each with a reason. Code merges them into the saved plan, so every other day stays exactly as it was |
| BR-TR3 | Refinement may use **any** closet item, not only packed ones (US-8.3). The validator runs on the merged plan (owned, composition, weather, formality, re-wear rules across all days) |
| BR-TR4 | If the feedback names specific days ("day 2", "on Tuesday", "March 15"), changing any other day is rejected: one retry, then `REFINEMENT_OUT_OF_SCOPE` and the previous plan is kept. Trip-wide feedback ("no skirts this trip") may change any day |
| BR-TR5 | An item not in the closet is rejected and retried once; if it fails again, the previous plan is kept and the user sees an error (US-8.3) |
| BR-TR6 | After a successful refinement, packing re-runs (BR-PK4) and the gaps are recomputed. The page shows "Changed: day 2 — [reason]" (`last_changed_days`). The replaced plan becomes the previous version (D16, BR-PV1) |
| BR-TR7 | A manual swap (US-8.4) replaces a single item on a single day with a different active item from the same category. Reject stale edits and newly introduced outfit or re-wear violations. Keep other outfits in place and apply the same packing and version updates as BR-TR6. The swap uses local data. |

## Saved trips and closet changes (US-5.7) [Q18 = A]

| ID | Rule |
| --- | --- |
| BR-ST1 | The trips list shows each trip's cities and dates, newest first, with "Past" on trips that ended before today |
| BR-ST2 | A saved trip opens with its days, outfits, packing list and gaps **without the AI** (all stored) |
| BR-ST3 | A closet item deleted after saving stays in the plan and the checklist, marked "removed from closet" (U2 display), and the trip shows "Re-plan this trip", which re-runs the planning job. Nothing changes automatically |
| BR-ST4 | U4 registers a `PlanUsage` (items in saved trips) and a `PlanNeedsSource` (needs of upcoming trip days) with U2's `PlanSources`, so delete warnings and the gaps page include trips |

## Previous version (U4 NFR Design FQ1 = A; changes D16)

| ID | Rule |
| --- | --- |
| BR-PV1 | Each trip keeps its **current plan** and at most **one previous version**. Whenever a new plan is saved (first plan excluded: there is nothing to keep), the plan it replaces, together with the itinerary and settings it was planned from, becomes the previous version, overwriting any older one. Failed attempts never become a version |
| BR-PV2 | The trip page shows the current plan by default. "View previous version" (shown only when one exists) opens it read-only, with its own date of saving |
| BR-PV3 | "Restore this version" swaps the two: the previous version becomes current and the current one becomes previous, so a restore can be undone. No AI call. Gaps are recomputed for the restored plan, and deleted closet items are marked "removed from closet" (BR-ST3). Not allowed while a planning job runs (`TRIP_NOT_READY`) |
| BR-PV4 | Items in either version count as used by a saved trip for U2's delete warnings; only the current plan's days count for upcoming needs on the gaps page |

## Dates and timezone [Q20 = A]

| ID | Rule |
| --- | --- |
| BR-TZ1 | "Today" for the 16-day boundary, the "Past" label and dates without a year comes from the shared clock, following the approved `CLOSETCAST_TIMEZONE` proposal (fallback: the computer's timezone, with a warning when that is UTC). Trip day dates come from the itinerary |

## Testable properties (PBT-01)

| ID | Property | Component |
| --- | --- | --- |
| P1 | Every day has every required slot filled by a capsule item, or the need is listed as uncovered | `select_capsule` |
| P2 | Re-wear rules hold for every possible assignment the capsule check accepts | `select_capsule`, packing |
| P3 | Same inputs give an identical capsule and packing result (determinism) | both |
| P4 | Oracle: on closets of ≤ 6 items per category and ≤ 5 days, the capsule's size and bulk equal a brute-force search over all subsets (PBT-05) | `select_capsule` |
| P5 | The checklist equals the set of items used in the outfits; every matrix row has ≥ 1 day | packing |
| P6 | Budget respected, or `over_budget_by` > 0 with an overflow explanation; days are never dropped | packing |
| P7 | Refinement merge: days not in `changed_days` are identical before and after | refinement |
| P8 | `ConfirmedItinerary` and `RewearRules` round-trip through JSON storage unchanged | storage |
| P9 | Bulk is never negative, and travel-day items are excluded from `bulk_packed` | bulk |
| P10 | Saving a plan keeps at most one previous version, equal to the plan it replaced; restoring twice gives back the starting state | versions |
