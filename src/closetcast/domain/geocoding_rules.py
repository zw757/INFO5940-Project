"""City input and geocoding result selection (BR-G1 to BR-G3; Q14). Pure functions."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from closetcast.domain.errors import FieldProblem, ValidationFailedError

MAX_CITY_LENGTH = 100
_ALLOWED_PUNCTUATION = frozenset(" ,.'’-")


def normalize_city_input(text: str) -> str:
    """Trim, collapse spaces and validate (BR-G1). Raises VALIDATION_ERROR."""
    cleaned = " ".join(text.split())
    if not 1 <= len(cleaned) <= MAX_CITY_LENGTH:
        raise ValidationFailedError(
            fields=[FieldProblem(field="city", problem="must be 1 to 100 characters")]
        )
    if not any(ch.isalpha() for ch in cleaned) or not all(
        ch.isalpha() or ch in _ALLOWED_PUNCTUATION for ch in cleaned
    ):
        raise ValidationFailedError(
            fields=[
                FieldProblem(
                    field="city",
                    problem="may contain letters, spaces, commas, periods, hyphens "
                    "and apostrophes only",
                )
            ]
        )
    return cleaned


def cache_key(normalized: str) -> str:
    """BR-C2: lowercase with collapsed spaces."""
    return " ".join(normalized.lower().split())


def split_query(normalized: str) -> tuple[str, str | None]:
    """Text before the first comma is the name; the next segment is the qualifier (BR-G2)."""
    name, _, rest = normalized.partition(",")
    qualifier = rest.split(",")[0].strip() if rest else ""
    return name.strip(), (qualifier or None)


@dataclass(frozen=True)
class GeoCandidate:
    name: str
    region: str | None
    country: str
    latitude: float
    longitude: float


# Common abbreviations people type as the qualifier ("Ithaca, NY"). The geocoder returns
# full region and country names, so each is also tried in full (BR-G3, 2026-12-15).
QUALIFIER_ABBREVIATIONS: dict[str, str] = {
    "AL": "Alabama",
    "AK": "Alaska",
    "AZ": "Arizona",
    "AR": "Arkansas",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DE": "Delaware",
    "DC": "District of Columbia",
    "FL": "Florida",
    "GA": "Georgia",
    "HI": "Hawaii",
    "ID": "Idaho",
    "IL": "Illinois",
    "IN": "Indiana",
    "IA": "Iowa",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MS": "Mississippi",
    "MO": "Missouri",
    "MT": "Montana",
    "NE": "Nebraska",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "NJ": "New Jersey",
    "NM": "New Mexico",
    "NY": "New York",
    "NC": "North Carolina",
    "ND": "North Dakota",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "OR": "Oregon",
    "PA": "Pennsylvania",
    "PR": "Puerto Rico",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "UT": "Utah",
    "VT": "Vermont",
    "VA": "Virginia",
    "WA": "Washington",
    "WV": "West Virginia",
    "WI": "Wisconsin",
    "WY": "Wyoming",
    "US": "United States",
    "USA": "United States",
    "UK": "United Kingdom",
    "UAE": "United Arab Emirates",
    "TURKEY": "Republic of Türkiye",  # the geocoder's English name
}


def qualifier_forms(qualifier: str) -> tuple[str, ...]:
    """The qualifier itself and, for a known abbreviation, its full name (casefolded)."""
    wanted = qualifier.casefold()
    full = QUALIFIER_ABBREVIATIONS.get(qualifier.replace(".", "").strip().upper())
    return (wanted, full.casefold()) if full else (wanted,)


def select_result(candidates: Sequence[GeoCandidate], qualifier: str | None) -> GeoCandidate | None:
    """Top result, or the first whose region or country starts with the qualifier or the
    qualifier's full name when it is a known abbreviation (BR-G3)."""
    if qualifier is None:
        return candidates[0] if candidates else None
    forms = qualifier_forms(qualifier)
    for candidate in candidates:
        for field in (candidate.region, candidate.country):
            if field and field.casefold().startswith(forms):
                return candidate
    return None
