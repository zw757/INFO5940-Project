# Build and Test Summary

**Scope**: all four units (U1 Foundation & Agent Core, U2 Closet, Profile & Gaps, U3 Daily, Occasion & Refine, U4 Trip, Packing & Trip Refinement), on branch `u4-trip-packing-refine` at commit `b2bc4db`, which contains all of `main`.
**Run**: 2026-12-15, in the cloud development container (Python 3.12.3, uv 0.11.32), with the same commands as CI. CI (`quality-gate`) also passed on the same commit in draft pull request zw757/INFO5940-Project#6.
**Status**: drafted while U4 Step 24 runs. U4 live tests are recorded; the teammate judgment of 5 U4 scenarios and the U4 browser checks are still open.

## Build Status

| Item | Result |
|---|---|
| Build tool | uv with the committed `uv.lock` (96 packages, hash-pinned) |
| `uv sync --locked` | Success |
| ruff check / ruff format --check | Passed / 285 files already formatted |
| mypy --strict (src and tests) | Passed, 283 source files |
| Artifacts | None; the app runs from source. Runtime data in the gitignored `data/` folder |
| App start | Verified in Codespaces by Emma Dai on 2026-12-15 (`llm_configured: true`, `ready`) |

## Test Execution Summary

### Unit and property-based tests

| Item | Result |
|---|---|
| Unit tests | 896 (109 in `tests/unit/property/`) |
| Integration tests | 217 |
| Total | **1,113 passed, 0 failed**, 13 live tests deselected; 7 min 46 s with `HYPOTHESIS_PROFILE=ci` |
| Coverage | **96.9%** overall (limit 60%), `domain/` **98.3%** (limit 80%), `tools/` **95.5%** (limit 80%) |
| Status | **Pass** |

### Integration tests (cross-unit)

| Scenario | Status |
|---|---|
| U1 foundation: middleware, errors, health, jobs | Pass |
| U2 closet with U1 jobs and AI | Pass |
| U3 plans with U2 closet and gaps, U1 weather and agent | Pass |
| U4 trips with U1 jobs and weather, U2 closet and gaps, U3 plan tables and places | Pass |
| All pages: accessibility checks, headers, escaping | Pass |

### Performance (NFR-P.1; median of 5 live runs, measured not enforced)

| Request | Target | Result | Status |
|---|---|---|---|
| U1 live smoke (5 checks) | Work end to end | 5 of 5 passed; 0.45–3.03 s per check | Pass |
| Daily outfit | 15 s | 2.70 s | Met |
| Daily refinement | 15 s | 3.50 s | Met |
| Event parsing | 5 s | 1.39 s | Met |
| Occasion plan | 20 s | 1.93 s | Met |
| Itinerary parsing | 10 s | 5.94 s | Met |
| 7-day trip plan | 90 s | 54.55 s (4 places looked up) | Met |
| Trip refinement | 30 s | 3.40 s | Met |
| Trip pages with 50 trips and a 14-day trip | Under 1 s | Under 1 s (CI) | Pass |

### Success metrics (NFR-Q)

| Metric | Target | Result | Status |
|---|---|---|---|
| NFR-Q.1 tagging accuracy | 85% or more of 60 photos | **Not measured.** `scripts/tagging_labels.csv` has no photos yet. U2's live try-out tagged 6 photos, all judged correct by Katherine Yang | **Open** |
| NFR-Q.2 no weather-contradicting outfits | 0 of 20 | 0 of 20 with the real AI (U3) | Met |
| NFR-Q.3 closet faithfulness | 100% | Automated validator and service tests; 10 U4 live samples and the adversarial itinerary used only closet items (U4-S4 PASS) | Met |
| NFR-Q.4 trip-day coverage, packing holds every item worn | 100% on 10 samples | 10 of 10 with the real AI, 0 problems (U4 live); also automated with the fake AI in CI | Met |
| NFR-Q.5 5-day carry-on: 12 items or fewer, 5 or more outfits | Optimizer test | CI test on the 40-item sample closet | Met |
| NFR-Q.6 "would wear this" | Average 4/5 or more, team and 5 outside testers | **Not measured** | **Open** |

### Additional tests

| Type | Result |
|---|---|
| Security (`security-test-instructions.md`) | Pass: pip-audit "No known vulnerabilities found"; CycloneDX SBOM generated (96 components); header, origin, input, error and escaping tests pass; no real key in the repository |
| End to end, U1–U3 (`e2e-test-instructions.md`) | Pass: U1 Codespaces verification, U2 browser checks (Katherine Yang, 2026-12-12), U3 browser checks and 8 judged scenarios (Katherine Yang and Emma Dai, 2026-12-13) |
| End to end, U4 | Live: timing and all 3 scenario tests passed (Emma Dai, 2026-12-15; 44 OpenAI calls); 5 scenarios await a teammate's judgment. Browser: city suggestions confirmed working; the 7 browser checks still to run |
| Contract tests | N/A: one process, no separate services. The shared contracts between units were reviewed and signed in `u3-daily-occasion-refine/code/shared-contract-review.md` |

## Overall Status

| Item | Status |
|---|---|
| Build | **Success** |
| Automated tests (CI) | **Pass** |
| U4 live and browser results | Live tests passed; teammate judgment of 5 scenarios and 7 browser checks pending |
| NFR-Q.1 and NFR-Q.6 | Open: being measured on 2026-12-15 (`success-metrics-plan.md`) |
| Timezone cross-unit change (U4 plan Step 1) | Waiting for May Wu's and Emma Dai's sign-offs in `timezone-proposal.md`; the `TZ=` start command is the documented workaround |
| Ready for Operations | **Not yet**: after U4 Code Generation approval and the open items above are recorded or accepted by the team |

## Next Steps

1. A teammate judges the 5 U4 scenarios; Emma Dai does the 7 U4 browser checks.
2. Measure NFR-Q.1 and NFR-Q.6 today (decided by Emma Dai, 2026-12-15): protocol and result tables in `success-metrics-plan.md`.
3. Team decision on the timezone change: build it, or keep the `TZ=` workaround and list it as future work.
4. Approve Build and Test; Operations is a placeholder in AI-DLC v1.0.1, so the project then moves to the README, video and peer evaluations.
