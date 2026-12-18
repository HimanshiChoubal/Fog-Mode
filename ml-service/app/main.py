from fastapi import FastAPI

from app.api.model_info import router as model_router
from app.api.predict import router as predict_router
from app.config import settings
from app.history import ping

app = FastAPI(title="Fog Mode ML Service", version=settings.model_version)
app.include_router(predict_router)
app.include_router(model_router)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "modelVersion": settings.model_version,
        "historyStore": "up" if ping() else "down",
    }