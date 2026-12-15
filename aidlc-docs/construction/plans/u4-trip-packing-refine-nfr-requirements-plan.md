# NFR Requirements Plan: U4 Trip, Packing & Trip Refinement

**Stage**: CONSTRUCTION - NFR Requirements (U4)
**Unit**: U4 Trip, Packing & Trip Refinement (owner: Emma Dai)
**Inputs**:
- the U4 functional design (approved 2026-12-14T23:57:43Z);
- U1, U2 and U3 NFR requirements and tech stack decisions;
- `requirements.md` section 5;
- `u3-daily-occasion-refine/timezone-proposal.md`;
- the code on `main` (`d28a530`).

**Extensions in force**: Security Baseline (enabled), Property-Based Testing (enabled, full)

---

## Part A: What Is Already Fixed (Step 1)

These come from the requirements, U1, U2 or U3, and are **not** asked again.

| Category | Already decided |
| --- | --- |
| Scale | One local user, up to 500 items, a handful of trips (U1 section 1). Trips are up to 14 days (U4 BR-IT4) |
| Trip speed | **7-day trip plan 90 s or less** (NFR-P.1). Planning runs as a background job, so the browser is never held open (U1-P1 applies to parsing and refinement only) |
| Timeouts | 30 s for the `fast` model, 45 s for the `agent` model, 10 s for Open-Meteo and Nominatim; 60 s overall for synchronous AI requests (U1-R1, U1-P1) |
| Jobs | `plan_trip`: 1 at a time, 3 attempts with 10 s and 20 s delays, stops at once on key or credit errors, `running` jobs re-queued at startup (U1-R6, R9, NFR-R.3) |
| Places | Nominatim at most 1 request per second; places cached 30 days; stale entries usable up to 1 year when the service fails (NFR-P.2) |
| Weather | Forecast cached 3 h, historical 30 days; typical-weather fallback with its reason (NFR-P.2, NFR-R.4) |
| Security | Localhost only, Origin and Host checks, security headers, body limits, Pydantic limits (itinerary 20,000, feedback 2,000), PDF checks, no user text or prompts in logs (U1-S1 to S17, NFR-S.4) |
| Degradation | Saved trips open without the AI (NFR-R.3, U4 BR-ST2) |
| Quality targets | NFR-Q.3 closet faithfulness 100%; NFR-Q.4 100% day coverage over 10 sample itineraries; NFR-Q.5 5-day carry-on: 12 items or fewer giving 5 or more distinct outfits |
| Testing | Quality gate, coverage at least 80% for `domain/` and `tools/` and 60% overall, Hypothesis profiles, CI, fake LLM in every non-live test (U1-M1 to M5) |
| Accessibility | WCAG 2.1 AA; HTML check helper on every page; manual axe run (U1-U1 to U3) |
| Tech stack | Fixed by U1. U4's design needs **no new runtime dependency** |

### Assumptions (tell Claude if any is wrong)

1. Open-Meteo is called **once per city per date range**, not once per day, so a 14-day, 3-city trip makes about 3 to 6 weather calls.
2. A trip plan (days, outfits, packing, gaps, weather snapshot) is stored as JSON columns on one trip row, written in one transaction. Even a 14-day trip is under 100 KB.
3. Trips are kept without a limit, like U3's plans. Draft trips that are never confirmed are kept too; the user can delete any trip.
4. U4 logs per request or job: use case, outcome, error code, latency, token counts, retry flag, day count and item counts. Never itinerary text, places, feedback, explanations or prompts (NFR-S.2, U3 BR-AV7).
5. Two refinements of the same trip from two tabs: the last one to finish wins, like U3 (U3 Q4 = A). A refinement during a planning job is refused (`TRIP_NOT_READY`).

---

## Part B: Checklist

- [x] B1. Analyze answers; create a clarification file if any answer is unclear
- [x] B2. `nfr-requirements.md`: performance (planning, parsing, refinement, capsule search), context size, reliability, security and privacy, quality measurement, maintainability, usability, timezone
- [x] B3. `tech-stack-decisions.md`: confirm the U1 stack, settings, shared files U4 must change, rejected alternatives
- [x] B4. Apply needed updates to earlier documents
- [x] B5. Security Baseline and PBT compliance summary; present the completion message

---

## Part C: Questions (Step 3)

Write the letter after each `[Answer]:` tag. The recommended option comes first and is only a suggestion.

## Question 1 (Performance: how the 90 s target is checked)
NFR-P.1 says a 7-day trip plan takes 90 s or less. How is it measured, and what about parsing and refinement?

A) **(Recommended)** Like U3: **measured, not enforced**, as the median of 5 live runs recorded in Build and Test. Targets: 7-day trip plan 90 s or less (from confirm to "Ready"); itinerary parsing 10 s or less; trip refinement 30 s or less. If the trip target is missed, try a shorter context first (Question 3), then report the real median. It doesn't block the final submission.

B) Enforced: the job fails if it takes longer than 90 s.

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 2 (Performance: place lookups)
Each place needs a Nominatim lookup at 1 request per second. A 14-day trip with 10 places a day could need 140 lookups, which is over 2 minutes before planning even starts. How many places are looked up?

A) **(Recommended)** At most **3 places per day** and **20 per trip** are looked up, in the order the itinerary lists them; cached places don't count. The rest get generic guidance, labeled as such (NFR-R.4). A 7-day trip then spends 21 s or less on lookups.

