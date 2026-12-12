"""Shared HTTP code for all sources: a polite session and plain-language error messages."""

from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

USER_AGENT = "job-scout/0.1 (personal portfolio project)"
TIMEOUT_SECONDS = 20


class SourceError(Exception):
    """A source failed. `str(error)` is a message that is safe to show the user."""


def make_session() -> requests.Session:
    """A requests session that identifies itself and retries temporary failures 3 times."""
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    retry = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504],
                  raise_on_status=False)  # after the last retry, give us the response normally
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def get_json(session: requests.Session, url: str) -> Any:
    response = session.get(url, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


def classify_error(exc: requests.RequestException, source: str, company: str) -> str:
    """Turn a technical network error into a message that says what happened (decision 0015)."""
    if isinstance(exc, requests.Timeout):  # check before ConnectionError: a connect timeout is both
        return f"connection to {source} timed out"
    if isinstance(exc, requests.ConnectionError):
        return f"can't reach {source} (connection problem)"
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        code = exc.response.status_code
        if code == 404:
            return f"{company} board not found on {source} (check the slug in config.yaml)"
        return f"{source} is having problems (HTTP {code}), try later"
    return f"{source}: unexpected error ({type(exc).__name__})"
