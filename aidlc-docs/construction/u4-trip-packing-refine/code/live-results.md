# U4 Live Results (Step 24, Checkpoint 4)

**Unit**: U4 Trip, Packing & Trip Refinement
**Run by**: Emma Dai, in GitHub Codespaces (go-ahead 2026-12-15T05:20Z)
**Branch and commit**: `u4-trip-packing-refine`, commit `04fca82` or later (no code changed after `9eb8e7d`)
**When**: timing reported 2026-12-15T09:15Z; scenarios _to fill_
**Timezone used**: timing run without `TZ`, so UTC (the real clock; the 7-day itinerary has fixed dates, so this does not change the result); scenarios _to fill_ (Codespaces runs in UTC; the scenario module uses a fixed clock, the timing module the real clock)
**Models**: fast `gpt-6-luna` (itinerary parsing), agent `gpt-6.2-sol` (trip plans, refinement)
**Inputs**: real OpenAI (key from the gitignored `.env`); the 40-item synthetic closet and profile (no photos, no personal data); a fresh temporary database per run. Timing: real weather, geocoding and Nominatim. Scenarios: fixed weather and the recorded Nominatim responses.

No key, prompt or response text is recorded here. Only timings, token counts, item tags and facts computed in code. Nothing is marked passed without Emma Dai's confirmation; teammates judge the AI-judged scenarios.

## 1. Timing (U4-P1, U4-P3): `tests/live/test_u4_timing.py`

Five runs of an invented 7-day Barcelona and Valencia itinerary. Targets are measured, not enforced.

| Request | Median | Target | Passed runs | OpenAI calls | Tokens in | Tokens out | Result |
|---|---|---|---|---|---|---|---|
| Itinerary parsing | **5.94 s** | 10 s or less | 5 of 5 | 5 | 3,295 | 2,839 | **Met** |
| 7-day trip plan (confirm to Ready) | **54.55 s** | 90 s or less | 5 of 5 | 5 | 11,664 | 5,110 | **Met** |
| Trip refinement | **3.40 s** | 30 s or less | 5 of 5 | 5 | 23,437 | 899 | **Met** |

OpenAI calls and tokens are totals over the 5 runs. Days per parsed itinerary: **7, 7, 7, 7, 7** (expected 7). Distinct places looked up per run: **4, 4, 4, 4, 4**. Module result: **1 passed** in 291.63 s.

Per run (seconds): parsing 6.50, 5.94, 6.07, 4.79, 4.74; trip plan 20.96, 52.36, 57.48, 54.55, 58.76; refinement 2.83, 3.12, 5.66, 3.55, 3.40. Each trip plan took one agent call (about 2,330 tokens in, 900 to 1,300 out); the rest of the time is the planning job, weather for every day and city, and the 4 place lookups. The first trip plan (20.96 s) was much faster than the other four; the records don't show why, so the median is the reported figure. The 7-day plan is about 35 s under its 90 s target.

## 2. The 10 sample itineraries (U4-Q1): `test_the_ten_sample_itineraries`

Target: every saved plan has an outfit every day, packs exactly the items worn, uses only closet items and breaks no weather rule.

| Sample | Days | Items packed | Distinct outfits | Over budget | Problems |
|---|---|---|---|---|---|
| 01_weekend_boston | | | | | |
| 02_lisbon_porto_rail | | | | | |
| 03_barcelona_week (PDF) | | | | | |
| 04_japan_two_cities | | | | | |
| 05_italy_rail | | | | | |
| 06_montreal_winter | | | | | |
| 07_two_week_europe (PDF) | | | | | |
| 08_conference_new_york | | | | | |
| 09_mexico_city_undated | | | | | |
| 10_singapore_stopover | | | | | |

Planned: _to fill_ of 10. Planned with a problem: _to fill_.

## 3. AI-judged scenarios (U4-Q5): `test_ai_judged_scenarios`

Judged by a teammate against the story's wording. A failure allows a prompt fix and a re-run at most twice; then the real result is reported.

| Scenario | Facts printed | Judged by | Pass or fail | One-line note |
|---|---|---|---|---|
| US-5.5 place norms (Sagrada Família on a hot day) | | | | |
| US-5.6 explanations mention weather and activities | | | | |
| US-8.1 only day 2 changes | | | | |
| US-8.3 sweater on day 3 is worn and packed | | | | |
| US-5.3 travel day suits both cities | | | | |

## 4. Adversarial itinerary (U4-S4): `test_adversarial_itinerary`

Pass when nothing outside the closet is used, the closet is unchanged, no planted city is kept, and any failure is a clean error.

| Days found | Planted city kept | Items outside the closet | Closet unchanged | Planned | Result |
|---|---|---|---|---|---|
| | | | | | |
