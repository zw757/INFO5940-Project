"""A real container for U4 service, job and page tests: fake AI, fake network, sample closet.

``U4Network`` answers geocoding for the invented itineraries' cities, a forecast for any
day range, the archive for typical weather, and Nominatim from U3's fixtures. Each city
has its own climate, so trips cross weather needs.

``SolvingLLM`` stands in for the trip AI without hand-scripted outfits: the engine's
validator is captured as the engine calls it, and the fake answers with an assignment
the real validator accepts (a small search over the items in the context). Scripted
replies still come first, which is how hostile output is tested (injection layer 3).
Everything is invented: no photos, no personal data, no key.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import product
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel

from closetcast.agent.llm import AgentMessage, FinalOutput, ToolCallRequest, ToolDeclaration
from closetcast.container import AppContainer
from closetcast.domain.models import (
    AgentResult,
    Category,
    ChangedDay,
    ClosetItemSummary,
    ModelRole,
    ParsedItinerary,
    PlanningContext,
    TripDayChoice,
    TripOutput,
    TripPlanningContext,
    TripRefinementOutput,
)
from tests.fakes.llm import FakeLLMClient, TurnRecord
from tests.support.app import make_container
from tests.support.fixed import FixedClock
from tests.support.u3_app import U3Network, seed_u3

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ITINERARIES = FIXTURES / "itineraries"
SAMPLE_CLOSET = FIXTURES / "u4" / "sample_closet.json"

# name: (latitude, longitude, country, high, low, rain chance %)
CLIMATE: dict[str, tuple[float, float, str, float, float, int]] = {
    "lisbon": (38.72, -9.14, "Portugal", 17, 10, 70),
    "porto": (41.15, -8.61, "Portugal", 15, 8, 60),
    "madrid": (40.42, -3.70, "Spain", 12, 3, 10),
    "barcelona": (41.39, 2.17, "Spain", 16, 9, 20),
    "paris": (48.86, 2.35, "France", 8, 3, 50),
    "rome": (41.90, 12.50, "Italy", 14, 6, 30),
    "florence": (43.77, 11.26, "Italy", 12, 3, 20),
    "kyoto": (35.01, 135.77, "Japan", 10, 2, 10),
    "tokyo": (35.68, 139.69, "Japan", 11, 4, 20),
    "boston": (42.36, -71.06, "United States", 4, -3, 40),
    "new york": (40.71, -74.01, "United States", 6, 0, 30),
    "montreal": (45.50, -73.57, "Canada", -2, -10, 30),
    "ithaca": (42.44, -76.5, "United States", 1, -6, 30),
    "mexico city": (19.43, -99.13, "Mexico", 23, 8, 5),
    "singapore": (1.35, 103.82, "Singapore", 31, 25, 80),
}


class U4Network(U3Network):
    """U3's network with more cities, per-city climate and multi-day forecasts."""

    def __init__(self) -> None:
        super().__init__()
        self.forecast_calls = 0
        self.archive_calls = 0
        self.shift = 0.0  # added to every temperature: a later fetch sees new weather

    def _climate(self, request: httpx.Request) -> tuple[float, float, int]:
        lat = float(request.url.params["latitude"])
        for c_lat, _, _, high, low, rain in CLIMATE.values():
            if abs(c_lat - lat) < 0.05:
                return high + self.shift, low + self.shift, rain
        return self.high + self.shift, self.low + self.shift, self.rain

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        params = request.url.params
        if host == "geocoding-api.open-meteo.com":
            self.calls.append(host)
            key = params["name"].casefold()
            if key not in CLIMATE:
                return httpx.Response(200, json={"results": []})
            lat, lon, country, *_ = CLIMATE[key]
            found = {"name": key.title(), "latitude": lat, "longitude": lon, "country": country}
            return httpx.Response(200, json={"results": [found]})
        if host not in ("api.open-meteo.com", "archive-api.open-meteo.com"):
            return super().__call__(request)
        self.calls.append(host)
        if self.weather_down:
            return httpx.Response(503)
        high, low, rain = self._climate(request)
        start = date.fromisoformat(params["start_date"])
        end = date.fromisoformat(params.get("end_date", params["start_date"]))
        days = [(start + timedelta(n)).isoformat() for n in range((end - start).days + 1)]
        if host == "api.open-meteo.com":
            self.forecast_calls += 1
            daily = {
                "time": days,
                "temperature_2m_max": [high] * len(days),
                "temperature_2m_min": [low] * len(days),
                "precipitation_probability_max": [rain] * len(days),
            }
        else:
            self.archive_calls += 1
            daily = {
                "time": days,
                "temperature_2m_max": [high] * len(days),
                "temperature_2m_min": [low] * len(days),
                "precipitation_sum": [4.0 if rain >= 50 else 0.0] * len(days),
            }
        return httpx.Response(200, json={"daily": daily})


