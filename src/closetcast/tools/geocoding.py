"""City geocoding through Open-Meteo, with cache and stale fallback (BR-G, BR-C).

Called by services, never exposed to the agent (AD-1).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from closetcast.db.cache import CacheRepository
from closetcast.domain.errors import (
    CityNotFoundError,
    GeocodingUnavailableError,
    ValidationFailedError,
)
from closetcast.domain.geocoding_rules import (
    GeoCandidate,
    cache_key,
    normalize_city_input,
    select_result,
    split_query,
)
from closetcast.domain.models import CacheKind, Freshness, GeoLocation
from closetcast.tools.http import Sleep, UpstreamError, get_json

logger = logging.getLogger(__name__)

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
MAX_RESULTS = 10
MIN_SUGGEST_LENGTH = 3
MAX_SUGGESTIONS = 6


class _CachedLocation(BaseModel):
    """Shape stored in the cache (validated on read; invalid entries count as missing)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    region: str | None
    country: str
    latitude: float
    longitude: float


class _ApiResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    latitude: float
    longitude: float
    country: str | None = None
    admin1: str | None = None
    feature_code: str | None = None


def suggestion_labels(payload: Any) -> list[str]:
    """Populated places as "City, Region, Country" inputs the geocoder accepts back (BR-G1,
    BR-G3); airports and other non-city features are left out. No duplicates."""
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        return []
    labels: list[str] = []
    seen: set[str] = set()
    for raw in payload["results"]:
        try:
            r = _ApiResult.model_validate(raw)
        except ValidationError:
            continue
        if not r.country or (r.feature_code and not r.feature_code.startswith("PPL")):
            continue
        parts = [r.name]
        if r.admin1 and r.admin1 != r.name:
            parts.append(r.admin1)
        parts.append(r.country)
        try:
            label = normalize_city_input(", ".join(parts))
        except ValidationFailedError:
            continue
        if label.casefold() not in seen:
            seen.add(label.casefold())
            labels.append(label)
        if len(labels) == MAX_SUGGESTIONS:
            break
    return labels


def _candidates(payload: Any) -> list[GeoCandidate]:
    if not isinstance(payload, dict):
        raise UpstreamError("geocoding", "unexpected payload", retryable=False)
    results = payload.get("results") or []
    if not isinstance(results, list):
        raise UpstreamError("geocoding", "unexpected payload", retryable=False)
    out: list[GeoCandidate] = []
    for raw in results:
        try:
            r = _ApiResult.model_validate(raw)
        except ValidationError:
            continue
        if not r.country or not (-90 <= r.latitude <= 90) or not (-180 <= r.longitude <= 180):
            continue
        region = r.admin1[:100] if r.admin1 else None
        out.append(GeoCandidate(r.name[:100], region, r.country[:100], r.latitude, r.longitude))
    return out


class Geocoder:
    def __init__(
        self, client: httpx.AsyncClient, cache: CacheRepository, sleep: Sleep | None = None
    ) -> None:
        self._client = client
        self._cache = cache
        self._sleep: Sleep = sleep or asyncio.sleep

    def _from_cache(self, key: str) -> tuple[_CachedLocation, Freshness] | None:
        hit = self._cache.get(CacheKind.GEOCODING, key)
        if hit is None:
            return None
        try:
            cached = _CachedLocation.model_validate(hit.value)
        except ValidationError:
            return None
        return cached, Freshness(fetched_at=hit.fetched_at, stale=hit.stale)

    @staticmethod
    def _location(cached: _CachedLocation, freshness: Freshness) -> GeoLocation:
        return GeoLocation(**cached.model_dump(), freshness=freshness)

    async def suggest(self, text: str) -> list[str]:
        """City suggestions while the user types (US-5.3). Never raises: on short or
        invalid text, or when Open-Meteo is unavailable, there are no suggestions and the
        typed text stays as it is. Not cached; the typed text is never logged."""
        try:
            name, _ = split_query(normalize_city_input(text))
        except ValidationFailedError:
            return []
        if len(name) < MIN_SUGGEST_LENGTH:
            return []
        try:
            payload = await get_json(
                self._client,
                "geocoding",
                GEOCODING_URL,
                {"name": name, "count": MAX_RESULTS, "language": "en", "format": "json"},
                attempts=1,  # no retry wait while the user types
                sleep=self._sleep,
            )
        except UpstreamError as exc:
            logger.warning("city suggestions failed", extra={"reason": exc.reason})
            return []
        return suggestion_labels(payload)

    async def geocode(self, city: str) -> GeoLocation:
        """Resolve a city (BR-G1 to BR-G4). Raises VALIDATION_ERROR, CITY_NOT_FOUND,
        GEOCODING_UNAVAILABLE."""
        normalized = normalize_city_input(city)
        key = cache_key(normalized)
        cached = self._from_cache(key)
        if cached is not None and not cached[1].stale:
            return self._location(*cached)

        name, qualifier = split_query(normalized)
        try:
            payload = await get_json(
                self._client,
                "geocoding",
                GEOCODING_URL,
                {"name": name, "count": MAX_RESULTS, "language": "en", "format": "json"},
                sleep=self._sleep,
            )
            candidates = _candidates(payload)
        except UpstreamError as exc:
            logger.warning("geocoding failed", extra={"reason": exc.reason})
            if cached is not None:  # stale fallback (BR-C3)
                return self._location(*cached)
            raise GeocodingUnavailableError(internal=exc.reason) from None

        chosen = select_result(candidates, qualifier)
        if chosen is None:
            raise CityNotFoundError()  # not cached (BR-C5)
        value = _CachedLocation(
            name=chosen.name,
            region=chosen.region,
            country=chosen.country,
            latitude=chosen.latitude,
            longitude=chosen.longitude,
        )
        self._cache.put(CacheKind.GEOCODING, key, value.model_dump())
        hit = self._from_cache(key)
        assert hit is not None
        return self._location(*hit)
