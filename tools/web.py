"""Requests to public research services."""

import html
import logging
import re

import httpx2

log = logging.getLogger("dft.web")


class ServiceError(Exception):
    """A problem with an outside service, in words that can be shown to the user."""


def fetch(
    service: str, url: str, params: dict | None = None, accept: str = "", timeout: float = 30
) -> httpx2.Response:
    """Return a successful response, or raise ServiceError naming the service."""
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
        raise ServiceError(f"{service} returned an error ({response.status_code}).")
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
