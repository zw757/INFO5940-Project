# Integration Test Instructions

## Purpose

Check that the four units work together through the real FastAPI app: routes, middleware, the shared database, the background job runner and the HTML pages. Integration tests live in `tests/integration/` (**217 tests**). They use FastAPI's `TestClient` on a temporary data folder with fake AI and fixed weather, so they need no key and no network.

## Test Scenarios

### Scenario 1: U1 → all units (foundation)
- **Description**: app startup, settings, security middleware (Host allowlist, Origin check, security headers, body limits), error bodies with stable codes, health endpoint, job API.
- **Tests**: `test_app_startup.py`, `test_middleware.py`, `test_errors.py`, `test_error_body_props.py` (property-based), `test_health_api.py`, `test_jobs_api.py`.
- **Expected**: unknown hosts and foreign origins are refused (403 `ORIGIN_NOT_ALLOWED`); every HTML response has the CSP and other headers; errors never contain stack traces or keys.

### Scenario 2: U2 closet → U1 jobs and AI
- **Description**: upload photos, background tagging with the fake AI, retry and dismiss, edit tags, filters and pages, profile, ratings, privacy notice before AI.
- **Tests**: `test_closet_api.py`, `test_closet_pages.py`.
- **Expected**: photos are tagged through the job runner; uploads are checked by content; only upload routes accept large bodies.

### Scenario 3: U3 plans → U2 closet and gaps, U1 weather and agent
- **Description**: daily outfit and occasion plans use closet items and weather; missing items become to-buy cards on `/gaps`; refinement and ratings; privacy notice v2 (Nominatim).
- **Tests**: `test_u3_api.py`, `test_u3_pages.py`, `test_u3_privacy_notice.py`.
- **Expected**: plans contain only closet items; gaps are saved with the plan; an unreadable saved plan is reported, not shown.

### Scenario 4: U4 trips → U1 jobs and weather, U2 closet and gaps, U3 plan tables and places
- **Description**: paste or upload an itinerary, review days, confirm, background planning, trip page, packing, refinement, previous version and restore, refresh weather, delete.
- **Tests**: `test_u4_api.py` (life cycle, PDF, errors, gates, not-ready while planning, refinement errors, foreign origins), `test_u4_pages.py` (main flow, refine and restore, settings re-plan, form errors, PDF upload, 14-day cap, undated itinerary, typing days by hand, city suggestions, privacy first, escaping, headers, speed with 50 trips).
- **Cross-unit service tests** in `tests/unit/services/test_u4_trips.py`: missing clothes become gaps (U2 `GapService`), a deleted closet item still shows until re-planned.
- **Expected**: planning runs as a job and the page refreshes when ready; only the asked days change on refinement; every full page passes the accessibility checks in `tests/support/a11y.py`.

### Scenario 5: All pages
- **Description**: home, profile, closet, today, occasions, gaps, trips: one `h1`, landmarks, labels, no inline scripts.
- **Tests**: `test_pages.py` plus the page files above.

## Run Integration Tests

```bash
uv run pytest tests/integration
uv run pytest tests/integration/test_u4_pages.py -v     # one area
```

No services need to be started; the tests start the app in-process. Temporary folders are removed by pytest, so no cleanup is needed.

## Real-service checks (outside CI)

The integration tests fake the outside services. Real OpenAI, Open-Meteo and Nominatim calls are checked by the live tests and by hand in the browser; see `e2e-test-instructions.md` and `performance-test-instructions.md`.
