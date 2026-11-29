"""Small client for the Home Affairs API (the other organisation in this process)."""
import os
from typing import Optional

import httpx


class HomeAffairsUnavailable(Exception):
    """Home Affairs could not be reached or gave an unusable answer."""


def base_url() -> str:
    return os.environ.get("HOME_AFFAIRS_URL", "http://localhost:8001").rstrip("/")


def _get(path: str) -> Optional[dict]:
    try:
        response = httpx.get(f"{base_url()}{path}", timeout=5.0)
    except httpx.HTTPError as exc:
        raise HomeAffairsUnavailable(
            f"Could not reach Home Affairs at {base_url()} ({exc.__class__.__name__}). Is it running?"
        ) from exc
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise HomeAffairsUnavailable(f"Home Affairs answered HTTP {response.status_code}")
    return response.json()


def fetch_person(person_id: str) -> Optional[dict]:
    """GET /persons/{id}. Returns None when the person is not registered."""
    return _get(f"/persons/{person_id}")


def fetch_status(person_id: str) -> Optional[dict]:
    """GET /persons/{id}/status. Returns None when the person is not registered."""
    return _get(f"/persons/{person_id}/status")