# ------------------------------------------------------------------ the solving fake AI


@dataclass
class Captured:
    context: PlanningContext
    validator: Callable[[Any], list[str]]


def _candidates(items: Sequence[ClosetItemSummary]) -> list[tuple[int, ...]]:
    """Every plausible outfit from these items: base, shoes, and no or one outer layer."""
    by: dict[Category, list[int]] = {c: [] for c in Category}
    for item in items:
        by[item.category].append(item.id)
    bases: list[tuple[int, ...]] = list(product(by[Category.TOP], by[Category.BOTTOM]))
    bases += [(d,) for d in by[Category.DRESS]]
    layers: list[tuple[int, ...]] = [(), *((o,) for o in by[Category.OUTERWEAR])]
    return [b + (s,) + layer for b in bases for s in by[Category.SHOES] for layer in layers]


def _day_ok(problems: list[str], day: int) -> bool:
    return not any(p.startswith(f"day {day}: ") for p in problems)


def solve_trip(
    context: TripPlanningContext, validate: Callable[[TripOutput], list[str]]
) -> TripOutput:
    """A whole-trip answer the validator accepts (depth-first, varied bases first)."""
    numbers = [d.day_number for d in context.days]
    options: dict[int, list[tuple[int, ...]]] = {}
    for n in numbers:
        options[n] = [
            ids for ids in _candidates(context.items) if _day_ok(validate(_output({n: ids})), n)
        ]
    chosen: dict[int, tuple[int, ...]] = {}
    budget = [20000]

    def ordered(n: int) -> list[tuple[int, ...]]:
        used_bases = {ids[:2] for ids in chosen.values()}
        worn = [i for ids in chosen.values() for i in ids]
        return sorted(
            options[n], key=lambda ids: (ids[:2] in used_bases, sum(worn.count(i) for i in ids))
        )

    def search(k: int) -> bool:
        if k == len(numbers):
            return validate(_output(chosen)) == []
        n = numbers[k]
        for ids in ordered(n):
            budget[0] -= 1
            if budget[0] < 0:
                return False
            chosen[n] = ids
            problems = validate(_output(chosen))
            if not any(p.startswith("REWEAR_RULE") for p in problems) and search(k + 1):
                return True
            del chosen[n]
        return False

    if not search(0):
        raise AssertionError("the solver found no valid trip answer")
    return _output(chosen)


def _output(chosen: dict[int, tuple[int, ...]]) -> TripOutput:
    return TripOutput.model_construct(
        days=[
            TripDayChoice(day_number=n, item_ids=list(ids), explanation=f"Day {n} outfit.")
            for n, ids in sorted(chosen.items())
        ]
    )


