# Frontend Components: U4 Trip, Packing & Trip Refinement

**Unit**: U4 (owner: Emma Dai). Server-rendered Jinja2 pages with HTMX, built on U1's shell (`base.html`, `NAV`, `.pill`, `.chips`, `.action-bar`) and U2/U3 macros (`rating_form`, `to_buy_card`, outfit cards). `/trips` replaces the placeholder in `NAV`.

## Pages

| Route | Page | Contents | Backend |
| --- | --- | --- | --- |
| `GET /trips` | Trips list (US-5.7) | Card per trip: cities, dates, luggage, status pill (Draft, Planning, Ready, Failed, Past). "New trip" button. Empty state: "No trips yet" | `TripService.list()` |
| `GET /trips/new` | New trip form (US-5.1, US-5.2) | Text area (20,000-character counter) **or** PDF upload; optional start date; luggage size (three radio cards with budgets); privacy notice gate | `POST /trips/parse` |
| `GET /trips/{id}/review` | Review days (US-5.3) | One editable row per day: date, city or two cities with "Travel day" badge and a remove button per city, places (chips, add or remove), activities (chips). "Add day", "Remove day". Start date field when required. Luggage and re-wear rules (collapsed "Packing rules" section). Notices: "Cut at 14 days", parse notes, "We couldn't find trip days in this text" with manual entry | `POST /trips/{id}/confirm` |
| `GET /trips/{id}` | Trip plan (US-5.4, 5.6, 6.1–6.5, 8.1, 8.3) | Sections below; while planning, the U1 job-status partial with progress steps polls `/jobs/{id}` | `TripService.get(id)` |

## Trip plan page sections

| Section | Contents |
| --- | --- |
| Header | "View previous version" and, on that view, "Restore this version" (BR-PV2, BR-PV3). Title (cities), dates, luggage, "Weather as of [date]" with "Refresh weather", "Re-plan this trip" (shown after closet changes, BR-ST3), "Changed: day 2 — reason" banner after a refinement |
| Day cards | Per day: date, city or "Barcelona → Madrid", weather per city with its label ("forecast" or "based on typical weather"), places and their dress notes, outfit card (item photos, explanation, `rating_form`), `to_buy_card` when the day has a gap, "removed from closet" marks, weather-mismatch warning after a refresh |
| Packing checklist | Items grouped by category with checkboxes (client-side only), bulk per item, "Wear on travel day" group, total "10 of 24 points", "5 different outfits". Over budget: red "Over budget by X points", the items making up the excess, the suggested luggage size and re-wear change |
| Outfit matrix (US-6.2) | Table: rows are items, columns are days, a dot where worn. Scrolls horizontally on phones |
| Buy before you go (US-6.5) | U2 gap cards with search links. Hidden when there are no gaps |
| Packing rules (US-6.3) | Per category: "Repeat freely" / "Repeat after [N] days" / "Never repeat". "Save and re-plan" starts the job (BR-RW4) |
| Refine (US-8.1) | Text area (2,000-character counter), examples ("swap the blazer on day 2 for something warmer", "no skirts this trip"), "Refine plan". Disabled while a job runs |

## Interaction flows

1. New trip → parse (spinner, synchronous, 60 s deadline) → review page → confirm → trip page in "Planning" state with live progress → plan appears when the job completes.
2. Refine → spinner → page reloads with the "Changed" banner, or an error with the previous plan kept.
3. Save rules → trip page returns to "Planning" → new plan.
4. Refresh weather → day cards update; mismatched days are highlighted.

## Form validation

| Field | Client | Server |
| --- | --- | --- |
| Itinerary text | `maxlength=20000`, required if no PDF | BR-IT1 |
| PDF | `accept=application/pdf` | 5 MB, 20 pages, text present (BR-IT1) |
| Start date | date input | Required when the text has no full dates (BR-IT3) |
| Day rows | required city | Consecutive dates, ≤ 14 days, geocoded cities (BR-IT4 to BR-IT6) |
| Re-wear N | number 1–7 | BR-RW1 |
| Feedback | `maxlength=2000`, required | BR-TR1 |

All forms post with the CSRF/Origin protections from U1. Errors render inline with the catalog's user messages.

## Accessibility

Day cards use headings per day; the matrix has row and column headers and a text summary ("Navy blazer: days 1, 3"); status pills include text, not only color; progress updates use `aria-live="polite"`.