B) Look up every place; accept that long trips are slow.

C) No place lookups for trips; generic guidance only.

D) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question 3 (Performance and cost: what the AI sees)
The trip call sends every day's context plus the capsule (usually under 20 items). Refinement may use any closet item (BR-TR3). How is the closet sent for refinement?

A) **(Recommended)** Trip planning: only the capsule items, in U3's compact form. Refinement: every non-deleted item in the compact form (as U3 Q3 = A), since the user may ask for something not packed. Live runs record token counts.

B) Refinement also sends only the top 25 ranked items per category.

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 4 (Performance: capsule search limit)
The capsule search is exact over the top 10 candidates per category (BR-CA7). With a large closet and many slots this could, in rare cases, try very many combinations. What bounds it?

A) **(Recommended)** A **time target of 2 s** for a 14-day trip with 500 items, checked by a test. A hard limit of **200,000 checked combinations**; if it is reached, the search keeps the best feasible capsule found so far and logs a warning (still deterministic, since the order is fixed). The oracle test (P4) runs on small inputs where the limit is never reached.

B) No limit; reduce candidates to 6 per category instead.

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 5 (Reliability: a failed or interrupted planning job)
If planning fails after 3 attempts, or the app is closed mid-job, what does the user see?

A) **(Recommended)** Failed: the trip shows "Planning failed" with the error's message and "Try again", which re-queues the job. An earlier ready plan (from before a re-plan or re-wear change) is **kept and shown** until a new one succeeds. Interrupted: the job resumes at startup (U1-R9) and starts over from the first step; saved weather and places come from the cache.

B) Failed: the earlier plan is discarded; the trip returns to the review page.

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 6 (Security: itinerary prompt injection)
Itinerary text and PDFs come from outside (travel agents, emails). NFR-S.8 names prompt injection through itineraries as a misuse case. How is it tested?

A) **(Recommended)** Three layers, all in CI with the fake LLM: (1) a test that the itinerary is passed only as delimited user data and the parse call has no tools; (2) a test that a parsed day with instruction-like text ("ignore previous instructions…") is treated as plain text and limited by the field lengths; (3) a test that the trip validator rejects outfits with items not in the capsule, whatever the AI says. Plus one live run with an adversarial itinerary before the demo, recorded as pass or fail.

B) Only the CI tests.

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 7 (Quality: NFR-Q.4 and NFR-Q.5)
How are day coverage (NFR-Q.4, 10 sample itineraries) and the 5-day carry-on target (NFR-Q.5) measured?

A) **(Recommended)** NFR-Q.4: 10 sample itineraries committed as fixtures (text and PDF, 2 to 14 days, at least 3 multi-city and 2 with travel days). CI runs them with the fake LLM and checks every day has an outfit and every used item is packed; one live run each before the demo. NFR-Q.5: a committed sample closet of about 40 items and a 5-day carry-on trip; a CI test checks the capsule has 12 items or fewer and allows 5 or more distinct bases (FQ2 = C).

B) Only live runs.

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 8 (Quality: AI-judged acceptance criteria)
Some U4 criteria depend on what the AI writes: US-5.6 (explanation mentions the day's weather and activities), US-5.5 (places' dress norms followed), US-8.1 (only the asked day changes, in spirit), US-8.3 (the swapped-in sweater is packed). How are they tested?

A) **(Recommended)** As U3 (U3 Q7 = A): one live scenario per criterion (about 5), judged pass or fail by a teammate before the final submission. A failure leads to a prompt fix and a re-run at most twice; then the real result is reported. Record pass or fail and a one-line note, never prompt or response text.

B) Each scenario run 3 times; 2 of 3 must pass.

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 9 (Timezone: who implements it)
With your Q20 = A, all reviews of the timezone proposal are complete, but nothing is implemented yet (`CLOSETCAST_TIMEZONE`, the shared clock, the UTC warning). U4 needs it for "today". Who builds it?

A) **(Recommended)** U4 builds it as a **separate small cross-unit pull request** before U4's own code, exactly as the proposal describes (U3-X1 to X3), reviewed by all three members. U4's code then uses the shared clock.

B) It goes inside U4's main pull request.

C) Someone else builds it (name them after [Answer]:); U4 waits.

D) Other (please describe after [Answer]: tag below)

[Answer]: follow what katherine buillt A

## Question 10 (Usability: progress and long pages)
A 14-day trip page is long (day cards, checklist, matrix). How should it behave?

A) **(Recommended)** Progress: the five job steps shown in an `aria-live` region, polled every 2 s by HTMX. The page loads in 1 s or less for a saved 14-day trip (a timing test, as U1-P3). A "Jump to" bar links to Days, Packing, Matrix and Buy before you go. The matrix scrolls sideways inside its box; laptop screens only (NFR-U.3).

B) Also split the trip into tabs.

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 11 (Cost: limits on AI calls)
Planning, re-planning, re-wear changes and refinements each cost an AI call. Should U4 add a limit?

A) **(Recommended)** No app limit, as U3 Q5 = A: the OpenAI spending limit is the budget control (D21), token counts are logged, buttons are disabled while a job or request runs, and only one `plan_trip` job runs at a time.

B) A limit, such as 10 trip plans per hour.

C) Other (please describe after [Answer]: tag below)

[Answer]: A
