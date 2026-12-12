"""Working out which country a job location text refers to ("Remote - California" -> United States).

Countries come from the `pycountry` list; on top of that we add common alternative names, US
states, Canadian provinces and major cities. If nothing is recognised the country is *unknown*
and the country filter leaves the job alone (decision 0012: unknown = not evaluated).
"""

import re
from functools import cache

import pycountry

_US_STATES = [
    "Alabama",
    "Alaska",
    "Arizona",
    "Arkansas",
    "California",
    "Colorado",
    "Connecticut",
    "Delaware",
    "Florida",
    "Georgia",
    "Hawaii",
    "Idaho",
    "Illinois",
    "Indiana",
    "Iowa",
    "Kansas",
    "Kentucky",
    "Louisiana",
    "Maine",
    "Maryland",
    "Massachusetts",
    "Michigan",
    "Minnesota",
    "Mississippi",
    "Missouri",
    "Montana",
    "Nebraska",
    "Nevada",
    "New Hampshire",
    "New Jersey",
    "New Mexico",
    "New York",
    "North Carolina",
    "North Dakota",
    "Ohio",
    "Oklahoma",
    "Oregon",
    "Pennsylvania",
    "Rhode Island",
    "South Carolina",
    "South Dakota",
    "Tennessee",
    "Texas",
    "Utah",
    "Vermont",
    "Virginia",
    "Washington",
    "West Virginia",
    "Wisconsin",
    "Wyoming",
    "District of Columbia",
    "Washington D.C.",
    "Washington DC",
]

_MANUAL: dict[str, list[str]] = {
    "United States": [
        "USA", "US", "U.S.", "U.S.A.", "America", "United States of America", "NYC",
        "San Francisco", "Seattle", "Austin", "Boston", "Chicago", "Denver", "Atlanta",
        "Los Angeles", "San Jose", "Mountain View", "Palo Alto", "Sunnyvale", "Menlo Park",
        "Redwood City", "San Mateo", "Santa Clara", "Dallas", "Houston", "Miami", "Philadelphia",
        "Pittsburgh", "Phoenix", "Portland", "Raleigh", "Boulder", "San Diego", "Bay Area",
    ],
    "India": [
        "Bangalore", "Bengaluru", "Hyderabad", "Mumbai", "Pune", "Chennai", "Delhi", "New Delhi",
        "Gurgaon", "Gurugram", "Noida", "Kolkata", "Ahmedabad", "Karnataka", "Maharashtra",
        "Telangana", "Tamil Nadu", "Kochi", "Jaipur", "Chandigarh", "Coimbatore", "Indore",
        "Thiruvananthapuram", "Bhubaneswar", "Remote - India",
    ],
    "Canada": [
        "Ontario", "Quebec", "British Columbia", "Alberta", "Manitoba", "Nova Scotia", "Toronto",
        "Vancouver", "Montreal", "Ottawa", "Calgary", "Waterloo",
    ],
    "United Kingdom": [
        "UK", "U.K.", "England", "Scotland", "Wales", "Northern Ireland", "Great Britain",
        "London", "Manchester", "Edinburgh", "Bristol", "Glasgow", "Belfast", "Leeds",
    ],
    "Germany": ["Berlin", "Munich", "Hamburg", "Frankfurt"],
    "France": ["Paris"],
    "Ireland": ["Dublin", "Cork"],
    "Netherlands": ["Amsterdam", "Holland"],
    "Spain": ["Madrid", "Barcelona"],
    "Sweden": ["Stockholm"],
    "Denmark": ["Copenhagen"],
    "Switzerland": ["Zurich", "Geneva"],
    "Australia": ["Sydney", "Melbourne", "Brisbane"],
    "Japan": ["Tokyo", "Osaka"],
    "Israel": ["Tel Aviv", "Herzliya"],
    "United Arab Emirates": ["UAE", "Dubai", "Abu Dhabi"],
    "Brazil": ["Sao Paulo", "São Paulo", "Brasil"],
    "Mexico": ["Mexico City", "Guadalajara"],
    "Poland": ["Warsaw", "Krakow"],
    "Portugal": ["Lisbon"],
    "Italy": ["Milan"],
    "South Korea": ["Korea", "Seoul", "Republic of Korea"],
    "China": ["Beijing", "Shanghai", "Shenzhen"],
    "Taiwan": ["Taipei"],
    "Philippines": ["Manila"],
    "Vietnam": ["Ho Chi Minh", "Hanoi"],
    "Argentina": ["Buenos Aires"],
    "Colombia": ["Bogota"],
    "Turkey": ["Istanbul", "Türkiye", "Turkiye"],
    "Czechia": ["Prague", "Czech Republic"],
    "Romania": ["Bucharest"],
    "Ukraine": ["Kyiv", "Kiev"],
    "Egypt": ["Cairo"],
    "South Africa": ["Johannesburg", "Cape Town"],
    "Nigeria": ["Lagos"],
    "Kenya": ["Nairobi"],
    "Indonesia": ["Jakarta"],
    "Malaysia": ["Kuala Lumpur"],
    "Thailand": ["Bangkok"],
    "New Zealand": ["Auckland"],
    "Belgium": ["Brussels"],
    "Austria": ["Vienna"],
    "Finland": ["Helsinki"],
    "Norway": ["Oslo"],
    "Hungary": ["Budapest"],
    "Greece": ["Athens"],
    "Pakistan": ["Karachi", "Lahore"],
}


def _build_aliases() -> dict[str, str]:
    """alias (as written) -> canonical country name. Manual entries override pycountry."""
    aliases: dict[str, str] = {}
    for country in pycountry.countries:
        for name in {country.name, getattr(country, "common_name", None),
                     getattr(country, "official_name", None)}:
            if name:
                aliases[name] = country.name
    for state in _US_STATES:
        aliases[state] = "United States"
    for country, names in _MANUAL.items():
        for name in names:
            aliases[name] = country
        aliases[country] = country
    return aliases


_ALIASES = _build_aliases()
_CANONICAL = {alias.casefold(): country for alias, country in _ALIASES.items()}


def _pattern(alias: str) -> re.Pattern:
    # Short or dotted aliases (US, UK, U.S.) must be written in capitals so that the ordinary
    # word "us" is not read as the United States.
    flags = 0 if (len(alias) <= 3 or "." in alias) else re.IGNORECASE
    return re.compile(rf"(?<!\w){re.escape(alias)}(?!\w)", flags)


# Longest aliases first, so "New Mexico" is matched (and removed) before "Mexico".
_PATTERNS = [(_pattern(a), c) for a, c in sorted(_ALIASES.items(), key=lambda kv: -len(kv[0]))]


@cache
def detect_countries(location: str) -> frozenset[str]:
    """All countries named in a location text; empty if none is recognised."""
    text, found = location, set()
    for pattern, country in _PATTERNS:
        if pattern.search(text):
            found.add(country)
            text = pattern.sub(" ", text)  # remove it so shorter aliases inside can't match
    return frozenset(found)


def canonical_country(name: str) -> str:
    """The standard name for a country the user typed (USA -> United States); else as typed."""
    return _CANONICAL.get(name.strip().casefold(), name.strip())
