import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    backend_url: str = os.getenv("BACKEND_INTERNAL_URL", "http://localhost:8080")
    internal_token: str = os.getenv("INTERNAL_SERVICE_TOKEN", "change-me-to-a-long-random-string")
    ollama_host: str = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    llm_enabled: bool = os.getenv("LLM_ENABLED", "true").lower() == "true"
    llm_temperature: float = float(os.getenv("LLM_TEMPERATURE", "0.1"))
    llm_retries: int = int(os.getenv("LLM_RETRIES", "1"))
    request_timeout: float = float(os.getenv("BACKEND_TIMEOUT", "30"))


settings = Settings()