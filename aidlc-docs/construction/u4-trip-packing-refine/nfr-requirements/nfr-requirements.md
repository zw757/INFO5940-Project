# NFR Requirements: U4 Trip, Packing & Trip Refinement

**Stage**: CONSTRUCTION - NFR Requirements (U4)
**Decisions applied**:
- U4 NFR plan Q1 to Q11: all A, except Q2 = B; Q9 = A following Katherine Yang's timezone design (`timezone-proposal.md`, U3-X1 to X4);
- assumptions 1 to 5;
- the approved U4 functional design.

**Builds on**: `requirements.md` section 5 and the U1, U2 and U3 NFR requirements, which apply unchanged unless stated.

IDs are referenced by tests and by Build and Test.

---

## 1. Scale

| ID | Requirement |
| --- | --- |
| U4-SC1 | One local user, up to 500 closet items, trips of up to 14 days with up to 2 cities per day. Trips are kept without a limit, including drafts; the user can delete any trip (assumption 3) |
| U4-SC2 | A trip plan is stored as JSON columns on one trip row (days, outfits, packing, gaps, weather snapshot), written in **one transaction**; under 100 KB for a 14-day trip (assumption 2) |
| U4-SC3 | **What the AI sees** (Q3): trip planning sends only the **capsule items** in U3's compact form (ID, category, description, colors, pattern, formality, warmth, rain suitability, seasons). Refinement sends **every non-deleted closet item** in the same compact form, because the user may ask for an unpacked item (BR-TR3). Live runs record token counts |

## 2. Performance

| ID | Requirement | Verified by |
| --- | --- | --- |
| U4-P1 | **Targets, measured, not enforced** (Q1), as the median of 5 live runs recorded with model names, token counts, day count and place count in Build and Test: **7-day trip plan 90 s** or less, from confirm to "Ready" (NFR-P.1); itinerary parsing **10 s** or less; trip refinement **30 s** or less | Live measurement |
| U4-P2 | **Trip target missed** (Q1): first shorten the context (fewer place-norm lines, shorter item descriptions), then the prompt, measuring after each. If still above 90 s, report the real median and its breakdown (weather, places, AI, packing). It does not block the final submission | Build and Test record |
| U4-P3 | **Place lookups** (Q2 = B): **every** place in the confirmed itinerary is looked up, through U1's limiter (1 request per second), 10 s timeout and 30-day cache. Cached places cost no time. Long trips with many uncached places may exceed U4-P1; the Build and Test record states the place count. Duplicate places across days are looked up once per trip | Unit tests with a fake clock; live measurement |
| U4-P4 | Weather: **one Open-Meteo call per city per date range** (forecast and historical separately), not one per day (assumption 1). Repeated lookups use U1's cache | Unit test counting calls |
| U4-P5 | **Capsule search** (Q4): `select_capsule` takes **2 s** or less for a 14-day trip with 500 items. Hard limit of **200,000 checked combinations**; when reached, the best feasible capsule found so far is kept and a warning is logged (count only). The search order is fixed, so the result stays deterministic | Automated timing test; unit test for the limit |
| U4-P6 | `pack` and the trip validator take **100 ms** or less together for a 14-day trip with 500 items | Automated timing test |
| U4-P7 | Pages without AI respond in **1 s** or less: the trips list with 50 trips, a saved 14-day trip page, and the review page (Q10, U1-P3) | Automated timing tests |
| U4-P8 | Trip planning is one AI call plus at most one validation retry; parsing is one structured call; refinement is one call plus at most one retry (BR-TP1, BR-TR4, BR-TR5). No agent tools | Unit test: the use case configs have empty `allowed_tools` |

## 3. Reliability

