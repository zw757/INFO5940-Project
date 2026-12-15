"""U4 pages: the trip flows through the HTML forms, accessibility, escaping, security
headers, the progress partial and page speed (plan Step 19; U4-P7, U4-U1 to U4-U3).

Every full page passes ``check_page`` (one ``h1``, ``lang``, labels, alt text, landmarks,
no inline scripts). Planning runs on the app's own job runner; ``finish_jobs`` waits.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
from sqlmodel import select
from starlette.testclient import TestClient

from closetcast.db.tables import TripRow
from closetcast.domain.errors import CATALOG
from tests.integration.u2_support import HDR, container_of, finish_jobs
from tests.integration.u4_support import build_u4_client
from tests.support.a11y import check_page
from tests.support.pdf import text_pdf
from tests.support.timing import median_response_seconds
from tests.support.u4_app import SampleItinerary, SolvingLLM, sample_itineraries

SAMPLES = {s.name: s for s in sample_itineraries()}
BOSTON = SAMPLES["01_weekend_boston"]
LISBON_PORTO = SAMPLES["02_lisbon_porto_rail"]
TWO_WEEKS = SAMPLES["07_two_week_europe"]
UNDATED = SAMPLES["09_mexico_city_undated"]
CATEGORIES = ("top", "bottom", "dress", "outerwear", "shoes", "accessory")
FIELD = re.compile(r'<input type="(?:hidden|text|date)"[^>]*?name="([^"]+)"[^>]*?value="([^"]*)"')


@pytest.fixture
def llm() -> SolvingLLM:
    return SolvingLLM()


@pytest.fixture
def app(tmp_path: Path, llm: SolvingLLM) -> Iterator[TestClient]:
    with build_u4_client(tmp_path, llm=llm) as client:
        yield client


def page(response: httpx2.Response, status: int = 200) -> str:
    """The page's HTML, after checking its status and the accessibility rules."""
    assert response.status_code == status, response.text[:800]
    problems = check_page(response.text)
    assert problems == [], problems
    return response.text


def post(client: TestClient, path: str, data: dict[str, Any] | None = None, **kw: Any) -> Any:
    return client.post(path, data=data or {}, headers=HDR, follow_redirects=False, **kw)


def review_fields(html: str) -> dict[str, str]:
    """The review form's day fields, start date and day count, as the browser would send."""
    return {k: v for k, v in FIELD.findall(html) if k.startswith("day") or k == "start_date"}


def parse(client: TestClient, llm: SolvingLLM, sample: SampleItinerary, **form: str) -> str:
    """Paste the sample's text; returns the review page's URL."""
    llm.structured_script.append(sample.parsed)
    response = post(client, "/trips/parse", {"text": sample.text, "luggage": "checked"} | form)
    assert response.status_code == 303, response.text[:800]
    url: str = response.headers["location"]
    assert re.fullmatch(r"/trips/\d+/review", url)
    return url


def plan(client: TestClient, llm: SolvingLLM, sample: SampleItinerary = LISBON_PORTO) -> str:
    """Parse, confirm on the review page and wait for planning; returns the trip's URL."""
    review = parse(client, llm, sample)
    fields = review_fields(page(client.get(review)))
    confirmed = post(client, review, fields | {"luggage": "checked", "action": "confirm"})
    assert confirmed.status_code == 303, confirmed.text[:800]
    finish_jobs(client)
    url: str = confirmed.headers["location"]
    return url


def trip_id(url: str) -> int:
    return int(url.split("/")[2])


# ---------------------------------------------------------------------- the main flow


