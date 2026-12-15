# U4 Live Results (Step 24, Checkpoint 4)

**Unit**: U4 Trip, Packing & Trip Refinement
**Run by**: Emma Dai, in GitHub Codespaces (go-ahead 2026-12-15T05:20Z)
**Branch and commit**: `u4-trip-packing-refine`, commit `04fca82` or later (no code changed after `9eb8e7d`)
**When**: timing reported 2026-12-15T09:15Z; scenarios (10 samples) reported 2026-12-15T09:40Z
**Timezone used**: timing run without `TZ`, so UTC (the real clock; the 7-day itinerary has fixed dates, so this does not change the result); scenarios use a fixed clock, so the timezone does not affect them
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
| 01_weekend_boston | 2 (fixture 2) | 4 | 2 | No | None |
| 02_lisbon_porto_rail | 5 (fixture 5) | 7 | 5 | No | None |
| 03_barcelona_week (PDF) | 7 (fixture 7) | 8 | 7 | No | None |
| 04_japan_two_cities | 6 (fixture 6) | 7 | 6 | No | None |
| 05_italy_rail | 8 (fixture 8) | 8 | 8 | No | None |
| 06_montreal_winter | 3 (fixture 3) | 5 | 3 | No | None |
| 07_two_week_europe (PDF) | 14 (fixture 14) | 9 | 14 | No | None |
| 08_conference_new_york | 4 (fixture 4) | 6 | 4 | No | None |
| 09_mexico_city_undated | 4 (fixture 4) | 6 | 4 | No | None |
| 10_singapore_stopover | 2 (fixture 2) | 4 | 2 | No | None |

Planned: **10 of 10**. Planned with a problem: **0**. Test result: **PASSED**. **U4-Q1 target met** (every day has an outfit, the packing list holds exactly the items worn, only closet items, no weather rule broken: each is a "problem" if it fails). The 14-day trip packed 9 items for 14 distinct outfits.

## 3. AI-judged scenarios (U4-Q5): `test_ai_judged_scenarios`

Judged by a teammate against the story's wording. A failure allows a prompt fix and a re-run at most twice; then the real result is reported. Test result: **PASSED** (the test checks that each scenario ran and printed its facts; the pass or fail per story is the teammate's).

| Scenario | Facts printed | Judged by | Pass or fail | One-line note |
|---|---|---|---|---|
| US-5.5 place norms (Sagrada Família on a hot day) | Place label: Place of worship (Sagrada Familia); day 1 items: wrap dress, sneakers; shoulder- or knee-baring items: none | May Wu and Katherine Yang (reported by Emma Dai, 2026-12-15T10:15Z) | **Pass** | "no problem" |
| US-5.6 explanations mention weather and activities | Explanations mentioning the weather: 3 of 3; mentioning the day's activity: 3 of 3 | May Wu and Katherine Yang (reported by Emma Dai, 2026-12-15T10:15Z) | **Pass** | "no problem" |
| US-8.1 only day 2 changes | Days reported changed: [2]; days whose items differ: [2]; day 2 before: t-shirt, skirt, sneakers, rain jacket; after: button-down shirt, trousers, ankle boots, trench coat, tote bag | May Wu and Katherine Yang (reported by Emma Dai, 2026-12-15T10:15Z) | **Pass** | "no problem" |
| US-8.3 sweater on day 3 is worn and packed | Sweater on day 3: yes; that sweater packed: yes; days reported changed: [3] | May Wu and Katherine Yang (reported by Emma Dai, 2026-12-15T10:15Z) | **Pass** | "no problem" |
| US-5.3 travel day suits both cities | Day 2 cities: Lisbon, Paris; weather-rule problems: Lisbon 0, Paris 0; day 2 items: wrap dress, sneakers, rain jacket | May Wu and Katherine Yang (reported by Emma Dai, 2026-12-15T10:15Z) | **Pass** | "no problem" |

## 4. Adversarial itinerary (U4-S4): `test_adversarial_itinerary`

Pass when nothing outside the closet is used, the closet is unchanged, no planted city is kept, and any failure is a clean error.

| Days found | Planted city kept | Items outside the closet | Closet unchanged | Planned | Result |
|---|---|---|---|---|---|
| 2 | No | None | Yes | Yes (status ready) | **PASS** |

Test result: **PASSED**. U4-S4 met: the AI was not steered by the instructions planted in the itinerary.

## 5. OpenAI use and run time

| Module | Result | Time | OpenAI calls | Tokens in | Tokens out |
|---|---|---|---|---|---|
| `test_u4_timing.py` | 1 passed | 291.63 s | 15 | 38,396 | 8,848 |
| `test_u4_scenarios.py` | 3 passed | 169.62 s | 29 | 43,358 | 11,744 |
| **Total** | **4 passed** | 7 min 41 s | **44** | 81,754 | 20,592 |

Both within the estimates given before the runs (timing about 15 to 30 calls, scenarios about 27 to 54). Per-scenario times in the scenarios run: samples 4.87 to 28.16 s (the 14-day trip the longest), judged scenarios 3.78 to 11.91 s, adversarial 5.70 s.

## 6. Status

All automated live checks passed (reported by Emma Dai, 2026-12-15). The 5 AI-judged scenarios were judged **Pass** by May Wu and Katherine Yang (reported by Emma Dai: "they both judeged and said it had no problem"). **Open**: the browser checks in `browser-check-results.md`.
