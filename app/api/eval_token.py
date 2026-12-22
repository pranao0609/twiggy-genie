"""Exact evaluation token endpoint: POST /api/eval/token."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.auth import EvalTokenRequest, EvalTokenResponse
from app.services.auth_service import mint_eval_token
from app.services.rate_limit import enforce_rate_limit


router = APIRouter(prefix="/api/eval", tags=["eval"])


@router.post("/token", response_model=EvalTokenResponse)
def create_eval_token(
    payload: EvalTokenRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> EvalTokenResponse:
    """Create a fresh isolated user with exact supplied profile and return {"token": "..."}."""
    settings = get_settings()
    enforce_rate_limit(db, request, scope="eval.token", limit=settings.rate_limit_eval_token_per_min)
    trace_id = getattr(request.state, "trace_id", None)
    token = mint_eval_token(db, payload, trace_id=trace_id)
    return EvalTokenResponse(token=token)