def test_paste_review_plan_and_use_the_trip_page(app: TestClient, llm: SolvingLLM) -> None:
    """US-5.1, US-5.3, US-6.1, US-6.2, US-6.4: the trip page shows days, packing, matrix."""
    assert 'data-testid="trips-empty"' in page(app.get("/trips"))
    assert 'data-testid="trip-new-form"' in page(app.get("/trips/new"))
    url = plan(app, llm)
    html = page(app.get(url))
    assert html.count('data-testid="trip-day"') == 5
    # Compact day rows: each city's weather source is a tag on its own line, without the
    # "City:" prefix; the explanation sits behind "Why this outfit".
    sources = re.findall(r'<small class="tag" data-testid="trip-day-weather-label">([^<]*)<', html)
    assert len(sources) >= 5 and not any(s.startswith(("Lisbon", "Porto")) for s in sources)
    assert html.count('<details class="day-why">') == 5
    assert html.count('data-testid="trip-day-explanation"') == 5
    assert 'data-testid="trip-jump-bar"' in html and 'href="#trip-day-5-heading"' in html
    assert 'data-testid="trip-checklist-item"' in html and 'data-testid="trip-matrix-row"' in html
    assert 'data-testid="trip-packed"' in html and "of 48 points" in html  # checked bag
    assert 'data-testid="trip-matrix-text"' in html  # the matrix as text too
    assert 'data-testid="trip-previous-link"' not in html  # no previous version yet
    listed = page(app.get("/trips"))
    assert "Lisbon · Porto" in listed and 'data-testid="trips-status">Ready<' in listed


def test_refine_restore_and_previous_version(app: TestClient, llm: SolvingLLM) -> None:
    """US-8.1, BR-PV1 to BR-PV3: the changed day is labeled; the previous one can come back."""
    url = plan(app, llm)
    before = page(app.get(url))
    llm.refine_days = [2]
    refined = post(app, f"{url}/refine", {"feedback": "something warmer on day 2"})
    assert refined.status_code == 303 and refined.headers["location"] == url
    html = page(app.get(url))
    assert 'data-testid="trip-changed"' in html
    assert html.count('data-testid="trip-day-changed"') == 1
    previous = page(app.get(f"{url}?version=previous"))
    assert 'data-testid="trip-previous-banner"' in previous
    assert 'data-testid="trip-settings-form"' not in previous  # read-only
    assert 'data-testid="trip-day-changed"' not in previous
    assert post(app, f"{url}/restore").status_code == 303
    restored = page(app.get(url))
    days = re.compile(r'data-testid="trip-day-items">(.*?)</ul>', re.S)
    assert days.findall(restored) == days.findall(before)


def test_settings_replan_and_progress_partial(app: TestClient, llm: SolvingLLM) -> None:
    """US-6.3: "Save and re-plan" shows progress; the partial reloads the page when done."""
    url = plan(app, llm)
    container = container_of(app)
    assert app.portal is not None
    app.portal.call(container.runner.stop)  # keep the job queued while the page is checked
    rules = {f"rewear-{c}-kind": "free" for c in CATEGORIES} | {"luggage": "carry_on"}
    rules |= {"rewear-top-kind": "after_days", "rewear-top-days": "3"}
    assert post(app, f"{url}/settings", rules).status_code == 303
    html = page(app.get(url))
    assert 'data-testid="trip-progress"' in html and 'data-testid="trip-last-good-note"' in html
    assert 'data-testid="trip-settings-form"' not in html  # no edits while planning
    partial = app.get(f"{url}/progress")
    assert partial.status_code == 200 and "HX-Refresh" not in partial.headers
    assert check_page(partial.text, full_page=False) == []
    assert f'hx-get="{url}/progress"' in partial.text and 'aria-live="polite"' in partial.text
    app.portal.call(container.runner.start)
    finish_jobs(app)
    done = app.get(f"{url}/progress")
    assert done.headers.get("HX-Refresh") == "true"
    html = page(app.get(url))
    assert "of 24 points" in html  # carry-on now
    assert 'id="trip-rule-top-after_days" name="rewear-top-kind" value="after_days" checked' in html
    assert 'data-testid="trip-previous-link"' in html


def test_settings_and_refine_errors_keep_the_page(app: TestClient, llm: SolvingLLM) -> None:
    url = plan(app, llm)
    bad = {f"rewear-{c}-kind": "free" for c in CATEGORIES}
    bad |= {"rewear-top-kind": "after_days", "rewear-top-days": "9"}
    html = page(post(app, f"{url}/settings", bad), 422)
    assert 'data-testid="trip-rewear-top-error"' in html
    empty = page(post(app, f"{url}/refine", {"feedback": "   "}), 422)
    assert 'data-testid="trip-refine-feedback-error"' in empty
    assert '<details class="tool" open' in empty  # the refine box stays open


