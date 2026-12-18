import hmac
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List

from cedarpy import Decision, is_authorized
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

log = logging.getLogger("fogmode.policy")

POLICY_DIR = Path(os.getenv("POLICY_DIR", str(Path(__file__).resolve().parents[2] / "policies")))
TOKEN = os.getenv("INTERNAL_SERVICE_TOKEN", "change-me-to-a-long-random-string")


def load_policies() -> str:
    files = sorted(POLICY_DIR.glob("*.cedar"))
    if not files:
        raise RuntimeError(f"No .cedar policy files found in {POLICY_DIR}")
    return "\n\n".join(f.read_text(encoding="utf-8") for f in files)


POLICIES = load_policies()
POLICY_COUNT = len(re.findall(r"^\s*(?:permit|forbid)\b", POLICIES, flags=re.MULTILINE))


class Ref(BaseModel):
    type: str = Field(pattern=r"^[A-Za-z]+$")
    id: str = Field(min_length=1, max_length=200)
    attrs: Dict[str, Any] = Field(default_factory=dict)


class AuthzRequest(BaseModel):
    principal: Ref
    action: str = Field(pattern=r"^[A-Za-z]+$")
    resource: Ref


def _uid(type_: str, id_: str) -> str:
    escaped = id_.replace("\\", "\\\\").replace('"', '\\"')
    return f'{type_}::"{escaped}"'


def _entity(ref: Ref) -> dict:
    attrs: Dict[str, Any] = {}
    for key, value in ref.attrs.items():
        if isinstance(value, dict) and set(value) == {"type", "id"}:
            attrs[key] = {"__entity": value}
        else:
            attrs[key] = value
    return {"uid": {"type": ref.type, "id": ref.id}, "attrs": attrs, "parents": []}


def decide(req: AuthzRequest) -> bool:
    request = {
        "principal": _uid(req.principal.type, req.principal.id),
        "action": _uid("Action", req.action),
        "resource": _uid(req.resource.type, req.resource.id),
        "context": {},
    }
    entities: List[dict] = [_entity(req.principal), _entity(req.resource)]
    result = is_authorized(request, POLICIES, entities)
    return result.decision == Decision.Allow


app = FastAPI(title="Fog Mode Policy Service", version="0.1")


def require_token(x_internal_token: str = Header(default="")) -> None:
    if not hmac.compare_digest(x_internal_token.encode("utf-8"), TOKEN.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Invalid service token")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "policyFiles": [f.name for f in sorted(POLICY_DIR.glob("*.cedar"))],
        "policyCount": POLICY_COUNT,
    }


@app.post("/v1/authorize", dependencies=[Depends(require_token)])
def authorize(req: AuthzRequest):
    try:
        allowed = decide(req)
    except Exception as exc:
        log.exception("Policy evaluation failed")
        raise HTTPException(status_code=500, detail="Policy evaluation failed") from exc
    return {"decision": "allow" if allowed else "deny"}