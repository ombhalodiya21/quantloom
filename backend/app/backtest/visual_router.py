"""FastAPI router for deterministic visual strategy compilation."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from ..security import require_api_auth
from .visual_compiler import VisualCompileResponse, VisualStrategySpec, compile_visual_strategy

router = APIRouter(prefix="/api/v1/strategies", tags=["strategies"])


@router.post("/compile-blocks", response_model=VisualCompileResponse)
async def compile_visual_strategy_endpoint(
    payload: VisualStrategySpec,
    _auth: Annotated[dict[str, Any], Depends(require_api_auth)],
) -> VisualCompileResponse:
    """Deterministically compile visual rule blocks into AST-validated Strategy Python code."""
    try:
        return compile_visual_strategy(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
