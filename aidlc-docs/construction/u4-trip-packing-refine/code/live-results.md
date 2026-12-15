# U4 Live Results (Step 24, Checkpoint 4)

**Unit**: U4 Trip, Packing & Trip Refinement
**Run by**: Emma Dai, in GitHub Codespaces (go-ahead 2026-12-15T05:20Z)
**Branch and commit**: `u4-trip-packing-refine`, commit: _to fill_
**When**: _to fill_
**Timezone used**: _to fill_ (Codespaces runs in UTC; the scenario module uses a fixed clock, the timing module the real clock)
**Models**: fast `gpt-6-luna` (itinerary parsing), agent `gpt-6.2-sol` (trip plans, refinement)
**Inputs**: real OpenAI (key from the gitignored `.env`); the 40-item synthetic closet and profile (no photos, no personal data); a fresh temporary database per run. Timing: real weather, geocoding and Nominatim. Scenarios: fixed weather and the recorded Nominatim responses.

No key, prompt or response text is recorded here. Only timings, token counts, item tags and facts computed in code. Nothing is marked passed without Emma Dai's confirmation; teammates judge the AI-judged scenarios.

## 1. Timing (U4-P1, U4-P3): `tests/live/test_u4_timing.py`

Five runs of an invented 7-day Barcelona and Valencia itinerary. Targets are measured, not enforced.

| Request | Median | Target | Passed runs | OpenAI calls | Tokens in | Tokens out | Result |
|---|---|---|---|---|---|---|---|
| Itinerary parsing | | 10 s or less | | | | | |
| 7-day trip plan (confirm to Ready) | | 90 s or less | | | | | |
| Trip refinement | | 30 s or less | | | | | |

Days per parsed itinerary: _to fill_ (expected 7). Distinct places looked up per run: _to fill_.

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
