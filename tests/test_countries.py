import pytest

from scout.countries import canonical_country, detect_countries


@pytest.mark.parametrize("location,expected", [
    ("Bangalore, India", {"India"}),
    ("Hyderabad", {"India"}),
    ("Remote - California", {"United States"}),
    ("Remote - US", {"United States"}),
    ("New Mexico", {"United States"}),                # not Mexico
    ("Mexico City", {"Mexico"}),
    ("Remote - Japan", {"Japan"}),
    ("Remote - Georgia", {"United States"}),          # the US state, not the country
    ("London, UK", {"United Kingdom"}),
    ("Toronto; New York", {"Canada", "United States"}),
    ("Remote", set()),
    ("Worldwide", set()),
    ("Tell us about it", set()),                      # lowercase "us" is not the US
    ("", set()),
])
def test_detect_countries(location, expected):
    assert detect_countries(location) == expected


def test_canonical_country():
    assert canonical_country("USA") == "United States"
    assert canonical_country("india") == "India"
    assert canonical_country("UK") == "United Kingdom"
    assert canonical_country("Narnia") == "Narnia"