def test_refresh_weather_marks_days(app: TestClient, llm: SolvingLLM) -> None:
    url = plan(app, llm)
    response = post(app, f"{url}/refresh-weather")
    assert response.status_code == 303 and response.headers["location"].startswith(url)
    html = page(app.get(f"{url}?misfit=2,99,x"))  # unknown numbers are ignored
    assert html.count('data-testid="trip-day-misfit"') == 1


def test_delete_from_the_trip_page(app: TestClient, llm: SolvingLLM) -> None:
    url = plan(app, llm)
    response = post(app, f"{url}/delete")
    assert response.status_code == 303 and response.headers["location"] == "/trips"
    page(app.get(url), 404)
    assert 'data-testid="trips-empty"' in page(app.get("/trips"))


# ---------------------------------------------------------------------- new and review


def test_pdf_upload_from_the_page(app: TestClient, llm: SolvingLLM) -> None:
    """US-5.2: a PDF goes to the same review page."""
    llm.structured_script.append(BOSTON.parsed)
    files = {"pdf": ("trip.pdf", text_pdf(*BOSTON.text.splitlines()), "application/pdf")}
    response = post(app, "/trips/parse", {"luggage": "personal_item"}, files=files)
    assert response.status_code == 303, response.text[:800]
    html = page(app.get(response.headers["location"]))
    assert html.count('data-testid="review-day"') == 2
    assert 'id="review-luggage-personal_item" name="luggage" value="personal_item" checked' in html


def test_new_trip_errors(app: TestClient, llm: SolvingLLM) -> None:
    html = page(post(app, "/trips/parse", {"text": "  "}), 422)
    assert 'data-testid="trip-new-text-error"' in html
    html = page(post(app, "/trips/parse", {"text": "Rome", "start_date": "not-a-date"}), 422)
    assert 'data-testid="trip-new-start-date-error"' in html and ">Rome</textarea>" in html
    long = page(post(app, "/trips/parse", {"text": "x" * 20_001}), 422)
    assert "20,000" in long
    assert llm.structured_calls == []


def test_review_add_remove_save_and_limits(app: TestClient, llm: SolvingLLM) -> None:
    """BR-IT4, BR-IT5: days are added and removed by the server; 14 at most."""
    review = parse(app, llm, BOSTON)
    fields = review_fields(page(app.get(review)))
    added = page(post(app, review, fields | {"action": "add_day"}))
    assert added.count('data-testid="review-day"') == 3
    removed = page(post(app, review, review_fields(added) | {"action": "remove_day-1"}))
    assert removed.count('data-testid="review-day"') == 2
    assert 'data-testid="review-day-1-city-1-input"' in removed  # renumbered from 1
    missing = review_fields(added)
    html = page(post(app, review, missing | {"action": "save"}), 422)
    assert 'data-testid="review-day-3-city-1-error"' in html  # the new day has no city
    saved = page(post(app, review, fields | {"day-2-activities": "museum", "action": "save"}))
    assert 'value="museum"' in saved
    assert 'value="museum"' in page(app.get(review))  # kept for later

    two_weeks = parse(app, llm, TWO_WEEKS)
    full = review_fields(page(app.get(two_weeks)))
    html = page(post(app, two_weeks, full | {"action": "add_day"}), 422)
    assert CATALOG["TRIP_TOO_LONG"].message in html
    assert 'data-testid="review-add-day-button"' not in page(app.get(two_weeks))


def test_undated_itinerary_asks_for_the_start_date(app: TestClient, llm: SolvingLLM) -> None:
    """BR-IT3: no full dates, so the first day is required before planning."""
    review = parse(app, llm, UNDATED)
    html = page(app.get(review))
    assert 'name="start_date" value="" required' in html
    fields = review_fields(html)
    html = page(post(app, review, fields | {"action": "confirm"}), 422)
    assert "TRIP_START_DATE_REQUIRED" in html and 'data-testid="review-start-date-error"' in html
    dated = post(app, review, fields | {"start_date": "2027-02-05", "action": "confirm"})
    assert dated.status_code == 303
    finish_jobs(app)
    assert page(app.get(dated.headers["location"])).count('data-testid="trip-day"') == 4


