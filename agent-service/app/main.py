import hmac

from fastapi import Depends, FastAPI, Header, HTTPException

from app.config import settings
from app.schemas import ChatRequest, ChatResponse
from app.service import handle_chat

app = FastAPI(title="Fog Mode Agent Service", version="0.1")


def require_token(x_internal_token: str = Header(default="")) -> None:
    if not hmac.compare_digest(x_internal_token.encode("utf-8"), settings.internal_token.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Invalid service token")


@app.get("/health")
def health():
    return {"status": "ok", "llmEnabled": settings.llm_enabled, "model": settings.ollama_model}


@app.post("/v1/chat", response_model=ChatResponse, dependencies=[Depends(require_token)])
def chat(req: ChatRequest) -> ChatResponse:
    return handle_chat(req)