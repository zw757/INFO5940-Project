# U4 API Summary

**Unit**: U4 Trip, Packing & Trip Refinement
**Plan steps**: 14 (wiring), 17 (JSON routes and tests)
**Stories**: US-5.1 to US-5.3, US-5.7, US-6.1 to US-6.3, US-8.1, US-8.3
**Created**: 2026-12-15

## 1. JSON Routes (`api/routes/trips.py`, prefix `/api/trips`)

Planning runs as the `plan_trip` job. Confirming, re-planning and changing settings on a planned trip answer **202** with the trip in `planning` and its `job_id`; `GET /api/jobs/{id}` reports progress (10, 30 to 59, 60, 70, 90, 100). Viewing and listing make no AI, weather or place request (BR-ST2).

| Method and path | Purpose | Main errors |
|---|---|---|
| `POST /parse` | Pasted text (1 to 20,000 characters) to a saved draft (201). Optional `start_date`, `luggage` | `VALIDATION_ERROR` 422 (before any AI request), `PRIVACY_NOTICE_REQUIRED` 409, `LLM_NOT_CONFIGURED` 502, `PROFILE_MISSING` 409, `CLOSET_EMPTY` 409 |
| `POST /parse-pdf` | Multipart field `pdf` (up to 5 MB, text only), optional `start_date`, `luggage` (201). The gates are checked before the upload is read | As above, plus PDF errors (`VALIDATION_ERROR` naming `pdf`) |
| `POST ""` | A blank draft for typing the days by hand (201, BR-IT7) | — |
| `GET ""` | The list (`TripSummary`): newest first, past trips flagged `past` (BR-ST1) | — |
| `GET /{id}` | `TripOut`: `trip`, `unreadable`, `can_replan`, `job` | `NOT_FOUND` 404 |
| `PUT /{id}/draft` | Save review edits on a draft | `TRIP_TOO_LONG` 422, `TRIP_NOT_READY` 409 |
| `POST /{id}/confirm` | Check the reviewed days and cities, then queue planning (202) | `TRIP_START_DATE_REQUIRED`, `TRIP_DATES_INVALID`, `TRIP_TOO_LONG`, `CITY_NOT_FOUND` (422, on the day's field), AI gate errors, `TRIP_NOT_READY` |
| `POST /{id}/replan` | "Re-plan this trip" / "Try again" (202) | `TRIP_NOT_READY`, `PLAN_NOT_FOUND` (unreadable with no itinerary) |
| `PUT /{id}/settings` | Re-wear rules and luggage: 202 when a planned trip is re-planned, 200 for a draft | `VALIDATION_ERROR`, `TRIP_NOT_READY` |
| `POST /{id}/refresh-weather` | New weather and labels; `days_not_fitting` lists days whose outfit no longer fits | `PLAN_NOT_FOUND`, `TRIP_NOT_READY`, U1's weather errors |
| `POST /{id}/refine` | `feedback` (1 to 2,000 characters): only the named days change | `REFINEMENT_OUT_OF_SCOPE` 422, `LLM_OUTPUT_INVALID` 502, `PLAN_NOT_FOUND`, `TRIP_NOT_READY` |
| `POST /{id}/restore` | Swap with the previous version, gaps recomputed; no AI request | `PLAN_NOT_FOUND` |
| `DELETE /{id}` | Delete the trip and its plan index rows (204) | `NOT_FOUND` |

Request models forbid unknown fields. A failed planning job keeps the last good plan (U4-R2); the trip shows `failed` with the job's error code.

## 2. Security

- U1's error format, security headers, Host and Origin checks apply to every route; every U4 POST, PUT and DELETE refuses a missing or foreign `Origin` (403).
- U4 routes keep U1's 1 MB body limit except the two PDF routes (`/api/trips/parse-pdf`, `/trips/parse`), which get `PDF_BODY_LIMIT` (6 MB) in `main.py`.
- Gates run in order: privacy notice, AI configuration, profile, closet; then the AI request. Error details name fields and rules only; tests check that itinerary text and feedback never appear in errors, logs or the database beyond the saved trip.

## 3. Wiring

`main.py` adds the extension `add_trips` after U3's: the JSON router, the page router and the PDF body limits. `container.py` builds `TripRepository`, `TripService`, `TripRefinementService` and registers the `plan_trip` handler. U1's `/trips` placeholder disappears because `add_placeholders` runs last. U1's startup test was changed to check the requeue before the runner starts (Step 14).

## 4. Tests

| File | Covers |
|---|---|
| `tests/integration/test_u4_api.py` (14) | Life cycle, blank draft, PDF and PDF errors, gates before the upload, parse and confirm errors, `TRIP_NOT_READY`, refinement errors, unknown trips, Origin refusal |
| `tests/unit/services/test_u4_trips.py` (31) | The 10 sample itineraries end to end, job progress and retries, restart, injection layer 3, refinement, refresh weather, restore, privacy of logs |