| ID | Requirement |
| --- | --- |
| U4-R1 | U1's timeouts, retries, job attempts and deadlines apply without change (U1-R1 to R9, U1-P1). Parsing and refinement are synchronous within the 60 s deadline; planning is a `plan_trip` job |
| U4-R2 | **Failed planning** (Q5): after the last attempt the trip shows "Planning failed", the error's user message and "Try again", which re-queues the job. If the trip already had a ready plan (re-plan, re-wear change), that plan is **kept and shown** until a new plan succeeds |
| U4-R3 | **Interrupted planning** (Q5): a job running when the app closes returns to the queue at startup (U1-R9) and starts again from the first step; weather and places come from the cache |
| U4-R4 | A new plan replaces the old one in **one transaction**; no half-saved trip ever exists (assumption 2) |
| U4-R5 | **Concurrent changes** (assumption 5): refinements from two tabs: last to finish wins. Refinement, re-wear changes and "Re-plan" are refused with `TRIP_NOT_READY` while a planning job runs; buttons are disabled meanwhile |
| U4-R6 | Degradation: with no key, an AI outage or quota errors, saved trips, packing lists, matrices and weather refresh still work. AI actions return U1's codes and keep the saved plan (NFR-R.3, BR-ST2) |
| U4-R7 | Nominatim failure or no result gives generic, labeled guidance for that place; Open-Meteo failure for a forecast date falls back to typical weather with its reason (NFR-R.4). Planning goes ahead |

## 4. Security and Privacy

| ID | Requirement | Rule |
| --- | --- | --- |
| U4-S1 | Every U4 POST route uses U1's Origin check and body limits: 1 MB for form routes, the PDF upload limit (5 MB) for `/trips/parse`. AI routes call `ensure_ai_allowed` first | SECURITY-05, -08 |
| U4-S2 | Input limits: itinerary 20,000 characters; PDF 5 MB and 20 pages; city, place 100; activity 60; feedback 2,000; 14 days; 10 places and 10 activities per day (FD entities) | SECURITY-05 |
| U4-S3 | Itinerary text, PDF text and feedback reach the AI only as delimited user data; parsing, planning and refinement have **no tools**. Every AI output is parsed by a strict model and validated before saving (FR-9.4, BR-TP3) | SECURITY-13, -15 |
| U4-S4 | **Prompt-injection tests** (Q6), in CI with the fake LLM: (1) the itinerary is passed only as delimited data and the parse call has no tools; (2) instruction-like text in a parsed day is kept as plain text within field limits and changes no behaviour; (3) the validator rejects items outside the capsule (planning) or the closet (refinement), whatever the AI returns. Plus **one live run** with an adversarial itinerary before the demo, recorded as pass or fail | SECURITY-11, NFR-S.8 |
| U4-S5 | Logs: use case, outcome, error code, latency, token counts, retry flag, day count, place count and item counts only. Never itinerary text, cities, places, activities, feedback, explanations or prompts (assumption 4) | SECURITY-03 |
| U4-S6 | Cities and places reach Open-Meteo and Nominatim only as URL-encoded query parameters to the fixed hosts, with U1's `User-Agent`. Both services are already in the privacy notice v2 and the "External services" setup section (U3-S7); itinerary places are covered by the same disclosure | SECURITY-11 |
| U4-S7 | **AI request limits** (Q11): no app limit. The OpenAI spending limit is the budget control (D21); token counts are logged (NFR-R.7); buttons are disabled while a job or request runs; only one `plan_trip` job runs at a time (U1-R6) | SECURITY-11 (accepted risk for a single local user) |
| U4-S8 | Sample itineraries, PDFs and closets in fixtures are invented; no real personal travel data, names, booking codes or keys | SECURITY-12 |

## 5. Quality of Results

