"""Itinerary parsing and the review page's starting values (U4 BR-IT1 to BR-IT4, BR-IT7).

Parsing uses the ``fast`` model with structured output and **no tools**; the itinerary
is delimited user data, never part of the system prompt (BR-IT2, U4-S3). It saves
nothing. The 14-day cut, travel days and start date are decided here, in code.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from closetcast.agent.llm import LLMClient, TextPart
from closetcast.agent.prompts import delimit_user_data
from closetcast.agent.prompts.trip import itinerary_prompt
from closetcast.domain.errors import FieldProblem, ValidationFailedError
from closetcast.domain.models import (
    MAX_TRIP_DAYS,
    ItineraryDay,
    ModelRole,
    ParsedDay,
    ParsedItinerary,
    TripItinerary,
)
from closetcast.security.uploads import extract_pdf_text

MAX_ITINERARY = 20_000
PURPOSE = "parse_itinerary"


def check_itinerary_text(text: str) -> str:
    """1 to 20,000 characters after trimming; checked before any AI call (BR-IT1)."""
    trimmed = text.strip()
    if not trimmed:
        problem = "Paste your itinerary or upload a PDF."
    elif len(trimmed) > MAX_ITINERARY:
        problem = f"Use at most {MAX_ITINERARY:,} characters."
    else:
        return trimmed
    raise ValidationFailedError(fields=[FieldProblem(field="text", problem=problem)])


def pdf_itinerary_text(data: bytes) -> str:
    """A PDF's text, cut to the itinerary limit. Raises PDF_TOO_LARGE or PDF_NO_TEXT."""
    return extract_pdf_text(data).strip()[:MAX_ITINERARY]


class ItineraryParser:
    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    async def parse(self, text: str, today: date) -> ParsedItinerary:
        return await self._llm.structured(
            model_role=ModelRole.FAST,
            system=itinerary_prompt(today),
            user_parts=[TextPart(delimit_user_data(check_itinerary_text(text)))],
            schema=ParsedItinerary,
            purpose=PURPOSE,
        )


@dataclass(frozen=True)
class ItineraryDraft:
    """The review page's starting values (BR-IT3, BR-IT4, BR-IT7)."""

    itinerary: TripItinerary
    found: bool  # False: "We couldn't find trip days in this text"

    @property
    def start_date_required(self) -> bool:
        return bool(self.itinerary.days) and self.itinerary.start_date is None


def _cities(day: ParsedDay) -> tuple[str, ...]:
    cities: list[str] = []
    for city in day.cities:
        name = " ".join(city.split())
        if name and name.casefold() not in {c.casefold() for c in cities}:
            cities.append(name)
    return tuple(cities)


def _start_date(days: list[ParsedDay]) -> date | None:
    """The start date when the dated days agree on one (day i = start + i)."""
    dated = [(i, d.day) for i, d in enumerate(days) if d.day is not None]
    if not dated:
        return None
    start = dated[0][1] - timedelta(days=dated[0][0])
    if all(day == start + timedelta(days=i) for i, day in dated):
        return start
    return None


def draft_from(parsed: ParsedItinerary | None) -> ItineraryDraft:
    """Turn the parser's answer (None when parsing failed) into the review draft."""
    if parsed is None:
        return ItineraryDraft(itinerary=TripItinerary(), found=False)
    raw = [d for d in parsed.days if _cities(d)]
    kept = raw[:MAX_TRIP_DAYS]
    start = _start_date(kept)
    days = []
    for index, day in enumerate(kept):
        cities = _cities(day)
        days.append(
            ItineraryDay(
                day=start + timedelta(days=index) if start is not None else day.day,
                cities=cities,
                places=tuple(dict.fromkeys(p.strip() for p in day.places if p.strip())),
                activities=tuple(dict.fromkeys(a.strip() for a in day.activities if a.strip())),
                travel_day=day.travel_day or len(cities) == 2,
            )
        )
    itinerary = TripItinerary(
        start_date=start,
        days=tuple(days),
        cut_after_day_14=len(raw) > MAX_TRIP_DAYS,
        start_date_found=start is not None,
    )
    return ItineraryDraft(itinerary=itinerary, found=bool(days))
