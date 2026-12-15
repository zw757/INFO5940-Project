# U4 Frontend Summary

**Unit**: U4 Trip, Packing & Trip Refinement
**Plan steps**: 18 (pages), 19 (page tests)
**Stories**: US-5.1 to US-5.7, US-6.1 to US-6.5, US-8.1, US-8.3
**Created**: 2026-12-15

## 1. Pages (`web/routes/trips.py`, `web/trip_views.py`, `web/templates/trips/`)

| Route | Page or action |
|---|---|
| `GET /trips` | List: title, dates, luggage, status (Draft, Planning, Ready, Failed, Past) |
| `GET /trips/new` | Paste text or upload a PDF, optional first day, luggage cards; "Type the days myself" |
| `POST /trips/parse` | Parse, then 303 to the review page; errors re-render the form with the text kept |
| `POST /trips/blank` | A blank draft, then the review page |
| `GET`/`POST /trips/{id}/review` | Review form: per day date, city, arriving city (travel day), places, activities. Actions: `add_day`, `remove_day-N`, `save`, `confirm`. "Add" and "Remove" are submit buttons re-rendered by the server (no scripts) |
| `GET /trips/{id}` | Trip page (below); `?version=previous` is the read-only previous version with Restore; `?misfit=2,3` marks days after a weather refresh |
| `GET /trips/{id}/progress` | Progress partial polled by HTMX every 2 s (`aria-live`); answers `HX-Refresh: true` once planning has ended |
| `GET /trips/{id}/days/{day}/items/{item}/swap` | Loads same-category closet choices into the trip dialog. The link opens a standalone chooser without JavaScript. |
| `POST /trips/{id}/days/{day}/items/{item}/swap` | Saves the swap and refreshes the trip at the edited day. Invalid or stale submissions are explained in the chooser. |
| `POST /trips/{id}/replan`, `/settings`, `/refresh-weather`, `/refine`, `/restore`, `/delete` | 303 back to the trip (or list); errors re-render the trip page with the alert and field errors |

The trip page, top to bottom: title and summary; planning progress (the last good plan stays below it) or the failure note with "Try again"; "What changed"; the Jump-to bar; day cards, one full-width row per day (day number and date above the left edge; left: route, travel-day badge, one compact weather line per city with its source as a small tag, other weather notes, plans as tags, places with their type; right: items with "removed from closet", uncovered notes, and "Why this outfit", a disclosure holding the explanation and the place recommendations; weather misfit note); packing list (whether it should fit the luggage, item count, distinct outfits, over-budget message, re-wear conflicts, travel-day group, checkboxes per category that are not saved); "Buy before you go"; packing rules (luggage and one re-wear dropdown per category); "Change this plan"; Refresh weather, previous version and Edit days; Delete.

## 2. Conventions

- Every page uses `render(... PageContext(...))` and U1's base layout: one `h1`, `lang`, landmarks, labels and hints tied with `aria-describedby`, field errors with `aria-invalid`.
- No inline scripts or styles (CSP). `/static/u3.js` handles `data-busy` forms and counters. `data-testid` on every interactive element.
- AI buttons are disabled with the AI banner when AI is not configured; AI actions redirect to the privacy notice when it isn't accepted.
- View models are computed in code from the saved trip; the pages make no AI, weather or place request.

**Deviation**: items to buy are shown once, in the trip-level "Buy before you go" section; day cards show the uncovered notes instead of per-day to-buy cards.

**Manual swaps (US-8.4)**: The pencil icon in the top-right corner of each item photo opens a keyboard-accessible dialog with other available items from the same category. Saving updates the one outfit, checklist, packing totals, and gap suggestions. Restore the previous trip version to undo the swap.

## 3. Layout Fixes (2026-12-15, from Emma Dai's browser check)

Day cards stack as full-width rows with small item tiles and a short vertical connector near the left edge between consecutive cards. The rows use two columns from 48rem and one below. Checklist groups side by side; text inside checkbox and radio labels wrapped in a `span` so Pico's `input + small` rule doesn't pull point counts over the controls; luggage budgets inline; re-wear rules as small cards; review days as bordered cards with fields in columns; one `.trip-actions` row per page; the Jump-to chips kept together. CSS in the "U4 trip pages" section of `static/app.css`.

