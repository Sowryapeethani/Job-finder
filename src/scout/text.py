"""Turning messy job-posting HTML into clean plain text."""

import html

from bs4 import BeautifulSoup


def html_to_text(raw: str | None) -> str:
    """Strip HTML tags and tidy whitespace. Greenhouse sends its HTML escaped
    (`&lt;p&gt;`), so we unescape first, then parse the real tags."""
    if not raw:
        return ""
    soup = BeautifulSoup(html.unescape(raw), "html.parser")
    return " ".join(soup.get_text(" ").split())
