"""The standard city suggestions are all valid city inputs with a qualifier."""

from __future__ import annotations

from closetcast.domain.geocoding_rules import normalize_city_input, split_query
from closetcast.domain.standard_cities import STANDARD_CITIES


def test_every_standard_city_is_a_valid_input_with_a_qualifier() -> None:
    for city in STANDARD_CITIES:
        assert normalize_city_input(city) == city
        name, qualifier = split_query(city)
        assert name and qualifier, city


def test_standard_cities_have_no_duplicates() -> None:
    keys = [c.casefold() for c in STANDARD_CITIES]
    assert len(keys) == len(set(keys))
