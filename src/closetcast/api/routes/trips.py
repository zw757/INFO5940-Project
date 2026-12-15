"""``/api/trips``: itineraries, trip plans, packing, refinement and versions as JSON.

US-5.1 to US-5.3, US-5.7, US-6.1 to US-6.3, US-8.1, US-8.3. Planning runs as the
``plan_trip`` job: confirm, re-plan and settings changes answer 202 with the trip in
``planning`` and its job ID, which ``/api/jobs/{id}`` reports on. Viewing and listing
make no AI request (BR-ST2). The Origin check and body limits are the app's middleware;
the PDF route has its own limit (``PDF_BODY_LIMIT``), registered in ``main.py``.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from closetcast.api.deps import ContainerDep
from closetcast.domain.errors import FieldProblem, ValidationFailedError
from closetcast.domain.models import (
    Job,
    LuggageSize,
    RefineRequest,
    RewearRules,
    Trip,
    TripItinerary,
    TripStatus,
    TripSummary,
    UnreadableTrip,
)
from closetcast.security.uploads import MAX_PDF_BYTES
from closetcast.services.itinerary import ItineraryDraft

router = APIRouter(prefix="/api/trips")

PDF_PATH = "/api/trips/parse-pdf"


class ParseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, Field(max_length=20_000)]
    start_date: date | None = None
    luggage: LuggageSize = LuggageSize.CARRY_ON


class DraftOut(BaseModel):
    """The review page's data (BR-IT3 to IT7): the saved draft and what parsing found."""

    trip: Trip
    found: bool  # False: "We couldn't find trip days in this text"
    days: int
    start_date_required: bool
    cut_after_day_14: bool

    @classmethod
    def of(cls, trip: Trip, draft: ItineraryDraft) -> DraftOut:
        return cls(
            trip=trip,
            found=draft.found,
            days=len(draft.itinerary.days),
            start_date_required=draft.start_date_required,
            cut_after_day_14=draft.itinerary.cut_after_day_14,
        )


class NewTripIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    luggage: LuggageSize = LuggageSize.CARRY_ON


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rewear: RewearRules
    luggage: LuggageSize


class TripOut(BaseModel):
    """A trip. ``unreadable`` replaces it when its content can't be read (BR-ST2)."""

    id: int
    trip: Trip | None = None
    unreadable: bool = False
    can_replan: bool = False
    job: Job | None = None


class WeatherRefreshOut(BaseModel):
    trip: Trip
    days_not_fitting: list[int]


@router.post("/parse", response_model=DraftOut, status_code=201)
async def parse_text(data: ParseIn, container: ContainerDep) -> DraftOut:
    """US-5.1: parse pasted text into a saved draft for review."""
    trip, draft = await container.trips.parse(
        text=data.text, start_date=data.start_date, luggage=data.luggage
    )
    return DraftOut.of(trip, draft)


async def _read_pdf_form(request: Request) -> tuple[bytes, date | None, LuggageSize]:
    try:
        form = await request.form(max_files=1, max_fields=5)
    except StarletteHTTPException:
        raise ValidationFailedError() from None
    pdf = form.get("pdf")
    if not isinstance(pdf, UploadFile) or not (pdf.filename or pdf.size):
        raise ValidationFailedError(
            fields=[FieldProblem(field="pdf", problem="Choose a PDF file.")]
        )
    data = await pdf.read(MAX_PDF_BYTES + 1)
    try:
        start_raw, luggage_raw = form.get("start_date"), form.get("luggage")
        start = date.fromisoformat(start_raw) if isinstance(start_raw, str) and start_raw else None
        luggage = (
            LuggageSize(luggage_raw)
            if isinstance(luggage_raw, str) and luggage_raw
            else (LuggageSize.CARRY_ON)
        )
    except ValueError:
        raise ValidationFailedError() from None
    return data, start, luggage


@router.post("/parse-pdf", response_model=DraftOut, status_code=201)
async def parse_pdf(request: Request, container: ContainerDep) -> DraftOut:
    """US-5.2: a PDF itinerary (5 MB, 20 pages). The gates run before the file is read."""
    container.trips.require_ai_allowed()
    try:
        data, start, luggage = await _read_pdf_form(request)
    finally:
        await request.close()
    trip, draft = await container.trips.parse(pdf=data, start_date=start, luggage=luggage)
    return DraftOut.of(trip, draft)


@router.post("", response_model=Trip, status_code=201)
def new_trip(data: NewTripIn, container: ContainerDep) -> Trip:
    """BR-IT7: a draft with no days, for typing them by hand."""
    return container.trips.new_blank(data.luggage)


@router.get("", response_model=list[TripSummary])
def list_trips(container: ContainerDep) -> list[TripSummary]:
    return container.trips.summaries()


@router.get("/{trip_id}", response_model=TripOut)
def get_trip(trip_id: int, container: ContainerDep) -> TripOut:
    view = container.trips.view(trip_id)
    if isinstance(view.trip, UnreadableTrip):
        return TripOut(id=view.trip.id, unreadable=True, can_replan=view.trip.itinerary is not None)
    return TripOut(id=view.trip.id, trip=view.trip, job=view.job, can_replan=True)


@router.put("/{trip_id}/draft", response_model=Trip)
def save_draft(trip_id: int, data: TripItinerary, container: ContainerDep) -> Trip:
    """BR-IT5: keep the review page's edits."""
    return container.trips.save_draft(trip_id, data)


@router.post("/{trip_id}/confirm", response_model=Trip, status_code=202)
async def confirm(trip_id: int, data: TripItinerary, container: ContainerDep) -> Trip:
    """Check the reviewed days, then queue planning."""
    return await container.trips.confirm(trip_id, data)


@router.post("/{trip_id}/replan", response_model=Trip, status_code=202)
def replan(trip_id: int, container: ContainerDep) -> Trip:
    """ "Re-plan this trip" and "Try again" (BR-ST3)."""
    return container.trips.replan(trip_id)


@router.put("/{trip_id}/settings", response_model=Trip)
def update_settings(
    trip_id: int, data: SettingsIn, response: Response, container: ContainerDep
) -> Trip:
    """US-6.3, BR-RW4: a planned trip is re-planned (202); a draft just keeps them."""
    trip = container.trips.update_settings(trip_id, data.rewear, data.luggage)
    if trip.status is TripStatus.PLANNING:
        response.status_code = 202
    return trip


@router.post("/{trip_id}/refresh-weather", response_model=WeatherRefreshOut)
async def refresh_weather(trip_id: int, container: ContainerDep) -> WeatherRefreshOut:
    """BR-TW3: new numbers and labels, and the days that no longer fit. No re-plan."""
    result = await container.trips.refresh_weather(trip_id)
    return WeatherRefreshOut(trip=result.trip, days_not_fitting=list(result.days_not_fitting))


@router.post("/{trip_id}/refine", response_model=Trip)
async def refine(trip_id: int, data: RefineRequest, container: ContainerDep) -> Trip:
    """US-8.1, US-8.3: only the changed days come back."""
    return await container.trip_refinement.refine_trip(trip_id, data)


@router.post("/{trip_id}/restore", response_model=Trip)
def restore(trip_id: int, container: ContainerDep) -> Trip:
    """BR-PV3: swap with the previous version. No AI call."""
    return container.trips.restore_previous(trip_id)


@router.delete("/{trip_id}", status_code=204)
def delete_trip(trip_id: int, container: ContainerDep) -> Response:
    container.trips.delete(trip_id)
    return Response(status_code=204)