def test_typing_the_days_by_hand(app: TestClient) -> None:
    """BR-IT7: "Type the days myself" opens an empty review page."""
    response = post(app, "/trips/blank")
    assert response.status_code == 303
    html = page(app.get(response.headers["location"]))
    assert 'data-testid="review-not-found"' in html and 'data-testid="review-day"' not in html


def test_city_fields_ask_for_suggestions_while_typing(app: TestClient, llm: SolvingLLM) -> None:
    """US-5.3: no fixed list; the city fields are wired to live suggestions (trips.js)."""
    html = page(app.get(parse(app, llm, LISBON_PORTO)))
    assert '<datalist id="trip-city-choices" data-testid="review-city-choices"></datalist>' in html
    assert 'src="/static/trips.js?v=' in html
    for field in ("city-1", "city-2"):
        assert re.search(
            rf' data-city-suggest list="trip-city-choices" [^>]*'
            rf'data-testid="review-day-1-{field}-input"',
            html,
        )
    assert "data-city-suggest" not in html.split('id="review-day-1-places"')[1][:200]
    assert not re.search(r"data-city-suggest[^ ]", html)


def test_city_suggestions(app: TestClient) -> None:
    """Matching cities as JSON; unknown or short text gives none, never an error."""
    found = app.get("/trips/city-suggestions", params={"q": "Lisbon"})
    assert found.status_code == 200 and found.json() == ["Lisbon, Portugal"]
    assert app.get("/trips/city-suggestions", params={"q": "Nowhereville"}).json() == []
    assert app.get("/trips/city-suggestions", params={"q": "Li"}).json() == []
    assert app.get("/trips/city-suggestions").json() == []
    assert app.get("/trips/city-suggestions", params={"q": "x" * 101}).status_code == 422


def test_the_privacy_notice_comes_first(tmp_path: Path, llm: SolvingLLM) -> None:
    with build_u4_client(tmp_path, llm=llm, accept_notice=False) as app:
        response = post(app, "/trips/parse", {"text": BOSTON.text})
        assert response.status_code == 303
        assert response.headers["location"].startswith("/privacy-notice?next=")
    assert llm.structured_calls == []


# ---------------------------------------------------------------------- safety


def test_user_text_is_escaped(app: TestClient, llm: SolvingLLM) -> None:
    review = parse(app, llm, BOSTON)
    attack = "<script>alert(1)</script>"
    fields = review_fields(page(app.get(review)))
    html = page(post(app, review, fields | {"day-1-places": attack, "action": "save"}))
    assert attack not in html and "&lt;script&gt;" in html


def test_security_headers_on_trip_pages(app: TestClient, llm: SolvingLLM) -> None:
    url = plan(app, llm)
    for path in ("/trips", "/trips/new", url, f"{url}/review"):
        response = app.get(path)
        assert response.headers["content-security-policy"], path
        assert response.headers["x-content-type-options"] == "nosniff", path


def test_unreadable_trips_are_explained(app: TestClient, llm: SolvingLLM) -> None:
    url = plan(app, llm)
    with container_of(app).db.session_scope() as session:
        row = session.exec(select(TripRow)).one()
        row.plan = {"broken": True}
        session.add(row)
    html = page(app.get(url))
    assert 'data-testid="trip-unreadable"' in html
    assert 'data-testid="trip-unreadable-replan-button"' in html  # the days can be re-planned
    listed = page(app.get("/trips"))
    assert "can&#39;t be read" in listed or "can't be read" in listed
    page(app.get("/trips/999"), 404)


# ---------------------------------------------------------------------- speed (U4-P7)


def test_pages_are_fast_with_50_trips_and_a_14_day_trip(app: TestClient, llm: SolvingLLM) -> None:
    url = plan(app, llm, TWO_WEEKS)
    store = container_of(app).trip_store
    saved = store.get_trip(trip_id(url))
    assert saved.plan is not None
    plan_ = saved.plan
    for _ in range(49):
        copy = store.create(saved.itinerary)
        store.save_plan(copy.id, lambda _trip: (saved.itinerary, plan_))
    assert page(app.get("/trips")).count('data-testid="trips-row"') == 50
    for path in ("/trips", url, f"{url}/review", "/trips/new"):
        assert median_response_seconds(app, path) < 1, path
