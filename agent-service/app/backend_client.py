from typing import Any, Dict, List, Tuple

import requests

from app.config import settings


class BackendError(Exception):
    pass


_session = requests.Session()
_session.headers.update({"X-Internal-Token": settings.internal_token})


def _url(path: str) -> str:
    return f"{settings.backend_url}{path}"


def search_stations(query: str) -> List[Dict[str, Any]]:
    try:
        r = _session.get(_url("/internal/v1/stations/search"), params={"q": query}, timeout=settings.request_timeout)
    except requests.RequestException as exc:
        raise BackendError(str(exc)) from exc
    if r.status_code != 200:
        raise BackendError(f"station search returned {r.status_code}")
    return r.json()


def trains_between(frm: str, to: str, day: str) -> List[Dict[str, Any]]:
    try:
        r = _session.get(
            _url("/internal/v1/trains/between"),
            params={"from": frm, "to": to, "date": day},
            timeout=settings.request_timeout,
        )
    except requests.RequestException:
        return []
    return r.json() if r.status_code == 200 else []


def assess(payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    try:
        r = _session.post(_url("/internal/v1/journeys/assess"), json=payload, timeout=settings.request_timeout)
    except requests.RequestException as exc:
        raise BackendError(str(exc)) from exc
    try:
        body = r.json()
    except ValueError:
        body = {}
    return r.status_code, body