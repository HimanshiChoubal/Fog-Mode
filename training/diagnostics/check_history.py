import os

from opensearchpy import OpenSearch

URLS = ["http://localhost:9201", "http://localhost:9200"]
INDEX = os.getenv("OPENSEARCH_INDEX_HISTORY", "fog-delay-history")

for url in URLS:
    print(f"\n== {url}")
    try:
        client = OpenSearch(hosts=[url], timeout=10)
        if not client.ping():
            print("  not reachable")
            continue
        if not client.indices.exists(index=INDEX):
            print(f"  reachable, but the index {INDEX} does not exist")
            continue
        body = {
            "size": 0,
            "track_total_hits": True,
            "aggs": {
                "by_source": {
                    "terms": {"field": "source"},
                    "aggs": {
                        "lo": {"min": {"field": "runDate"}},
                        "hi": {"max": {"field": "runDate"}},
                    },
                }
            },
        }
        res = client.search(index=INDEX, body=body)
        print(f"  total documents: {res['hits']['total']['value']}")
        for b in res["aggregations"]["by_source"]["buckets"]:
            print(
                f"    {b['key']}: {b['doc_count']} docs, "
                f"{b['lo'].get('value_as_string')} to {b['hi'].get('value_as_string')}"
            )
    except Exception as exc:
        print("  error:", str(exc)[:150])