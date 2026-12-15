# U4 Browser Check Results (Step 24, Checkpoint 4)

**Unit**: U4 Trip, Packing & Trip Refinement
**Checked by**: Emma Dai, in her own browser
**Environment**: GitHub Codespaces; app started with `TZ=America/New_York uv run closetcast` from branch `u4-trip-packing-refine` (commit `04fca82` or later; no code change after `9eb8e7d`); port 8000 forwarded with visibility **Private**; real OpenAI API from `.env`
**Timezone used**: America/New_York (`TZ=America/New_York`)

Results are recorded only as Emma Dai confirms them. A check that can't be run stays empty. No keys, prompts, AI responses or photos are recorded.

## Results

| Check | What to check | Result | Confirmed |
|---|---|---|---|
| J3 multi-city trip | Paste a multi-city itinerary on `/trips/new`; the review page shows the days; confirm; the trip page shows progress, then day cards, packing list, wear table and "Buy before you go"; it is listed on `/trips` | **Passed** ("1 and 2 worked") | Emma Dai, 2026-12-15T10:35Z |
| Two-city travel day | A day with two cities shows "Travel day", weather for both cities, and the travel-day items in "Wear on the travel day" | **Passed** ("1 and 2 worked") | Emma Dai, 2026-12-15T10:35Z |
| Over-budget luggage | Choose "Personal item" for a long trip; the packing list shows the over-budget message, the items over and the next size that fits; no day is dropped | **Passed** on the third try, after adding items: "14 of 12 points"; message "Over budget by 2 points. Every day still has its outfit. A carry-on would fit. Let bottoms repeat after 2 days to save 6 points."; "Over the limit: blue solid jeans"; all 4 days kept (screenshot). Earlier tries: under budget, so no message (correct); then the whole closet packed at 7 points with re-wear warnings, one per pair of days (fixed to one line per item). Layout fix: the notice's lines sat side by side, now stacked. Open question: the "save 6 points" figure compares the AI's plan with the optimizer's capsule (see audit) | Emma Dai, 2026-12-15T11:20Z |
| Re-wear change | Change a re-wear rule in "Packing rules" and "Save and re-plan"; progress shows, then the new plan; "See previous version" appears | **Passed** ("4-7 passed") | Emma Dai, 2026-12-15T11:40Z |
| Refine one day | "Change this plan" naming one day; only that day changes and is labeled in "What changed" | **Passed** ("4-7 passed") | Emma Dai, 2026-12-15T11:40Z |
| Previous version and restore | "See previous version" is read-only; "Restore this version" brings it back | **Passed** ("4-7 passed") | Emma Dai, 2026-12-15T11:40Z |
| Deleted item | Delete an item used in the trip from `/closet`; the trip still shows it, labeled "removed from closet" | **Passed** ("4-7 passed") | Emma Dai, 2026-12-15T11:40Z |

## Summary

All 7 checks **passed** (Emma Dai, 2026-12-15), plus the standard-city suggestions on the review page ("Dropdown works"). Fixes made during the checks: trip-page layout (day-card grid, checklist and luggage text, buttons), city suggestions, one re-wear warning per item, stacked notice lines. The over-budget saving figure (BR-OV2 b) now shows the re-wear rule's own effect (fixed 2026-12-15 at Emma Dai's request; `test_saving_is_the_rules_own_effect`).

## OpenAI requests used

Not counted during the browser checks (the live runs in `live-results.md` used 44 calls).

| After | Requests (running total) |
|---|---|
| | |