**City suggestions, live** (2026-12-15, later the same day, Emma Dai: "or just get rid of the dropdown city completely, only suggest a valid city once typed. if no city name is found just keep it as it is"): the fixed list below is removed (`standard_cities.py` and its test deleted; it also missed "Ithaca, NY" and held "Istanbul, Turkey", which the geocoder rejects). Now `static/trips.js` waits for 3 letters and a 300 ms pause, then calls `GET /trips/city-suggestions?q=` (`Geocoder.suggest`: one Open-Meteo search, no retry, not cached, never raises, typed text never logged) and fills the empty `<datalist>` with up to 6 populated places as "City, Region, Country"; airports and other features are left out. The field itself is never changed, so a city with no match stays as typed. Without JavaScript the field is a plain text box. Geocoding also accepts state and country abbreviations (BR-G3 clarification). Tests: suggestion and abbreviation tests in `tests/unit/tools/test_geocoding.py` and `tests/unit/domain/test_geocoding_rules.py`; `test_city_fields_ask_for_suggestions_while_typing` and `test_city_suggestions` in `test_u4_pages.py`. Browser check (Claude, headless Chromium, real Open-Meteo): typing "Ithaca" listed Ithaca, New York and five other Ithacas; "Qwzxville" got no suggestions and stayed as typed. This check found a missing space between two attributes, now fixed and covered by a test.

**City suggestions, first version (replaced)**: the review page's "City" and "Arriving in" fields use one `<datalist id="trip-city-choices">` of 94 standard cities from `domain/standard_cities.py`, written "City, State" (US) or "City, Country" so the geocoder's qualifier rule picks the right one. It is a suggestion list, not a closed `<select>`: any other city can still be typed and is checked by geocoding as before. Tests: `tests/unit/domain/test_standard_cities.py` (each entry is a valid city input with a qualifier; no duplicates) and `test_city_fields_suggest_standard_cities` in `test_u4_pages.py`.

**Re-wear warnings grouped** (2026-12-15, Emma Dai's browser check): the domain reports each pair of wears that breaks a rule, so an item worn on 4 days gave 3 notices. `trip_views.conflict_lines` now gives one line per item and rule with every day ("days 1, 2, 3 and 4"), shown in one notice (`trip-rewear-conflicts`). Test: `tests/unit/test_u4_trip_views.py`.

**Simpler trip pages** (2026-12-15, Katherine Yang):
- Review page: the grey hint under each day field is removed. Short examples sit inside the empty boxes ("Travel days only", "Art museum, Old Town", "Hiking, dinner"). Places and activities get half a row each, so long entries are easier to read.
- Trip page: the "What you wear each day" table is removed (FR-6.4, US-6.2 updated). `PackingResult.matrix` is still computed and saved; only `MatrixView` is gone.
- Packing rules: one dropdown per category (form field `rewear-<category>`: `free`, `1` to `7`, `never`) replaces three radio buttons and a number box. The rules themselves (BR-RW1 to BR-RW4) and the JSON API are unchanged.
- Bulk points are no longer shown (luggage cards, packing summary, checklist, over-budget message). The page says "Should fit your carry-on" or "This may not fit your carry-on", with the bulkiest items, the next size that should fit and the re-wear change that helps most. `packing.overflow_message` builds the text from the saved parts, so older plans read the same. Scores and budgets (BR-BK1, BR-BK2) are unchanged and the JSON API still returns them.

## 4. Tests

`tests/integration/test_u4_pages.py` (16): the main flow, refine with previous version and restore, settings re-plan with the progress partial, form errors, refresh weather, delete, PDF upload, new-trip errors, add/remove/save days and the 14-day cap, undated itinerary, typing days by hand, privacy notice first, escaping, security headers, unreadable trips, and speed (50 trips and a 14-day trip: list, trip, review and new pages under 1 s). Every full page passes `check_page`.
