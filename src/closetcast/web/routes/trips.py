"""Trip pages: list, new, review, plan, packing, refinement and versions (US-5.1 to US-5.7,
US-6.1 to US-6.5, US-8.1, US-8.3). FD frontend-components.

Parsing saves a draft and redirects to its review page. Confirming queues the
``plan_trip`` job and redirects to the trip page, which shows the job's progress and
reloads itself when planning ends (``HX-Refresh`` from the progress partial). Viewing
and listing make no AI request (BR-ST2). No inline scripts: "Add day" and "Remove day"
are submit buttons, and the server re-renders the form.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from closetcast.api.deps import ContainerDep
from closetcast.container import AppContainer
from closetcast.domain.errors import (
    CATALOG,
    ClosetCastError,
    FieldProblem,
    PlanNotFoundError,
    ValidationFailedError,
)
from closetcast.domain.models import (
    MAX_TRIP_DAYS,
    JobStatus,
    LuggageSize,
    RefineRequest,
    Trip,
    TripStatus,
    UnreadableTrip,
)
from closetcast.security.uploads import MAX_PDF_BYTES
from closetcast.web.forms import form_values, problems_of
from closetcast.web.routes.pages import JOB_POLL_SECONDS, ensure_ai_allowed
from closetcast.web.templating import Alert, PageContext, render
from closetcast.web.trip_views import (
    CATEGORY_WORDS,
    MISFIT_TEXT,
    STATUS_WORDS,
    DayRow,
    itinerary_from_rows,
    luggage_choices,
    plan_view,
    range_text,
    rows_from_form,
    rows_of,
    rule_rows,
    rules_from_form,
)
from closetcast.web.u3_views import ItemView

PAGE_PDF_PATH = "/trips/parse"  # takes a PDF upload: its own body limit (main.py)
RecordId = Annotated[int, Path(gt=0, le=2**62)]
DayNumber = Annotated[int, Path(ge=1, le=MAX_TRIP_DAYS)]
SWAP_PATH = "/trips/{trip_id}/days/{day_number}/items/{item_id}/swap"
SETUP_LINKS = {
    "PROFILE_MISSING": ("/profile", "Set up your profile"),
    "CLOSET_EMPTY": ("/closet", "Add clothes"),
}
NOT_FOUND_TEXT = "We couldn't find trip days in this text. Add the days yourself below."
CUT_TEXT = "Your itinerary was longer than 14 days, so it was cut after day 14."
START_HINT = "The itinerary has no full dates. Choose the first day of the trip."
EXAMPLES = ("swap the blazer on day 2 for something warmer", "no skirts this trip")


class SwapForm(BaseModel):
    replacement_id: int = Field(gt=0, le=2**62)
    revision: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


def _swap_dialog(request: Request) -> bool:
    return (
        request.headers.get("HX-Request") == "true"
        and request.headers.get("HX-Target") == "trip-swap-content"
    )


def alert_of(error: ClosetCastError) -> Alert:
    return Alert(message=error.message, code=error.code)


def validation_alert() -> Alert:
    return Alert(message=CATALOG["VALIDATION_ERROR"].message, code="VALIDATION_ERROR")


def _luggage(value: object) -> LuggageSize:
    try:
        return LuggageSize(value if isinstance(value, str) else "")
    except ValueError:
        return LuggageSize.CARRY_ON


def _date(value: object, field: str) -> tuple[date | None, list[FieldProblem]]:
    if not isinstance(value, str) or not value.strip():
        return None, []
    try:
        return date.fromisoformat(value.strip()), []
    except ValueError:
        return None, [FieldProblem(field=field, problem="Enter a valid date.")]


class TripPages:
    def __init__(self, templates: Jinja2Templates, container: AppContainer) -> None:
        self._templates = templates
        self._container = container

    def _render(
        self, request: Request, template: str, page: PageContext, status: int = 200
    ) -> HTMLResponse:
        return render(self._templates, self._container, request, template, page, status)

    def list_page(self, request: Request) -> HTMLResponse:
        summaries = self._container.trips.summaries()
        extra = {
            "trips": [
                {
                    "summary": s,
                    "dates": range_text(s.start_date, s.end_date),
                    "status": "Past"
                    if s.past and s.status is TripStatus.READY
                    else (STATUS_WORDS[s.status.value]),
                    "luggage": dict((v, label) for v, label, _ in luggage_choices())[
                        s.luggage.value
                    ],
                }
                for s in summaries
            ]
        }
        return self._render(request, "trips/list.html", PageContext("Trips", "trips", extra=extra))

    def new_page(
        self,
        request: Request,
        *,
        values: dict[str, Any] | None = None,
        problems: list[FieldProblem] | None = None,
        error: ClosetCastError | None = None,
    ) -> HTMLResponse:
        alerts = [alert_of(error)] if error else ([validation_alert()] if problems else [])
        errors = {p.field: p.problem for p in problems or []}
        if error is not None:
            errors.update({f.field: f.problem for f in error.fields})
        extra = {
            "values": values or {"luggage": LuggageSize.CARRY_ON.value},
            "errors": errors,
            "luggage_choices": luggage_choices(),
            "max_pdf_mb": MAX_PDF_BYTES // (1024 * 1024),
            "setup_link": SETUP_LINKS.get(error.code) if error else None,
        }
        status = error.status if error else (422 if problems else 200)
        page = PageContext("New trip", "trips", alerts=alerts, extra=extra)
        return self._render(request, "trips/new.html", page, status)

    def review_page(
        self,
        request: Request,
        trip: Trip,
        *,
        rows: list[DayRow] | None = None,
        start: str | None = None,
        luggage: str | None = None,
        problems: list[FieldProblem] | None = None,
        error: ClosetCastError | None = None,
    ) -> HTMLResponse:
        itinerary = trip.itinerary
        rows = rows_of(itinerary) if rows is None else rows
        errors = {p.field: p.problem for p in problems or []}
        if error is not None:
            errors.update({f.field: f.problem for f in error.fields})
        alerts = [alert_of(error)] if error else ([validation_alert()] if problems else [])
        start_value = (
            start
            if start is not None
            else (itinerary.start_date or "") and str(itinerary.start_date)
        )
        start_required = any(not r.date for r in rows) and not start_value
        extra = {
            "trip": trip,
            "rows": rows,
            "start_date": start_value,
            "start_required": start_required
            or (error is not None and error.code == "TRIP_START_DATE_REQUIRED"),
            "start_hint": START_HINT,
            "luggage": luggage or itinerary.luggage.value,
            "luggage_choices": luggage_choices(),
            "errors": errors,
            "not_found": not itinerary.days and not rows,
            "not_found_text": NOT_FOUND_TEXT,
            "cut": itinerary.cut_after_day_14,
            "cut_text": CUT_TEXT,
            "max_days": MAX_TRIP_DAYS,
            "today": self._container.clock.today().isoformat(),
            "setup_link": SETUP_LINKS.get(error.code) if error else None,
        }
        status = error.status if error else (422 if problems else 200)
        page = PageContext("Check your trip days", "trips", alerts=alerts, extra=extra)
        return self._render(request, "trips/review.html", page, status)

    def trip_page(
        self,
        request: Request,
        trip: Trip,
        *,
        previous: bool = False,
        misfits: frozenset[int] = frozenset(),
        values: dict[str, Any] | None = None,
        problems: list[FieldProblem] | None = None,
        error: ClosetCastError | None = None,
        job_status: JobStatus | None = None,
    ) -> HTMLResponse:
        container = self._container
        shown = trip.plan
        itinerary = trip.itinerary
        saved_at = None
        if previous:
            if trip.previous is None:
                raise PlanNotFoundError()
            shown, itinerary = trip.previous.plan, trip.previous.itinerary
            saved_at = shown.saved_at
        alerts = [alert_of(error)] if error else ([validation_alert()] if problems else [])
        planning = trip.status is TripStatus.PLANNING
        extra = {
            "trip": trip,
            "itinerary": itinerary,
            "dates": range_text(itinerary.start_date, itinerary.end_date),
            "luggage_label": dict((v, label) for v, label, _ in luggage_choices())[
                itinerary.luggage.value
            ],
            "plan": plan_view(container, shown, misfits) if shown is not None else None,
            "previous": previous,
            "previous_saved_at": saved_at,
            "has_previous": trip.previous is not None,
            "planning": planning,
            "failed": trip.status is TripStatus.FAILED,
            "error_message": CATALOG[trip.error_code].message
            if trip.error_code in CATALOG
            else None,
            "job": job_status,
            "progress_url": f"/trips/{trip.id}/progress",
            "poll_seconds": JOB_POLL_SECONDS,
            "rules": rule_rows(itinerary.rewear),
            "luggage_choices": luggage_choices(),
            "misfit_text": MISFIT_TEXT,
            "examples": EXAMPLES,
            "values": values or {},
            "errors": {p.field: p.problem for p in problems or []}
            | ({f.field: f.problem for f in error.fields} if error else {}),
            "next_path": f"/trips/{trip.id}",
            "setup_link": SETUP_LINKS.get(error.code) if error else None,
        }
        status = error.status if error else (422 if problems else 200)
        page = PageContext(trip.title, "trips", alerts=alerts, extra=extra)
        return self._render(request, "trips/plan.html", page, status)

    def unreadable_page(self, request: Request, trip: UnreadableTrip) -> HTMLResponse:
        extra = {"saved": trip, "can_replan": trip.itinerary is not None}
        page = PageContext(trip.title or "Trip", "trips", extra=extra)
        return self._render(request, "trips/unreadable.html", page)

    def swap_page(
        self,
        request: Request,
        trip_id: int,
        day_number: int,
        item_id: int,
        error: ClosetCastError | None = None,
    ) -> HTMLResponse:
        in_dialog = _swap_dialog(request)
        try:
            choices = self._container.trips.swap_choices(trip_id, day_number, item_id)
        except ClosetCastError as exc:
            if not in_dialog:
                return self.show(request, trip_id, error=exc)
            choices, error = None, exc
        extra = {
            "in_dialog": in_dialog,
            "swap_error": alert_of(error) if error else None,
            "day_number": day_number,
            "original": choices.original.description if choices else None,
            "category": CATEGORY_WORDS[choices.original.category] if choices else None,
            "choices": [ItemView.from_closet_item(item) for item in choices.items]
            if choices
            else [],
            "revision": choices.revision if choices else None,
            "swap_url": request.url.path,
            "return_url": f"/trips/{trip_id}#trip-day-{day_number}-heading",
        }
        page = PageContext(
            "Swap an item", "trips", alerts=[alert_of(error)] if error else [], extra=extra
        )
        template = "trips/swap_form.html" if in_dialog else "trips/swap.html"
        response = self._render(request, template, page, error.status if error else 200)
        response.headers["Cache-Control"] = "no-store"
        return response

    def show(self, request: Request, trip_id: int, **kw: Any) -> HTMLResponse:
        view = self._container.trips.view(trip_id)
        if isinstance(view.trip, UnreadableTrip):
            return self.unreadable_page(request, view.trip)
        status = JobStatus.from_job(view.job) if view.job is not None else None
        return self.trip_page(request, view.trip, job_status=status, **kw)


async def _form(request: Request) -> FormData:
    try:
        return await request.form(max_files=1, max_fields=20 + MAX_TRIP_DAYS * 6)
    except StarletteHTTPException:
        raise ValidationFailedError() from None


def build_trips_router(templates: Jinja2Templates) -> APIRouter:
    router = APIRouter()

    @router.get("/trips", response_class=HTMLResponse)
    def trips(request: Request, container: ContainerDep) -> HTMLResponse:
        return TripPages(templates, container).list_page(request)

    @router.get("/trips/new", response_class=HTMLResponse)
    def new(request: Request, container: ContainerDep) -> HTMLResponse:
        return TripPages(templates, container).new_page(request)

    @router.get("/trips/city-suggestions")
    async def city_suggestions(
        container: ContainerDep, q: Annotated[str, Query(max_length=100)] = ""
    ) -> JSONResponse:
        """US-5.3: matching cities while a city field is typed in; [] when none."""
        return JSONResponse(await container.geocoder.suggest(q))

    @router.post(PAGE_PDF_PATH, response_class=HTMLResponse)
    async def parse(request: Request, container: ContainerDep) -> Response:
        """US-5.1, US-5.2: pasted text or a PDF, then the review page."""
        pages = TripPages(templates, container)
        try:
            redirect = ensure_ai_allowed(container, request)
            if redirect is not None:
                return redirect
            container.trips.require_ai_allowed()  # before the upload is read
        except ClosetCastError as exc:
            return pages.new_page(request, error=exc)
        try:
            form = await _form(request)
            values = form_values(form, ("text", "start_date", "luggage"))
            start, problems = _date(values.get("start_date"), "start_date")
            luggage = _luggage(values.get("luggage"))
            pdf = form.get("pdf")
            data = None
            if isinstance(pdf, UploadFile) and (pdf.filename or pdf.size):
                data = await pdf.read(MAX_PDF_BYTES + 1)
            text = values.get("text", "")
            if data is None and not text:
                problems.append(
                    FieldProblem(field="text", problem="Paste your itinerary or upload a PDF.")
                )
            if problems:
                return pages.new_page(request, values=values, problems=problems)
            try:
                if data is not None:
                    trip, _ = await container.trips.parse(
                        pdf=data, start_date=start, luggage=luggage
                    )
                else:
                    trip, _ = await container.trips.parse(
                        text=text, start_date=start, luggage=luggage
                    )
            except ClosetCastError as exc:
                return pages.new_page(request, values=values, error=exc)
        finally:
            await request.close()
        return RedirectResponse(f"/trips/{trip.id}/review", status_code=303)

    @router.post("/trips/blank")
    def blank(container: ContainerDep) -> RedirectResponse:
        """BR-IT7: type the days by hand."""
        trip = container.trips.new_blank()
        return RedirectResponse(f"/trips/{trip.id}/review", status_code=303)

    @router.get("/trips/{trip_id}/review", response_class=HTMLResponse)
    def review(trip_id: RecordId, request: Request, container: ContainerDep) -> Response:
        trip = container.trips.get_trip(trip_id)
        if trip.status is TripStatus.PLANNING:
            return RedirectResponse(f"/trips/{trip_id}", status_code=303)
        return TripPages(templates, container).review_page(request, trip)

    @router.post("/trips/{trip_id}/review", response_class=HTMLResponse)
    async def submit_review(
        trip_id: RecordId, request: Request, container: ContainerDep
    ) -> Response:
        """Save, add or remove a day, or confirm and plan (BR-IT3 to BR-IT6)."""
        pages = TripPages(templates, container)
        trip = container.trips.get_trip(trip_id)
        form = await _form(request)
        action = form.get("action")
        action = action if isinstance(action, str) else "save"
        try:
            count = min(int(str(form.get("day_count", "0"))), MAX_TRIP_DAYS)
        except ValueError:
            count = 0
        rows = rows_from_form(form, max(count, 0))
        start_raw = form.get("start_date")
        start_text = start_raw.strip() if isinstance(start_raw, str) else ""
        luggage = _luggage(form.get("luggage"))
        if action == "add_day":
            if len(rows) >= MAX_TRIP_DAYS:
                error = ClosetCastError(code="TRIP_TOO_LONG")
                return pages.review_page(
                    request, trip, rows=rows, start=start_text, luggage=luggage.value, error=error
                )
            rows.append(DayRow(number=len(rows) + 1))
            return pages.review_page(
                request, trip, rows=rows, start=start_text, luggage=luggage.value
            )
        if action.startswith("remove_day-"):
            try:
                gone = int(action.removeprefix("remove_day-"))
            except ValueError:
                gone = 0
            kept = [r for r in rows if r.number != gone]
            for n, row in enumerate(kept, start=1):
                row.number = n
            return pages.review_page(
                request, trip, rows=kept, start=start_text, luggage=luggage.value
            )
        start, problems = _date(start_text, "start_date")
        itinerary, row_problems = itinerary_from_rows(rows, start, luggage, trip.itinerary)
        problems += row_problems
        if itinerary is None or problems:
            return pages.review_page(
                request, trip, rows=rows, start=start_text, luggage=luggage.value, problems=problems
            )
        try:
            if action == "confirm":
                redirect = ensure_ai_allowed(container, request)
                if redirect is not None:
                    return redirect
                await container.trips.confirm(trip_id, itinerary)
                return RedirectResponse(f"/trips/{trip_id}", status_code=303)
            if trip.plan is None:
                saved = container.trips.save_draft(trip_id, itinerary)
                return pages.review_page(request, saved)
            return pages.review_page(
                request, trip, rows=rows, start=start_text, luggage=luggage.value
            )
        except ClosetCastError as exc:
            return pages.review_page(
                request, trip, rows=rows, start=start_text, luggage=luggage.value, error=exc
            )

    @router.get("/trips/{trip_id}", response_class=HTMLResponse)
    def show(
        trip_id: RecordId,
        request: Request,
        container: ContainerDep,
        version: Annotated[str | None, Query(max_length=10)] = None,
        misfit: Annotated[str | None, Query(max_length=60)] = None,
    ) -> HTMLResponse:
        misfits = frozenset(
            int(n) for n in (misfit or "").split(",") if n.isdigit() and int(n) <= MAX_TRIP_DAYS
        )
        return TripPages(templates, container).show(
            request, trip_id, previous=version == "previous", misfits=misfits
        )

    @router.get("/trips/{trip_id}/progress", response_class=HTMLResponse)
    def progress(trip_id: RecordId, request: Request, container: ContainerDep) -> Response:
        """The progress partial; when planning has ended the page reloads (HX-Refresh)."""
        view = container.trips.view(trip_id)
        trip = view.trip
        if not isinstance(trip, Trip) or trip.status is not TripStatus.PLANNING or view.job is None:
            return Response(status_code=200, headers={"HX-Refresh": "true"})
        status = JobStatus.from_job(view.job)
        return templates.TemplateResponse(
            request,
            "trips/progress.html",
            {
                "job": status,
                "progress_url": f"/trips/{trip_id}/progress",
                "poll_seconds": JOB_POLL_SECONDS,
            },
        )

    async def _act(
        request: Request,
        container: AppContainer,
        trip_id: int,
        action: Any,
        *,
        ai: bool = False,
        values: dict[str, Any] | None = None,
    ) -> Response:
        pages = TripPages(templates, container)
        try:
            if ai:
                redirect = ensure_ai_allowed(container, request)
                if redirect is not None:
                    return redirect
            result = action()
            if hasattr(result, "__await__"):
                result = await result
        except ClosetCastError as exc:
            return pages.show(request, trip_id, values=values, error=exc)
        if isinstance(result, Response):
            return result
        return RedirectResponse(f"/trips/{trip_id}", status_code=303)

    @router.post("/trips/{trip_id}/replan")
    async def replan(trip_id: RecordId, request: Request, container: ContainerDep) -> Response:
        return await _act(
            request, container, trip_id, lambda: container.trips.replan(trip_id), ai=True
        )

    @router.post("/trips/{trip_id}/settings")
    async def settings(trip_id: RecordId, request: Request, container: ContainerDep) -> Response:
        """US-6.3: "Save and re-plan" (BR-RW4)."""
        form = await _form(request)
        rules, problems = rules_from_form(form)
        if rules is None:
            trip = container.trips.get_trip(trip_id)
            return TripPages(templates, container).trip_page(request, trip, problems=problems)
        luggage = _luggage(form.get("luggage"))
        return await _act(
            request,
            container,
            trip_id,
            lambda: container.trips.update_settings(trip_id, rules, luggage),
            ai=True,
        )

    @router.post("/trips/{trip_id}/refresh-weather")
    async def refresh(trip_id: RecordId, request: Request, container: ContainerDep) -> Response:
        async def run() -> Response:
            result = await container.trips.refresh_weather(trip_id)
            query = ",".join(str(n) for n in result.days_not_fitting)
            target = f"/trips/{trip_id}" + (f"?misfit={query}" if query else "")
            return RedirectResponse(target, status_code=303)

        return await _act(request, container, trip_id, run)

    @router.post("/trips/{trip_id}/refine", response_class=HTMLResponse)
    async def refine(trip_id: RecordId, request: Request, container: ContainerDep) -> Response:
        """US-8.1, US-8.3."""
        values = form_values(await _form(request), ("feedback",))
        try:
            data = RefineRequest.model_validate({"feedback": values.get("feedback", "")})
        except ValidationError as exc:
            return TripPages(templates, container).show(
                request, trip_id, values=values, problems=problems_of(exc)
            )
        return await _act(
            request,
            container,
            trip_id,
            lambda: container.trip_refinement.refine_trip(trip_id, data),
            ai=True,
            values=values,
        )

    @router.get(SWAP_PATH, response_class=HTMLResponse)
    def swap_item_page(
        trip_id: RecordId,
        day_number: DayNumber,
        item_id: RecordId,
        request: Request,
        container: ContainerDep,
    ) -> HTMLResponse:
        return TripPages(templates, container).swap_page(request, trip_id, day_number, item_id)

    @router.post(SWAP_PATH, response_class=HTMLResponse)
    async def swap_item(
        trip_id: RecordId,
        day_number: DayNumber,
        item_id: RecordId,
        request: Request,
        container: ContainerDep,
    ) -> Response:
        pages = TripPages(templates, container)
        try:
            data = SwapForm.model_validate(
                form_values(await _form(request), ("replacement_id", "revision"))
            )
        except ValidationError:
            error = ValidationFailedError("Pick a replacement and try again.")
            return await run_in_threadpool(
                pages.swap_page, request, trip_id, day_number, item_id, error
            )
        try:
            await run_in_threadpool(
                container.trips.swap_item,
                trip_id,
                day_number,
                item_id,
                data.replacement_id,
                data.revision,
            )
        except ClosetCastError as exc:
            return await run_in_threadpool(
                pages.swap_page, request, trip_id, day_number, item_id, exc
            )
        if _swap_dialog(request):
            return Response(status_code=204, headers={"HX-Refresh": "true"})
        return RedirectResponse(f"/trips/{trip_id}#trip-day-{day_number}-heading", status_code=303)

    @router.post("/trips/{trip_id}/restore")
    async def restore(trip_id: RecordId, request: Request, container: ContainerDep) -> Response:
        return await _act(
            request, container, trip_id, lambda: container.trips.restore_previous(trip_id)
        )

    @router.post("/trips/{trip_id}/delete")
    def delete(trip_id: RecordId, container: ContainerDep) -> RedirectResponse:
        container.trips.delete(trip_id)
        return RedirectResponse("/trips", status_code=303)

    return router
