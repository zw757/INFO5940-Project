# Performance Test Instructions

## Purpose

ClosetCast is a single-user app on `127.0.0.1`, so load, stress and concurrent-user tests don't apply. What matters is how long one person waits for each AI request (NFR-P.1) and that pages stay fast with a full closet and many plans. Latency targets are **measured, not enforced**: model speed depends on OpenAI, so CI never fails on time.

## Requirements (NFR-P.1, NFR-P.2, NFR-P.3)

| Request | Target | Measured by | Unit |
|---|---|---|---|
| Daily outfit | 15 s or less | `tests/live/test_u3_timing.py`, median of 5 | U3 |
| Daily refinement | 15 s or less | same | U3 |
| Event parsing | 5 s or less | same | U3 |
| Occasion plan | 20 s or less | same | U3 |
| Itinerary parsing | 10 s or less | `tests/live/test_u4_timing.py`, median of 5 | U4 |
| 7-day trip plan (confirm to Ready) | 90 s or less | same, with the number of places looked up | U4 |
| Trip refinement | 30 s or less | same | U4 |
| Pages with 50 trips and a 14-day trip | Under 1 s each | `test_pages_are_fast_with_50_trips_and_a_14_day_trip` (CI) | U4 |
| Closet page | 60 items per page, lazy-loaded photos | U2 page tests (CI) | U2 |
| Weather, geocoding and places | Cached in SQLite (forecast 3 h; others 30 days) | Cache unit and stateful property tests (CI) | U1 |
| Photo tagging | Limited concurrency, configurable (`JOB_CONCURRENCY_TAG_PHOTO`) | Job runner tests (CI) | U1, U2 |

## Run the Live Timing Tests

They call the real OpenAI API with your own key from `.env`, so they cost API credit and never run in CI. Run them from the project folder.

```bash
RUN_LIVE_TESTS=1 uv run pytest -m live tests/live/test_smoke.py           # U1: 5 checks, a few calls
RUN_LIVE_TESTS=1 uv run pytest -m live tests/live/test_u3_timing.py -s    # U3: about 20-35 calls
RUN_LIVE_TESTS=1 uv run pytest -m live tests/live/test_u4_timing.py -s    # U4: about 15-30 calls, about 10 minutes
```

`-m live` is required: `pyproject.toml` deselects live tests by default, and `RUN_LIVE_TESTS=1` alone only lifts the skip. Each run prints a summary and writes `data/live-smoke-results.json` (gitignored) with timings and token counts, never prompts, responses or keys.

## Analyze Results

- Compare each median with its target and record the table in the unit's `code/live-results.md`.
- Note the number of OpenAI calls and tokens, so the team can see the cost.
- For the trip plan, record the number of distinct places looked up: long trips with many new places may go over 90 s (NFR-P.1, U4 NFR Requirements).
- A run that fails for a reason outside the code (quota, network) is recorded as such and rerun, not counted as passed.

## If a Target Is Missed

1. Check the token counts: a much larger prompt than expected points to a context problem (for example, sending the whole closet).
2. Check the number of agent tool rounds and retries in the run's counts.
3. Check whether outside lookups were slow (places, weather) and whether the cache was used on the second run.
4. Fix, rerun the same module, and record both runs.