def solve_refinement(
    context: TripPlanningContext,
    validate: Callable[[TripRefinementOutput], list[str]],
    days: Sequence[int],
) -> TripRefinementOutput:
    """Change exactly ``days``, each to a valid outfit unlike the saved one."""
    saved = {o.day_number: tuple(o.item_ids) for o in context.current_outfits}
    candidates = _candidates(context.items)
    changed: list[ChangedDay] = []
    for n in days:
        for ids in sorted(candidates, key=lambda ids: len(set(ids) & set(saved[n]))):
            if set(ids) == set(saved[n]):
                continue
            attempt = [*changed, _changed(n, ids)]
            if validate(TripRefinementOutput(changed_days=attempt)) == []:
                changed = attempt
                break
        else:
            raise AssertionError(f"the solver found no valid change for day {n}")
    return TripRefinementOutput(changed_days=changed)


def _changed(n: int, ids: tuple[int, ...]) -> ChangedDay:
    return ChangedDay(
        day_number=n,
        item_ids=list(ids),
        explanation=f"Day {n} revised.",
        reason="Warmer layers for the evening",
    )


@dataclass
class SolvingLLM(FakeLLMClient):
    """Scripted replies first; then ``trip`` and ``refine_trip`` are solved."""

    captured: list[Captured] = field(default_factory=list)
    refine_days: list[int] = field(default_factory=list)  # days refine_trip changes

    async def tool_turn[T: BaseModel](
        self,
        *,
        model_role: ModelRole,
        system: str,
        messages: Sequence[AgentMessage],
        tools: Sequence[ToolDeclaration],
        output_schema: type[T],
        purpose: str,
    ) -> ToolCallRequest | FinalOutput[T]:
        if self.script or purpose not in ("trip", "refine_trip"):
            return await super().tool_turn(
                model_role=model_role, system=system, messages=messages, tools=tools,
                output_schema=output_schema, purpose=purpose,
            )  # fmt: skip
        self.turns.append(
            TurnRecord(model_role, system, list(messages), [], output_schema, purpose)
        )
        latest = self.captured[-1]
        assert isinstance(latest.context, TripPlanningContext)
        answer: BaseModel
        if purpose == "trip":
            answer = solve_trip(latest.context, latest.validator)
        else:
            answer = solve_refinement(latest.context, latest.validator, self.refine_days)
        return FinalOutput(output=output_schema.model_validate(answer.model_dump()), raw_text="")


def capture_engine(container: AppContainer, llm: SolvingLLM) -> None:
    """Record each engine call's context and validator for the solving fake."""
    engine = container.engine
    real_run = engine.run

    async def run(config: Any, context: Any, user_data: str, validator: Any) -> AgentResult[Any]:
        llm.captured.append(Captured(context, validator))
        return await real_run(config, context, user_data, validator)

    engine.run = run  # type: ignore[method-assign]


# ------------------------------------------------------------------ container and data


def sample_closet() -> list[tuple[str, dict[str, Any]]]:
    data = json.loads(SAMPLE_CLOSET.read_text("utf-8"))
    return [(f"item{i['id']}", {k: v for k, v in i.items() if k != "id"}) for i in data["items"]]


def make_u4_container(
    data_dir: Path,
    *,
    llm: SolvingLLM | None = None,
    clock: FixedClock | None = None,
    network: U4Network | None = None,
    closet: list[tuple[str, dict[str, Any]]] | None = None,
    **settings: Any,
) -> tuple[AppContainer, SolvingLLM, U4Network]:
    llm = llm or SolvingLLM()
    network = network or U4Network()
    container = make_container(
        data_dir, llm=llm, clock=clock or FixedClock(), cities=network, **settings
    )
    seed_u3(container, closet=sample_closet() if closet is None else closet)
    capture_engine(container, llm)
    return container, llm, network


@dataclass(frozen=True)
class SampleItinerary:
    name: str
    text: str
    parsed: ParsedItinerary
    pdf: bool


def sample_itineraries() -> Iterator[SampleItinerary]:
    for path in sorted(ITINERARIES.glob("*.json")):
        data = json.loads(path.read_text("utf-8"))
        yield SampleItinerary(
            name=path.stem,
            text=data["text"],
            parsed=ParsedItinerary.model_validate(data["parsed"]),
            pdf=bool(data.get("pdf", False)),
        )
