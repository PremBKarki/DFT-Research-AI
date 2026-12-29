"""Requests to public research services."""

import html
import logging
import re
import threading
import time
from collections import OrderedDict

import httpx2

log = logging.getLogger("dft.web")

# Services that allow only one request at a time, and the seconds between two requests.
# https://info.arxiv.org/help/api/tou.html and the REST API pages of Crossref
GAPS = {"arXiv": 3.0, "Crossref": 1.0}
_turns = {service: threading.Lock() for service in GAPS}
_last = dict.fromkeys(GAPS, float("-inf"))

KEEP = 3600  # seconds; the same search again is answered from memory
_CACHED = 100  # answers
_cache: OrderedDict[tuple, tuple[float, httpx2.Response]] = OrderedDict()
_cache_lock = threading.Lock()


class ServiceError(Exception):
    """A problem with an outside service, in words that can be shown to the user."""

    def __init__(self, text: str, status: int | None = None) -> None:
        super().__init__(text)
        self.status = status  # of the web request, e.g. 404


def fetch(
    service: str, url: str, params: dict | None = None, accept: str = "", timeout: float = 30
) -> httpx2.Response:
    """Return a successful response, or raise ServiceError naming the service."""
    key = (url, repr(params), accept)
    if (known := _remembered(key)) is not None:
        return known
    if service not in GAPS:
        response = _get(service, url, params, accept, timeout)
    else:
        if not _turns[service].acquire(timeout=timeout):
            raise ServiceError(f"{service} is busy with other searches. Try again later.")
        try:
            # Another visitor may have asked the same while this one was waiting.
            if (known := _remembered(key)) is not None:
                return known
            time.sleep(max(0.0, _last[service] + GAPS[service] - time.monotonic()))
            try:
                response = _get(service, url, params, accept, timeout)
            finally:
                _last[service] = time.monotonic()
        finally:
            _turns[service].release()
    with _cache_lock:
        _cache[key] = (time.monotonic(), response)
        _cache.move_to_end(key)
        while len(_cache) > _CACHED:
            _cache.popitem(last=False)
    return response


def _remembered(key: tuple) -> httpx2.Response | None:
    with _cache_lock:
        saved, response = _cache.get(key, (0.0, None))
    return response if response is not None and time.monotonic() - saved < KEEP else None


def _get(
    service: str, url: str, params: dict | None, accept: str, timeout: float
) -> httpx2.Response:
    try:
        response = httpx2.get(
            url,
            params=params,
            headers={"Accept": accept} if accept else None,
            timeout=timeout,
            follow_redirects=True,
        )
    except httpx2.HTTPError as error:
        log.error("%s: %s", service, type(error).__name__)
        raise ServiceError(f"{service} could not be reached. Try again later.") from error
    if response.status_code == 429:
        raise ServiceError(f"{service}: the request limit was reached. Try again later.")
    if not response.is_success:
        log.error("%s: status %s", service, response.status_code)
        raise ServiceError(f"{service} returned an error ({response.status_code}).", response.status_code)
    return response


def fetch_json(
    service: str, url: str, params: dict | None = None, timeout: float = 30
) -> dict:
    try:
        data = fetch(service, url, params, timeout=timeout).json()
    except ValueError as error:
        raise ServiceError(f"{service} returned an unreadable answer.") from error
    if not isinstance(data, dict):
        raise ServiceError(f"{service} returned an unexpected answer.")
    return data


def plain_text(text: str | None) -> str:
    """Remove HTML tags such as <sub> and extra spaces."""
    without_tags = re.sub(r"</?[a-zA-Z][^>]*>", "", html.unescape(text or ""))
    return " ".join(without_tags.split())
