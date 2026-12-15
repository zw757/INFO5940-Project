# Tech Stack Decisions: U4 Trip, Packing & Trip Refinement

**Stage**: CONSTRUCTION - NFR Requirements (U4)
**Decision**: U1's stack is used unchanged. U4 adds **no new runtime dependency**. The only new dependency, `tzdata` on Windows, belongs to the cross-unit timezone change (U4-X1, from Katherine Yang's design) and waits for its review.

---

## 1. How U4 Uses the Stack

| Need | Choice |
| --- | --- |
| Itinerary parsing | U1's `LLMClient.structured` with the `fast` model, no tools |
| PDF text | U1's `extract_pdf_text` (pypdf) |
| Trip planning and refinement | U1's `AgentEngine` with the `agent` model and **no tools** (empty `allowed_tools`), one validation retry |
| Capsule selection, packing, bulk, re-wear, validation | Pure Python in `domain/` (standard library `itertools` for the search); U3's `check_composition`, U1's `check_weather_fit` |
| Weather and places | U1's shared `httpx` client, `MinIntervalLimiter`, `CacheRepository`; U3's place-norms code |
| Background planning | U1's job runner, `JobType.PLAN_TRIP`, concurrency 1 |
| Gaps | U2's `GapService`; U4 registers `PlanUsage` and `PlanNeedsSource` |
| Storage | One new SQLModel table for trips with JSON columns, created at startup like U1 to U3's |
| Pages | Jinja2 with HTMX (vendored) and Pico CSS; U2's `rating_form` and `to_buy_card` macros |
| Tests | pytest, Hypothesis, U1's fake LLM, mocked HTTP; fixture itineraries (text and PDF) and a sample closet |

## 2. Settings

| Setting | Default | Notes |
| --- | --- | --- |
| `job_concurrency_plan_trip` (exists) | 1 | Unchanged (U1-R6) |
| *(no new U4 settings)* | | Luggage budgets, bulk scores, the 14-day limit and the 200,000-combination limit are constants in `domain/`, not settings |
| `CLOSETCAST_TIMEZONE` (**proposed**, cross-unit) | unset: the computer's timezone | U4-X1. Added in the separate timezone pull request after all sign-offs |

## 3. Shared Files U4 Must Change (team review required)

All changes are **additive** and reviewed by all three members (May Wu, Emma Dai, Katherine Yang).

| File | Change | Pull request |
| --- | --- | --- |
| `container.py` | Wire `TripService`, `PackingService`; register `PlanUsage` and `PlanNeedsSource` for trips; register the `trip` and `refine_trip` use cases; register the `plan_trip` job handler | U4 |
| `db/tables.py` | New trips table | U4 |
| `domain/models.py` | New U4 models only (FD entities); no changes to existing ones | U4 |
| `domain/errors.py` (catalog) | New codes `TRIP_START_DATE_REQUIRED`, `TRIP_DATES_INVALID`, `TRIP_TOO_LONG`, `TRIP_NOT_READY`, `REFINEMENT_OUT_OF_SCOPE`; `ITINERARY_UNPARSEABLE` message wording aligned with US-5.1 | U4 |
| `services/refinement.py` | Add `refine_trip` (planned since U3) | U4 |
| `main.py`, `NAV` | Mount U4 routes; replace the `/trips` placeholder | U4 |
| `config.py`, `domain/clock.py`, `container.py`, `.env.example`, time display helper, `pyproject.toml` (`tzdata` for Windows), U1 BR-F1 | **Timezone** (U4-X1 to X3), as `timezone-proposal.md` describes | Separate cross-unit PR, **before** U4's, after all sign-offs |

## 4. Rejected Alternatives

| Alternative | Reason |
| --- | --- |
| A limit on place lookups per trip | Rejected by the team (Q2 = B): every place gets its own guidance; slower long trips are accepted and measured |
| Whole closet in the planning call | The capsule is the contract (FD Q1 = A); fewer tokens and the validator can check membership |
| Top-25-per-category closet for refinement | Could hide the item the user asks for (Q3) |
| No limit on the capsule search | A rare large search could block the job; the limit keeps it bounded and deterministic (Q4) |
| A constraint-solver or optimization library | Unneeded for these sizes; a new dependency (NFR-S.7) and harder to compare with the brute-force oracle |
| Discarding the old plan when re-planning fails | Loses a working plan (Q5) |
| Enforcing the 90 s target | A slow API day would fail working plans (Q1) |
| App limit on AI calls | The OpenAI spending limit already controls cost (Q11) |
| Timezone inside U4's pull request | A shared change would be hidden in a unit PR (Q9) |
| Tabs on the trip page | More work; a "Jump to" bar is enough (Q10) |
