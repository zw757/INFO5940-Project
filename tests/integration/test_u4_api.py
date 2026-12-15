"""JSON routes of U4: life cycle, error codes and messages, limits, Origin, TRIP_NOT_READY.

US-5.1 to US-5.3, US-5.7, US-6.3, US-8.1 (plan Step 17). Planning runs on the app's own
job runner; ``finish_jobs`` waits for it.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from closetcast.domain.errors import CATALOG
from closetcast.domain.models import TripRefinementOutput
from tests.fakes.llm import final
from tests.integration.u2_support import HDR, container_of, detail, finish_jobs
from tests.integration.u4_support import build_u4_client
from tests.support.pdf import blank_pdf, text_pdf
from tests.support.u4_app import SolvingLLM, sample_itineraries

SAMPLES = list(sample_itineraries())
BOSTON, LISBON_PORTO = SAMPLES[0], SAMPLES[1]
TRIPS = "/api/trips"
SECRET = "SECRETUSERTEXT"


@pytest.fixture
def llm() -> SolvingLLM:
    return SolvingLLM()


@pytest.fixture
def app(tmp_path: Path, llm: SolvingLLM) -> Iterator[TestClient]:
    with build_u4_client(tmp_path, llm=llm) as client:
        yield client


def error(response: Any, status: int, code: str) -> dict[str, Any]:
    assert (response.status_code, detail(response)["code"]) == (status, code), response.text
    body = detail(response)
    assert body["message"] == CATALOG[code].message  # the catalog's text, nothing internal
    return body


def parse(app: TestClient, llm: SolvingLLM, sample: Any = LISBON_PORTO) -> dict[str, Any]:
    llm.structured_script.append(sample.parsed)
    response = app.post(f"{TRIPS}/parse", json={"text": sample.text}, headers=HDR)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def plan(app: TestClient, llm: SolvingLLM, sample: Any = LISBON_PORTO) -> dict[str, Any]:
    draft = parse(app, llm, sample)
    trip_id = draft["trip"]["id"]
    confirmed = app.post(f"{TRIPS}/{trip_id}/confirm", json=draft["trip"]["itinerary"], headers=HDR)
    assert confirmed.status_code == 202, confirmed.text
    assert confirmed.json()["status"] == "planning" and confirmed.json()["job_id"]
    finish_jobs(app)
    view = app.get(f"{TRIPS}/{trip_id}")
    assert view.status_code == 200
    trip: dict[str, Any] = view.json()["trip"]
    assert trip["status"] == "ready"
    return trip


# ---------------------------------------------------------------------- life cycle


def test_trip_life_cycle(app: TestClient, llm: SolvingLLM) -> None:
    draft = parse(app, llm)
    assert draft["found"] and draft["days"] == 5 and not draft["start_date_required"]
    assert draft["trip"]["status"] == "draft" and draft["trip"]["plan"] is None
    trip = plan(app, llm)
    trip_id = trip["id"]
    assert len(trip["plan"]["outfits"]) == 5
    job = app.get(f"/api/jobs/{app.get(f'{TRIPS}/{trip_id}').json()['trip']['job_id']}")
    assert job.status_code == 200 and job.json()["state"] == "succeeded"

    listed = app.get(TRIPS).json()
    assert [t["id"] for t in listed][0] == trip_id and listed[0]["title"] == "Lisbon · Porto"

    llm.refine_days = [2]
    refined = app.post(
        f"{TRIPS}/{trip_id}/refine", json={"feedback": f"{SECRET} day 2 warmer"}, headers=HDR
    )
    assert refined.status_code == 200 and refined.json()["plan"]["last_changed_days"] == [2]
    assert SECRET not in refined.text

    restored = app.post(f"{TRIPS}/{trip_id}/restore", headers=HDR)
    assert restored.status_code == 200
    assert restored.json()["plan"]["outfits"] == trip["plan"]["outfits"]

    weather = app.post(f"{TRIPS}/{trip_id}/refresh-weather", headers=HDR)
    assert weather.status_code == 200 and weather.json()["days_not_fitting"] == []

    settings = {"rewear": {"top": {"kind": "never"}}, "luggage": "checked"}
    changed = app.put(f"{TRIPS}/{trip_id}/settings", json=settings, headers=HDR)
    assert changed.status_code == 202 and changed.json()["status"] == "planning"
    finish_jobs(app)
    replanned = app.get(f"{TRIPS}/{trip_id}").json()["trip"]
    assert replanned["itinerary"]["luggage"] == "checked"
    assert replanned["plan"]["packing"]["luggage"] == "checked"

    assert app.post(f"{TRIPS}/{trip_id}/replan", headers=HDR).status_code == 202
    finish_jobs(app)
    assert app.delete(f"{TRIPS}/{trip_id}", headers=HDR).status_code == 204
    error(app.get(f"{TRIPS}/{trip_id}"), 404, "NOT_FOUND")


def test_blank_trip_and_draft_edits(app: TestClient) -> None:
    created = app.post(TRIPS, json={"luggage": "checked"}, headers=HDR)
    assert created.status_code == 201 and created.json()["itinerary"]["days"] == []
    trip_id = created.json()["id"]
    days = {"start_date": "2027-03-15", "days": [{"day": "2027-03-15", "cities": ["Rome"]}]}
    saved = app.put(f"{TRIPS}/{trip_id}/draft", json=days, headers=HDR)
    assert saved.status_code == 200 and saved.json()["itinerary"]["days"][0]["cities"] == ["Rome"]
    assert app.get(TRIPS).json()[0]["title"] == "Rome"
    draft_settings = {"rewear": {"top": {"kind": "free"}}, "luggage": "carry_on"}
    kept = app.put(f"{TRIPS}/{trip_id}/settings", json=draft_settings, headers=HDR)
    assert kept.status_code == 200 and kept.json()["status"] == "draft"


def test_pdf_itinerary(app: TestClient, llm: SolvingLLM) -> None:
    llm.structured_script.append(BOSTON.parsed)
    pdf = text_pdf(*BOSTON.text.splitlines())
    files = {"pdf": ("trip.pdf", pdf, "application/pdf")}
    response = app.post(f"{TRIPS}/parse-pdf", files=files, data={"luggage": "checked"}, headers=HDR)
    assert response.status_code == 201, response.text
    assert response.json()["days"] == 2
    assert response.json()["trip"]["itinerary"]["luggage"] == "checked"
    sent = llm.structured_calls[-1][2][0].text  # type: ignore[union-attr]
    assert "Example Bistro" in sent


# ---------------------------------------------------------------------- errors


def test_pdf_errors(app: TestClient) -> None:
    path = f"{TRIPS}/parse-pdf"
    blank = {"pdf": ("trip.pdf", blank_pdf(1), "application/pdf")}
    error(app.post(path, files=blank, headers=HDR), 400, "PDF_NO_TEXT")
    big = {"pdf": ("trip.pdf", b"%PDF-" + b"0" * (5 * 1024 * 1024 + 10), "application/pdf")}
    error(app.post(path, files=big, headers=HDR), 413, "PDF_TOO_LARGE")
    huge = {"pdf": ("trip.pdf", b"0" * (7 * 1024 * 1024), "application/pdf")}
    error(app.post(path, files=huge, headers=HDR), 413, "BODY_TOO_LARGE")
    error(app.post(path, data={"luggage": "checked"}, headers=HDR), 422, "VALIDATION_ERROR")
    pdf = {"pdf": ("trip.pdf", text_pdf("Day 1: Rome"), "application/pdf")}
    bad = app.post(path, files=pdf, data={"start_date": "soon"}, headers=HDR)
    error(bad, 422, "VALIDATION_ERROR")


def test_gates_stop_before_the_upload_is_read(tmp_path: Path, llm: SolvingLLM) -> None:
    with build_u4_client(tmp_path, llm=llm, accept_notice=False) as app:
        pdf = {"pdf": ("trip.pdf", text_pdf("Day 1: Rome"), "application/pdf")}
        upload = app.post(f"{TRIPS}/parse-pdf", files=pdf, headers=HDR)
        error(upload, 409, "PRIVACY_NOTICE_REQUIRED")
        text = app.post(f"{TRIPS}/parse", json={"text": "Day 1: Rome"}, headers=HDR)
        error(text, 409, "PRIVACY_NOTICE_REQUIRED")
        assert llm.structured_calls == []


def test_parse_errors(app: TestClient, llm: SolvingLLM) -> None:
    error(app.post(f"{TRIPS}/parse", json={"text": "  "}, headers=HDR), 422, "VALIDATION_ERROR")
    long = app.post(f"{TRIPS}/parse", json={"text": "x" * 20_001}, headers=HDR)
    error(long, 422, "VALIDATION_ERROR")
    extra = app.post(f"{TRIPS}/parse", json={"text": "Rome", "admin": True}, headers=HDR)
    error(extra, 422, "VALIDATION_ERROR")
    assert llm.structured_calls == []


def test_confirm_errors(app: TestClient, llm: SolvingLLM) -> None:
    draft = parse(app, llm, SAMPLES[8])  # undated
    assert draft["start_date_required"]
    trip_id = draft["trip"]["id"]
    itinerary = draft["trip"]["itinerary"]
    confirm = f"{TRIPS}/{trip_id}/confirm"
    error(app.post(confirm, json=itinerary, headers=HDR), 422, "TRIP_START_DATE_REQUIRED")

    past = itinerary | {"start_date": "2026-01-05"}
    body = error(app.post(confirm, json=past, headers=HDR), 422, "TRIP_DATES_INVALID")
    assert body["fields"]

    unknown_days = [d | {"cities": ["Atlantis"]} for d in itinerary["days"]]
    unknown = itinerary | {"start_date": "2027-02-05", "days": unknown_days}
    body = error(app.post(confirm, json=unknown, headers=HDR), 422, "CITY_NOT_FOUND")
    assert body["fields"][0]["field"] == "day-1-city-1"

    too_long = itinerary | {"days": [itinerary["days"][0]] * 15}
    error(app.post(confirm, json=too_long, headers=HDR), 422, "VALIDATION_ERROR")
    assert container_of(app).jobs.claim_next() is None  # nothing was queued


def test_not_ready_while_planning(app: TestClient, llm: SolvingLLM) -> None:
    trip = plan(app, llm)
    trip_id = trip["id"]
    container = container_of(app)
    assert app.portal is not None
    app.portal.call(container.runner.stop)  # keep the next job queued
    assert app.post(f"{TRIPS}/{trip_id}/replan", headers=HDR).status_code == 202
    for response in (
        app.post(f"{TRIPS}/{trip_id}/refine", json={"feedback": "Day 1"}, headers=HDR),
        app.post(f"{TRIPS}/{trip_id}/replan", headers=HDR),
        app.post(f"{TRIPS}/{trip_id}/refresh-weather", headers=HDR),
        app.put(
            f"{TRIPS}/{trip_id}/settings",
            json={"rewear": {}, "luggage": "carry_on"},
            headers=HDR,
        ),
        app.post(f"{TRIPS}/{trip_id}/confirm", json=trip["itinerary"], headers=HDR),
    ):
        error(response, 409, "TRIP_NOT_READY")
    view = app.get(f"{TRIPS}/{trip_id}").json()
    assert view["trip"]["status"] == "planning" and view["job"]["state"] == "queued"


def test_refinement_errors(app: TestClient, llm: SolvingLLM) -> None:
    trip = plan(app, llm)
    refine = f"{TRIPS}/{trip['id']}/refine"
    error(app.post(refine, json={"feedback": "x" * 2001}, headers=HDR), 422, "VALIDATION_ERROR")
    day1 = trip["plan"]["outfits"][0]["item_ids"]
    change = {"day_number": 1, "item_ids": day1, "explanation": "x", "reason": "y"}
    out = TripRefinementOutput.model_validate({"changed_days": [change]})
    llm.script += [final(out), final(out)]
    response = app.post(refine, json={"feedback": "Day 3 needs other shoes"}, headers=HDR)
    error(response, 422, "REFINEMENT_OUT_OF_SCOPE")
    error(app.post(f"{TRIPS}/{trip['id']}/restore", headers=HDR), 404, "PLAN_NOT_FOUND")


def test_unknown_trips(app: TestClient) -> None:
    error(app.get(f"{TRIPS}/999"), 404, "NOT_FOUND")
    error(app.delete(f"{TRIPS}/999", headers=HDR), 404, "NOT_FOUND")
    error(app.post(f"{TRIPS}/999/replan", headers=HDR), 404, "NOT_FOUND")


# ---------------------------------------------------------------------- Origin


@pytest.mark.parametrize(
    "path", [f"{TRIPS}/parse", f"{TRIPS}/parse-pdf", TRIPS, f"{TRIPS}/1/refine"]
)
def test_changes_from_another_site_are_refused(app: TestClient, path: str) -> None:
    for headers in ({}, {"Origin": "https://example.com"}):
        assert app.post(path, json={}, headers=headers).status_code == 403
    assert app.delete(f"{TRIPS}/1", headers={"Origin": "https://example.com"}).status_code == 403
