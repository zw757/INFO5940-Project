"""Saved trips (U4 NFR design 2; U4-R4; BR-PV1 to PV4, BR-ST1 to ST4).

One ``trips`` row per trip: plain columns for the list, checked JSON columns for the
itinerary, the current plan and the one previous version. Every write is one
transaction. Saving or restoring a plan refreshes the shared ``plan_items`` (items of
both versions) and ``plan_needs`` (the current plan's days) in the same transaction, so
U3's ``PlanRepository`` answers U2's ``is_item_used`` and ``upcoming_needs`` for trips
too; no separate plan source is registered (it would count trips twice). Drafts write no
index rows. Content that can't be read comes back as ``UnreadableTrip``; nothing here
deletes it or shows its raw JSON.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import date

from pydantic import BaseModel, ValidationError
from sqlmodel import Session, col, select

from closetcast.db.plans import replace_index
from closetcast.db.session import Database
from closetcast.db.tables import TripRow
from closetcast.domain.clock import Clock
from closetcast.domain.errors import NotFoundError, PlanNotFoundError, TripNotReadyError
from closetcast.domain.models import (
    PlanKind,
    PreviousVersion,
    Trip,
    TripItinerary,
    TripPlan,
    TripStatus,
    TripSummary,
    UnreadableTrip,
)
from closetcast.domain.trip_versions import restore, save_new, used_item_ids

logger = logging.getLogger(__name__)

FORMAT_VERSION = 1

PlanBuilder = Callable[[Trip], tuple[TripItinerary, TripPlan]]
Regap = Callable[[Trip], Trip]


def _json(model: BaseModel) -> dict[str, object]:
    data: dict[str, object] = json.loads(model.model_dump_json())
    return data


def _read[T: BaseModel](schema: type[T], value: object) -> T | None:
    if value is None:
        return None
    try:
        return schema.model_validate_json(json.dumps(value))
    except ValidationError:
        return None


class TripRepository:
    def __init__(self, db: Database, clock: Clock) -> None:
        self._db = db
        self._clock = clock

    # ------------------------------------------------------------------- reading

    def _read(self, row: TripRow) -> Trip | UnreadableTrip:
        assert row.id is not None
        itinerary = (
            _read(TripItinerary, row.itinerary) if row.format_version == FORMAT_VERSION else None
        )
        plan = _read(TripPlan, row.plan) if itinerary is not None else None
        if itinerary is None or (row.plan is not None and plan is None):
            logger.warning("saved trip unreadable", extra={"trip_id": row.id})
            return UnreadableTrip(
                id=row.id,
                title=row.title,
                start_date=row.start_date,
                end_date=row.end_date,
                itinerary=itinerary,
            )
        previous = _read(PreviousVersion, row.previous)
        if row.previous is not None and previous is None:
            logger.warning("saved trip previous version unreadable", extra={"trip_id": row.id})
        try:
            status = TripStatus(row.status)
        except ValueError:
            status = TripStatus.FAILED
        return Trip(
            id=row.id,
            status=status,
            itinerary=itinerary,
            plan=plan,
            previous=previous,  # an unreadable previous only hides "View previous version"
            job_id=row.job_id,
            error_code=row.error_code,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def get(self, trip_id: int) -> Trip | UnreadableTrip | None:
        with self._db.session_scope() as session:
            row = session.get(TripRow, trip_id)
        return self._read(row) if row is not None else None

    def get_trip(self, trip_id: int) -> Trip:
        """A readable trip, or ``NOT_FOUND`` (missing) / ``PLAN_NOT_FOUND`` (unreadable)."""
        trip = self.get(trip_id)
        if trip is None:
            raise NotFoundError()
        if isinstance(trip, UnreadableTrip):
            raise PlanNotFoundError()
        return trip

    def summaries(self, today: date) -> list[TripSummary]:
        """Newest first, with ``past`` on trips that ended before today (BR-ST1).

        Titles and dates come from plain columns, so an unreadable trip still lists (Q6).
        """
        with self._db.session_scope() as session:
            rows = list(session.exec(select(TripRow)))
        rows.sort(key=lambda r: (r.created_at, r.id or 0), reverse=True)
        summaries = []
        for row in rows:
            assert row.id is not None
            try:
                status = TripStatus(row.status)
            except ValueError:
                status = TripStatus.FAILED
            summaries.append(
                TripSummary(
                    id=row.id,
                    title=row.title,
                    start_date=row.start_date,
                    end_date=row.end_date,
                    luggage=row.luggage,
                    status=status,
                    past=row.end_date is not None and row.end_date < today,
                    readable=isinstance(self._read(row), Trip),
                )
            )
        return summaries

    # ------------------------------------------------------------------- writing

    @staticmethod
    def _set_itinerary(row: TripRow, itinerary: TripItinerary) -> None:
        row.title = itinerary.title
        row.start_date = itinerary.start_date
        row.end_date = itinerary.end_date
        row.luggage = itinerary.luggage.value
        row.format_version = FORMAT_VERSION
        row.itinerary = _json(itinerary)

    def create(self, itinerary: TripItinerary) -> Trip:
        """A draft: no plan, no index rows."""
        now = self._clock.now()
        with self._db.session_scope() as session:
            row = TripRow(
                title="",
                luggage=itinerary.luggage.value,
                status=TripStatus.DRAFT.value,
                format_version=FORMAT_VERSION,
                itinerary={},
                created_at=now,
                updated_at=now,
            )
            self._set_itinerary(row, itinerary)
            session.add(row)
            session.flush()
            trip = self._read(row)
        assert isinstance(trip, Trip)
        return trip

    def _row_for_update(self, session: Session, trip_id: int) -> TripRow:
        # Serialize the read and write so concurrent edits see the newest saved plan.
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        row = session.get(TripRow, trip_id)
        if row is None:
            raise NotFoundError()
        return row

    def update_draft(self, trip_id: int, itinerary: TripItinerary) -> Trip:
        """Edit the days and settings of a trip that has no plan yet (BR-IT5)."""
        with self._db.session_scope() as session:
            row = self._row_for_update(session, trip_id)
            if row.status == TripStatus.PLANNING.value:
                raise TripNotReadyError()
            if row.plan is not None:
                raise ValueError("a planned trip changes through a new plan")
            self._set_itinerary(row, itinerary)
            row.updated_at = self._clock.now()
            session.add(row)
            trip = self._read(row)
        assert isinstance(trip, Trip)
        return trip

    def start_planning(self, trip_id: int, job_id: int) -> None:
        """Mark the trip as planning. ``TRIP_NOT_READY`` if a job already runs."""
        with self._db.session_scope() as session:
            row = self._row_for_update(session, trip_id)
            if row.status == TripStatus.PLANNING.value:
                raise TripNotReadyError()
            row.status = TripStatus.PLANNING.value
            row.job_id = job_id
            row.error_code = None
            row.updated_at = self._clock.now()
            session.add(row)

    def mark_failed(self, trip_id: int, error_code: str) -> None:
        """A failed attempt: the last good plan, if any, stays (Q2, BR-PV1)."""
        with self._db.session_scope() as session:
            row = self._row_for_update(session, trip_id)
            row.status = TripStatus.FAILED.value
            row.error_code = error_code[:40]
            row.updated_at = self._clock.now()
            session.add(row)

    def _write(self, session: Session, row: TripRow, trip: Trip) -> None:
        assert row.id is not None and trip.plan is not None
        self._set_itinerary(row, trip.itinerary)
        row.status = trip.status.value
        row.error_code = trip.error_code
        row.plan = _json(trip.plan)
        row.previous = _json(trip.previous) if trip.previous is not None else None
        row.updated_at = trip.updated_at
        session.add(row)
        replace_index(session, PlanKind.TRIP, row.id, used_item_ids(trip), trip.plan.needs)

    def save_plan(self, trip_id: int, build: PlanBuilder) -> Trip:
        """Save a new current plan in one transaction (U4-R4, BR-PV1).

        ``build(trip)`` returns the itinerary and plan to save; it may read other tables
        but must not write. If it raises, nothing changes.
        """
        with self._db.session_scope() as session:
            row = self._row_for_update(session, trip_id)
            current = self._read(row)
            if isinstance(current, UnreadableTrip):
                # Re-planning an unreadable trip starts from its itinerary, with no versions.
                assert current.itinerary is not None
                current = Trip(
                    id=trip_id,
                    status=TripStatus.PLANNING,
                    itinerary=current.itinerary,
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                )
            itinerary, plan = build(current)
            now = self._clock.now()
            trip = save_new(current, itinerary, plan.model_copy(update={"saved_at": now}), now)
            self._write(session, row, trip)
        return trip

    def restore_previous(self, trip_id: int, regap: Regap) -> Trip:
        """Swap the plan and the previous version in one transaction (BR-PV3).

        ``regap(trip)`` recomputes gaps for the restored plan; it must not write.
        """
        with self._db.session_scope() as session:
            row = self._row_for_update(session, trip_id)
            current = self._read(row)
            if isinstance(current, UnreadableTrip):
                raise PlanNotFoundError()
            trip = regap(restore(current, self._clock.now()))
            self._write(session, row, trip)
        return trip

    def replace_current(self, trip_id: int, update: Callable[[Trip], TripPlan]) -> Trip:
        """Update the current plan in place, with no new version (weather refresh, BR-TW3).

        ``TRIP_NOT_READY`` while planning; ``PLAN_NOT_FOUND`` when there is no readable plan.
        """
        with self._db.session_scope() as session:
            row = self._row_for_update(session, trip_id)
            current = self._read(row)
            if isinstance(current, UnreadableTrip) or current.plan is None:
                raise PlanNotFoundError()
            if current.status is TripStatus.PLANNING:
                raise TripNotReadyError()
            trip = current.model_copy(
                update={"plan": update(current), "updated_at": self._clock.now()}
            )
            self._write(session, row, trip)
        return trip

    def delete(self, trip_id: int) -> None:
        """Delete a trip and its index rows (U4-SC1)."""
        with self._db.session_scope() as session:
            row = self._row_for_update(session, trip_id)
            replace_index(session, PlanKind.TRIP, trip_id, (), ())
            session.delete(row)

    def ids_with_status(self, status: TripStatus) -> list[int]:
        with self._db.session_scope() as session:
            query = select(TripRow.id).where(col(TripRow.status) == status.value)
            return [i for i in session.exec(query) if i is not None]