| ID | Requirement | Verified by |
| --- | --- | --- |
| U4-Q1 | **NFR-Q.4** (Q7): 10 sample itineraries committed as fixtures (text and PDF, 2 to 14 days, at least 3 multi-city and 2 with travel days). CI runs all 10 with the fake LLM and checks: every day has an outfit, every used item is in the checklist, nothing else is. One live run each before the demo, recorded | CI tests; live record |
| U4-Q2 | **NFR-Q.5** (Q7): a committed sample closet of about 40 items and a 5-day carry-on trip. CI checks the capsule has **12 items or fewer** and allows **5 or more distinct bases** (top and bottom pair, or dress; FQ2 = C) | CI test |
| U4-Q3 | **NFR-Q.3**: 100% closet faithfulness. Property and example tests: planning uses only capsule items, refinement only owned non-deleted items | CI tests |
| U4-Q4 | **NFR-Q.2** for trips: every saved trip day passes `check_weather_fit` for its combined needs (BR-TD2). Covered by the validator tests and the 10 fixtures | CI tests |
| U4-Q5 | **AI-judged criteria** (Q8): one live scenario each for US-5.5 (place norms followed), US-5.6 (explanation mentions the day's weather and activities), US-8.1 (only the named day changes), US-8.3 (swapped-in sweater is packed) and the travel-day criterion of US-5.3 (outfit suits both cities). Judged pass or fail by a teammate before the final submission; a failure allows a prompt fix and re-run at most twice, then the real result is reported. Record pass or fail and a one-line note, never prompt or response text | Live record in Build and Test |
| U4-Q6 | **Property-based tests** (PBT): properties P1 to P9 of the functional design, including the brute-force oracle for `select_capsule` on small inputs (P4, PBT-05) and determinism (P3). Example tests are kept alongside (PBT-10) | CI (Hypothesis `ci` profile) |

## 6. Maintainability

| ID | Requirement |
| --- | --- |
| U4-M1 | `select_capsule`, `pack`, bulk scoring, re-wear checks and the trip validator are pure functions in `domain/`, covered at 80% or more (NFR-M.4) |
| U4-M2 | All non-live tests use U1's fake LLM and mocked HTTP; recorded Open-Meteo and Nominatim responses are allowed (U1-M2) |
| U4-M3 | Live tests (`@pytest.mark.live`) for parsing, planning and refinement run only with `RUN_LIVE_TESTS=1` (NFR-M.6) |
| U4-M4 | U4 changes to shared files are additive and go through a pull request reviewed by all three members (see `tech-stack-decisions.md` section 3) |

## 7. Usability and Accessibility

| ID | Requirement |
| --- | --- |
| U4-U1 | **Progress** (Q10): the five job steps are shown in an `aria-live="polite"` region, polled every **2 s** by HTMX; polling stops when the job ends |
| U4-U2 | **Long pages** (Q10): a "Jump to" bar links to Days, Packing, Matrix and Buy before you go. The matrix scrolls sideways inside its own box, with row and column headers and a text summary per item. Laptop screens only (NFR-U.3) **The matrix is no longer on the page** (updated 2026-12-15, Katherine Yang's change request) |
| U4-U3 | WCAG 2.1 AA: U1's HTML check helper on every U4 page; manual axe run before the final submission (NFR-U.1, U.2) |
| U4-U4 | Temperatures shown in the profile's unit (NFR-U.4). The visible weather fetch timestamp was removed in the U4 page follow-up. |

## 8. Dates and Timezone (Q9 = A, following Katherine Yang's design)

| ID | Requirement |
| --- | --- |
| U4-X1 | "Today" for trips (the 16-day forecast boundary, "Past" labels, dates without a year) comes from U1's `Clock`, implemented exactly as `timezone-proposal.md` and U3-X1 to X3 describe: optional `CLOSETCAST_TIMEZONE`, fallback to the computer's timezone, a UTC warning, `tzdata` on Windows only |
| U4-X2 | **U4 builds it** as a **separate, small cross-unit pull request** before U4's own code, reviewed by all three members. It needs every sign-off in `timezone-proposal.md` section 4 first; **May Wu's (U2) review is still open**, and each reviewer ticks their own box |
| U4-X3 | Until that pull request is merged, U4 follows Katherine Yang's interim rule (U3-X4): start the app in Codespaces with `TZ=America/New_York`; live checks record the timezone used. U4 code adds no workaround of its own |

## 9. Extension Compliance

| Rule | Status | Note |
| --- | --- | --- |
| SECURITY-01 | Compliant | No new data stores outside SQLite; HTTPS for all outbound calls |
| SECURITY-03 | Compliant | U4-S5 |
| SECURITY-04, -09 | N/A | Headers and error handling come from U1 unchanged |
| SECURITY-05 | Compliant | U4-S1, U4-S2 |
| SECURITY-08 | Compliant | U4-S1 |
| SECURITY-10 | Compliant | No new runtime dependency for U4; `tzdata` (Windows only) is pinned and audited with U4-X1 |
| SECURITY-11 | Compliant | U4-S4, U4-S6, U4-S7; misuse cases from NFR-S.8 tested |
| SECURITY-12 | Compliant | U4-S8 |
| SECURITY-13, -15 | Compliant | U4-S3; fail closed on invalid AI output |
| SECURITY-02, -06, -07, -14 | N/A | No new network endpoints, accounts or infrastructure beyond U1 |
| PBT-01 | Compliant | Properties P1 to P9 identified in Functional Design |
| PBT-02 to PBT-10 | Planned | U4-Q6; applied at Code Generation |
