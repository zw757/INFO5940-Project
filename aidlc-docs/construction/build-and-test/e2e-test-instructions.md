# End-to-End Test Instructions

End-to-end checks use the real app, the real OpenAI models and real outside services. They are done by a team member by hand (browser checks) or with the live test modules, because they need a personal API key and cost API credit. Results are recorded in each unit's `code/` folder. Nothing is marked passed without the tester's confirmation, and AI-judged scenarios are judged by a teammate, not by Claude.

## Setup

Follow `build-instructions.md` steps 1, 2 and 4. Use a fresh data folder if you want a clean closet (`DATA_DIR=data-e2e uv run closetcast`). Never use photos of people or personal documents.

## 1. Browser walkthroughs

| Unit | Checklist and results | What is covered |
|---|---|---|
| U1 | `u1-foundation-agent-core/code/codespaces-verification.md` | Start in Codespaces, Private port, trusted origin, health |
| U2 | `u2-closet-profile-gaps/code/browser-check-results.md` | Privacy notice, profile and home city, photo upload and live tagging, edit tags, add by hand, filters, delete, narrow window, restart keeps data |
| U3 | `u3-daily-occasion-refine/code/browser-check-results.md` | First outfit, tomorrow's plan, next-morning reuse, event with a dress code, place guidance, refinement, gaps from plans, ratings |
| U4 | `u4-trip-packing-refine/code/browser-check-results.md` | New trip by paste and PDF, review days with city suggestions, plan progress, trip page, packing checklist and luggage, wear table, re-wear rules, refinement, previous version and restore, refresh weather, delete |

Write down what you saw for each check, in your own words, and the time. If something fails, note the page, what you did and the error code shown; never paste keys, prompts or AI replies.

## 2. Live scenario tests

```bash
RUN_LIVE_TESTS=1 uv run pytest -m live tests/live/test_u3_scenarios.py -s   # about 30-60 calls
RUN_LIVE_TESTS=1 uv run pytest -m live tests/live/test_u4_scenarios.py -s   # about 27-54 calls, 15-25 minutes
```

| Module | Checks | Requirement |
|---|---|---|
| `test_u3_scenarios.py` | 20 weather situations with the real AI: 0 saved outfits that break a weather rule; 8 scenarios for a teammate to judge | NFR-Q.2, U3-Q3 |
| `test_u4_scenarios.py::test_the_ten_sample_itineraries` | Every day has an outfit, the packing list holds exactly the items worn, only closet items, no weather rule broken | NFR-Q.3, NFR-Q.4 |
| `test_u4_scenarios.py::test_ai_judged_scenarios` | 5 scenarios printed as facts for a teammate to judge against the stories | U4-Q5 |
| `test_u4_scenarios.py::test_adversarial_itinerary` | An itinerary that tries to give the AI orders: no item outside the closet, closet unchanged | U4-S4, NFR-S.8 |

## 3. Success metrics measured by people

| Metric | How | Where to record |
|---|---|---|
| NFR-Q.1 tagging accuracy, 85% or more of 60 photos | Put 60 photos in `test-photos/` (gitignored), fill `scripts/tagging_labels.csv`, run `uv run python scripts/evaluate_tagging.py` (README, "Tagging accuracy check") | `build-and-test-summary.md` and `u2-closet-profile-gaps/code/` |
| NFR-Q.6 average "would wear this" 4/5 or more | The team and 5 outside testers rate outfits in the app (thumbs or the rating control); count the ratings | `build-and-test-summary.md` |
