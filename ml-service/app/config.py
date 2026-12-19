import os
from dataclasses import dataclass
from pathlib import Path

_SERVICE_DIR = Path(__file__).resolve().parents[1]
_PROJECT_DIR = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    opensearch_url: str = os.getenv("OPENSEARCH_URL", "http://127.0.0.1:9201")
    history_index: str = os.getenv("OPENSEARCH_INDEX_HISTORY", "fog-delay-history")
    timetable_index: str = os.getenv("OPENSEARCH_INDEX_TIMETABLE", "fog-timetable")
    internal_token: str = os.getenv("INTERNAL_SERVICE_TOKEN", "change-me-to-a-long-random-string")
    model_version: str = "persistence-baseline-0.1"
    include_mock: bool = os.getenv("INCLUDE_MOCK", "false").lower() == "true"
    model_store: str = os.getenv("MODEL_STORE", str(_SERVICE_DIR / "model_store"))
    aws_endpoint: str = os.getenv("AWS_ENDPOINT_URL", "http://localhost:4566")
    aws_region: str = os.getenv("AWS_DEFAULT_REGION", "ap-south-1")
    raw_bucket: str = os.getenv("S3_BUCKET_RAW", "fog-raw-snapshots")
    weather_backfill_dir: str = os.getenv(
        "WEATHER_BACKFILL_DIR", str(_PROJECT_DIR / "data" / "external" / "weather")
    )


settings = Settings()