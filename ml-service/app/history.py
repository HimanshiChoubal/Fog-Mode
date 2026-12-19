from datetime import date
from typing import List, Optional, Tuple

from opensearchpy import OpenSearch

from app.config import settings

_client = None


def get_client() -> OpenSearch:
    global _client
    if _client is None:
        _client = OpenSearch(hosts=[settings.opensearch_url], timeout=15)
    return _client


def ping() -> bool:
    try:
        return bool(get_client().ping())
    except Exception:
        return False


def fetch_history(train_number: str, station_code: str, before_date: date, limit: int = 400) -> List[dict]:
    """Delay snapshots for one train at one station, newest first, from run dates strictly
    before before_date. Mock rows are left out unless INCLUDE_MOCK=true, the same rule as training."""
    query = {
        "bool": {
            "filter": [
                {"term": {"trainNumber": train_number}},
                {"term": {"stationCode": station_code}},
                {"range": {"runDate": {"lt": before_date.isoformat()}}},
            ]
        }
    }
    if not settings.include_mock:
        query["bool"]["must_not"] = [{"term": {"source": "mock"}}]

    body = {
        "size": limit,
        "sort": [{"runDate": "desc"}, {"snapshotTime": "desc"}],
        "query": query,
    }
    res = get_client().search(index=settings.history_index, body=body)
    return [hit["_source"] for hit in res["hits"]["hits"]]


def fetch_train_info(train_number: str) -> Tuple[Optional[str], List[str]]:
    """Returns (train type, ordered station codes). (None, []) if the train is unknown."""
    body = {
        "size": 200,
        "sort": [{"stopSequence": "asc"}],
        "query": {"term": {"trainNumber": train_number}},
    }
    res = get_client().search(index=settings.timetable_index, body=body)
    hits = [h["_source"] for h in res["hits"]["hits"]]
    if not hits:
        return None, []
    return hits[0].get("trainType"), [h["stationCode"] for h in hits]