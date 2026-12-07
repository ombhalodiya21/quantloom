"""Sandboxed Research Notebook engine, kernel state manager, and .ipynb v4 import/export."""

from __future__ import annotations

import ast
import asyncio
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.router import db_session
from ..backtest.sandbox import StrategyValidationError
from ..community.forum import (
    ALLOWED_SNAPSHOT_KEYS,
    _author_display_name,
    _clean_tags,
    sanitize_markdown_text,
)
from ..config import settings
from ..projects.models import ActivityEvent, BacktestRun, ResearchNotebook, ResearchPost
from ..projects.router import require_project_role
from ..security import require_api_auth
from .sandbox_worker import NotebookSecurityError, validate_notebook_ast

router = APIRouter(tags=["research-notebooks"])
DbSession = Annotated[AsyncSession, Depends(db_session)]

# Ephemeral per-notebook JSON-serialized Python variable state (reset via /restart)
_KERNEL_STATES: dict[str, dict[str, Any]] = {}
_KERNEL_COUNTERS: dict[str, int] = {}

DEFAULT_NOTEBOOK_CELLS: list[dict[str, Any]] = [
    {
        "id": "cell-intro",
        "cell_type": "markdown",
        "source": (
            "# Quantitative Research Workspace\n\n"
            "Use `ql_data.ohlcv(symbol, timeframe, source, limit)` to inspect normalized OHLCV "
            "data across Binance, Kotak Neo, Alpaca, or deterministic synthetic series.\n"
            "Press **Shift+Enter** inside any code cell to execute."
        ),
        "outputs": [],
        "execution_count": None,
    },
    {
        "id": "cell-ohlcv",
        "cell_type": "code",
        "source": (
            'df = ql_data.ohlcv("BTCUSDT", timeframe="1h", source="auto", limit=120)\n'
            'df["sma_fast"] = df["close"].rolling(9).mean()\n'
            'df["sma_slow"] = df["close"].rolling(21).mean()\n'
            'df["ret_1h_pct"] = df["close"].pct_change() * 100\n'
            'print("Loaded", len(df), "bars | Close max:", round(df["close"].max(), 2))\n'
            'ql_chart.line(df.dropna(), title="BTCUSDT Close", y_cols=["close", "sma_fast"])\n'
            'df.tail(10)[["datetime", "close", "sma_fast", "sma_slow", "ret_1h_pct"]]'
        ),
        "outputs": [],
        "execution_count": None,
    },
]


class NotebookCellSchema(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    cell_type: Literal["code", "markdown"] = "code"
    source: str = ""
    outputs: list[dict[str, Any]] = Field(default_factory=list)
    execution_count: int | None = None


class NotebookCreateRequest(BaseModel):
    project_id: str
    title: str = Field(default="Research Notebook", min_length=1, max_length=160)


class NotebookPatchRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    cells: list[NotebookCellSchema] | None = None


class ExecuteCellRequest(BaseModel):
    cell_id: str = Field(min_length=1, max_length=64)
    code: str
    symbol: str = Field(default="BTCUSDT", min_length=1, max_length=32)
    timeframe: Literal["1m", "5m", "15m", "1h", "1d"] = "1h"
    source: Literal["auto", "binance", "alpaca", "finnhub", "kotak_neo", "synthetic"] = "auto"
    limit: int = Field(default=120, ge=10, le=500)


class ImportIpynbRequest(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    ipynb: dict[str, Any]


class PublishNotebookRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    summary: str = Field(default="", max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=10)
    linked_backtest_id: str | None = Field(default=None, max_length=64)


def _notebook_view(nb: ResearchNotebook) -> dict[str, Any]:
    return {
        "id": nb.id,
        "project_id": nb.project_id,
        "title": nb.title,
        "cells": list(nb.cells_json or []),
        "created_at": nb.created_at.isoformat(),
        "updated_at": nb.updated_at.isoformat(),
    }


def _extract_ohlcv_requests(
    tree: ast.Module, default_symbol: str, default_tf: str, default_src: str, default_limit: int
) -> list[tuple[str, str, str, int]]:
    requests: list[tuple[str, str, str, int]] = [
        (default_symbol.strip().upper(), default_tf, default_src, default_limit)
    ]
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"ohlcv", "bars", "history"}
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "ql_data"
        ):
            sym = default_symbol.strip().upper()
            tf = default_tf
            src = default_src
            lim = default_limit
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(
                node.args[0].value, str
            ):
                sym = node.args[0].value.strip().upper() or sym
            for kw in node.keywords:
                if isinstance(kw.value, ast.Constant):
                    if kw.arg == "symbol" and isinstance(kw.value.value, str):
                        sym = kw.value.value.strip().upper() or sym
                    elif kw.arg == "timeframe" and isinstance(kw.value.value, str):
                        tf = kw.value.value.strip()
                    elif kw.arg == "source" and isinstance(kw.value.value, str):
                        src = kw.value.value.strip().lower()
                    elif kw.arg in {"limit", "bars"} and isinstance(kw.value.value, int):
                        lim = max(10, min(int(kw.value.value), 500))
            requests.append((sym, tf, src, lim))
    return list(dict.fromkeys(requests))


def _build_notebook_worker_cmd() -> list[str]:
    if settings.resolved_sandbox_mode == "CONTAINER":
        return [
            "docker",
            "run",
            "--rm",
            "-i",
            "--user",
            "10001:10001",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "--pids-limit",
            "64",
            "--memory",
            "256m",
            "--cpus",
            "0.5",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=32m",
            settings.strategy_runner_image,
            "python",
            "-m",
            "app.research.sandbox_worker",
        ]
    return [sys.executable, "-m", "app.research.sandbox_worker"]


def _run_sandboxed_cell_sync(
    *,
    code: str,
    state: dict[str, Any],
    prefetched_bars: dict[str, list[dict[str, Any]]],
    timeout_seconds: float = 12.0,
) -> dict[str, Any]:
    backend_root = Path(__file__).resolve().parents[2]
    safe_env = {
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
    }
    payload = {
        "code": code,
        "state": state,
        "prefetched_bars": prefetched_bars,
    }
    completed = subprocess.run(
        _build_notebook_worker_cmd(),
        cwd=str(backend_root),
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        env=safe_env,
        check=False,
    )
    if completed.returncode != 0:
        err = (completed.stderr or completed.stdout or "Notebook sandbox failed.").strip()
        raise StrategyValidationError(err)
    output = json.loads(completed.stdout or "{}")
    if output.get("security_error"):
        raise NotebookSecurityError(str(output["security_error"]))
    return output


def normalize_ipynb_to_cells(ipynb: dict[str, Any]) -> tuple[str | None, list[dict[str, Any]]]:
    """Validate and convert an nbformat v4 dictionary into QuantLoom notebook cells."""
    nbformat = int(ipynb.get("nbformat", 0) or 0)
    raw_cells = ipynb.get("cells")
    if nbformat != 4 or not isinstance(raw_cells, list):
        raise HTTPException(
            status_code=422, detail="Only nbformat v4 (.ipynb) JSON documents are supported."
        )

    parsed_cells: list[dict[str, Any]] = []
    for idx, cell in enumerate(raw_cells):
        if not isinstance(cell, dict):
            continue
        raw_type = str(cell.get("cell_type", "code")).lower()
        cell_type = "markdown" if raw_type == "markdown" else "code"
        src = cell.get("source", "")
        source_text = "".join(str(line) for line in src) if isinstance(src, list) else str(src)
        cid = str(cell.get("id") or f"cell-imp-{idx + 1}-{uuid.uuid4().hex[:6]}")
        exec_count = cell.get("execution_count") if cell_type == "code" else None
        parsed_cells.append(
            {
                "id": cid[:64],
                "cell_type": cell_type,
                "source": source_text,
                "outputs": [],
                "execution_count": exec_count if isinstance(exec_count, int) else None,
            }
        )

    title: str | None = None
    meta = ipynb.get("metadata")
    if isinstance(meta, dict) and isinstance(meta.get("title"), str) and meta["title"].strip():
        title = meta["title"].strip()[:160]
    return title, parsed_cells


def notebook_to_ipynb_v4(nb: ResearchNotebook) -> dict[str, Any]:
    """Export a ResearchNotebook strictly to valid nbformat v4.5 JSON."""
    exported_cells: list[dict[str, Any]] = []
    for cell in nb.cells_json or []:
        cell_type = "markdown" if cell.get("cell_type") == "markdown" else "code"
        src_str = str(cell.get("source", ""))
        src_lines = src_str.splitlines(keepends=True) if src_str else []
        if cell_type == "markdown":
            exported_cells.append(
                {
                    "id": str(cell.get("id") or uuid.uuid4().hex[:8]),
                    "cell_type": "markdown",
                    "metadata": {},
                    "source": src_lines,
                }
            )
            continue

        nb_outputs: list[dict[str, Any]] = []
        for out in cell.get("outputs") or []:
            otype = out.get("output_type")
            if otype == "stream":
                txt = str(out.get("text", ""))
                nb_outputs.append(
                    {
                        "output_type": "stream",
                        "name": str(out.get("name", "stdout")),
                        "text": txt.splitlines(keepends=True),
                    }
                )
            elif otype == "image_png" and out.get("data"):
                nb_outputs.append(
                    {
                        "output_type": "display_data",
                        "data": {"image/png": str(out["data"])},
                        "metadata": {},
                    }
                )
            elif otype == "dataframe":
                summary = f"DataFrame {out.get('shape', [0, 0])}: {out.get('columns', [])}"
                nb_outputs.append(
                    {
                        "output_type": "execute_result",
                        "execution_count": cell.get("execution_count") or 1,
                        "data": {
                            "text/plain": [summary],
                            "application/vnd.quantloom.dataframe+json": out,
                        },
                        "metadata": {},
                    }
                )
            elif otype == "chart_json":
                nb_outputs.append(
                    {
                        "output_type": "display_data",
                        "data": {
                            "text/plain": [f"Chart({out.get('title', 'Chart')})"],
                            "application/vnd.quantloom.chart+json": out,
                        },
                        "metadata": {},
                    }
                )
            elif otype == "text":
                nb_outputs.append(
                    {
                        "output_type": "execute_result",
                        "execution_count": cell.get("execution_count") or 1,
                        "data": {"text/plain": str(out.get("text", "")).splitlines(keepends=True)},
                        "metadata": {},
                    }
                )
            elif otype == "error":
                nb_outputs.append(
                    {
                        "output_type": "error",
                        "ename": "SandboxExecutionError",
                        "evalue": str(out.get("text", "")),
                        "traceback": str(out.get("text", "")).splitlines(),
                    }
                )

        exported_cells.append(
            {
                "id": str(cell.get("id") or uuid.uuid4().hex[:8]),
                "cell_type": "code",
                "execution_count": cell.get("execution_count"),
                "metadata": {},
                "source": src_lines,
                "outputs": nb_outputs,
            }
        )

    return {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "title": nb.title,
            "kernelspec": {
                "display_name": "QuantLoom AST Sandbox (Python 3.11)",
                "language": "python",
                "name": "quantloom-python3",
            },
            "language_info": {"name": "python", "version": "3.11"},
        },
        "cells": exported_cells,
    }


async def _get_authorized_notebook(
    session: AsyncSession, notebook_id: str, user_id: str | None, *, write: bool
) -> ResearchNotebook:
    nb = await session.get(ResearchNotebook, notebook_id)
    if nb is None:
        raise HTTPException(status_code=404, detail="Research notebook not found.")
    if not user_id:
        raise HTTPException(status_code=401, detail="Sign in to access project notebooks.")
    await require_project_role(session, nb.project_id, user_id, write=write)
    return nb


@router.get("/api/notebooks", dependencies=[Depends(require_api_auth)])
async def list_notebooks(
    request: Request,
    session: DbSession,
    project_id: str = Query(..., min_length=1),
) -> list[dict[str, Any]]:
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="Sign in to view project notebooks.")
    await require_project_role(session, project_id, str(user_id), write=False)

    rows = (
        await session.scalars(
            select(ResearchNotebook)
            .where(ResearchNotebook.project_id == project_id)
            .order_by(desc(ResearchNotebook.updated_at))
        )
    ).all()

    if not rows:
        starter = ResearchNotebook(
            id=str(uuid.uuid4()),
            project_id=project_id,
            title="Primary Research Notebook",
            cells_json=DEFAULT_NOTEBOOK_CELLS,
        )
        session.add(starter)
        await session.commit()
        await session.refresh(starter)
        rows = [starter]

    return [_notebook_view(row) for row in rows]


@router.post("/api/notebooks", status_code=201, dependencies=[Depends(require_api_auth)])
async def create_notebook(
    payload: NotebookCreateRequest,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="Sign in to create notebooks.")
    await require_project_role(session, payload.project_id, str(user_id), write=True)

    nb = ResearchNotebook(
        id=str(uuid.uuid4()),
        project_id=payload.project_id,
        title=payload.title.strip(),
        cells_json=DEFAULT_NOTEBOOK_CELLS,
    )
    session.add(nb)
    await session.commit()
    await session.refresh(nb)
    return _notebook_view(nb)


@router.get("/api/notebooks/{notebook_id}", dependencies=[Depends(require_api_auth)])
async def get_notebook(
    notebook_id: str,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    nb = await _get_authorized_notebook(session, notebook_id, user_id, write=False)
    return _notebook_view(nb)


@router.patch("/api/notebooks/{notebook_id}", dependencies=[Depends(require_api_auth)])
async def update_notebook(
    notebook_id: str,
    payload: NotebookPatchRequest,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    nb = await _get_authorized_notebook(session, notebook_id, user_id, write=True)
    if payload.title is not None:
        nb.title = payload.title.strip()
    if payload.cells is not None:
        nb.cells_json = [cell.model_dump() for cell in payload.cells]
    nb.updated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(nb)
    return _notebook_view(nb)


@router.post("/api/notebooks/{notebook_id}/restart", dependencies=[Depends(require_api_auth)])
async def restart_notebook_kernel(
    notebook_id: str,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    nb = await _get_authorized_notebook(session, notebook_id, user_id, write=True)
    _KERNEL_STATES.pop(notebook_id, None)
    _KERNEL_COUNTERS[notebook_id] = 0
    cleaned_cells: list[dict[str, Any]] = []
    for cell in nb.cells_json or []:
        updated = dict(cell)
        updated["outputs"] = []
        updated["execution_count"] = None
        cleaned_cells.append(updated)
    nb.cells_json = cleaned_cells
    nb.updated_at = datetime.now(UTC)
    await session.commit()
    return {"restarted": True, "notebook": _notebook_view(nb)}


@router.post(
    "/api/notebooks/{notebook_id}/execute-cell",
    dependencies=[Depends(require_api_auth)],
)
async def execute_notebook_cell(
    notebook_id: str,
    payload: ExecuteCellRequest,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    nb = await _get_authorized_notebook(session, notebook_id, user_id, write=True)

    try:
        tree = validate_notebook_ast(payload.code)
    except NotebookSecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    ohlcv_requests = _extract_ohlcv_requests(
        tree, payload.symbol, payload.timeframe, payload.source, payload.limit
    )
    prefetched_bars: dict[str, list[dict[str, Any]]] = {}
    market_registry = request.app.state.market_registry
    for sym, tf, src, lim in ohlcv_requests:
        if src == "synthetic":
            continue
        try:
            _prov, bars, _status, _fb = await market_registry.get_candles(
                sym, timeframe=tf, provider_name=src, limit=lim
            )
            prefetched_bars[f"{sym}|{tf}|{src}|{lim}"] = [b.model_dump() for b in bars]
        except Exception:
            continue

    started = time.perf_counter()
    prior_state = _KERNEL_STATES.get(notebook_id, {})
    try:
        raw_result = await asyncio.to_thread(
            _run_sandboxed_cell_sync,
            code=payload.code,
            state=prior_state,
            prefetched_bars=prefetched_bars,
        )
    except NotebookSecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(
            status_code=408, detail="Notebook cell execution exceeded timeout limit."
        ) from exc
    except StrategyValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
    if isinstance(raw_result.get("state"), dict):
        _KERNEL_STATES[notebook_id] = raw_result["state"]

    exec_count = _KERNEL_COUNTERS.get(notebook_id, 0) + 1
    _KERNEL_COUNTERS[notebook_id] = exec_count

    stdout_str = str(raw_result.get("stdout", ""))
    stderr_str = str(raw_result.get("stderr", ""))
    outputs: list[dict[str, Any]] = []
    if stdout_str:
        outputs.append({"output_type": "stream", "name": "stdout", "text": stdout_str})
    outputs.extend(list(raw_result.get("outputs") or []))
    if stderr_str:
        outputs.append({"output_type": "error", "text": stderr_str})

    updated_cells: list[dict[str, Any]] = []
    found = False
    for cell in nb.cells_json or []:
        if cell.get("id") == payload.cell_id:
            found = True
            updated_cells.append(
                {
                    "id": payload.cell_id,
                    "cell_type": "code",
                    "source": payload.code,
                    "outputs": outputs,
                    "execution_count": exec_count,
                }
            )
        else:
            updated_cells.append(dict(cell))
    if not found:
        updated_cells.append(
            {
                "id": payload.cell_id,
                "cell_type": "code",
                "source": payload.code,
                "outputs": outputs,
                "execution_count": exec_count,
            }
        )

    nb.cells_json = updated_cells
    nb.updated_at = datetime.now(UTC)
    await session.commit()

    return {
        "cell_id": payload.cell_id,
        "execution_count": exec_count,
        "duration_ms": duration_ms,
        "stdout": stdout_str,
        "stderr": stderr_str,
        "outputs": outputs,
    }


@router.post(
    "/api/notebooks/{notebook_id}/import-ipynb",
    dependencies=[Depends(require_api_auth)],
)
async def import_ipynb_notebook(
    notebook_id: str,
    payload: ImportIpynbRequest,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    nb = await _get_authorized_notebook(session, notebook_id, user_id, write=True)
    title, cells = normalize_ipynb_to_cells(payload.ipynb)
    _KERNEL_STATES.pop(notebook_id, None)
    _KERNEL_COUNTERS[notebook_id] = 0
    if payload.title and payload.title.strip():
        nb.title = payload.title.strip()
    elif title:
        nb.title = title
    nb.cells_json = cells
    nb.updated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(nb)
    return _notebook_view(nb)


@router.get(
    "/api/notebooks/{notebook_id}/export-ipynb",
    dependencies=[Depends(require_api_auth)],
)
async def export_ipynb_notebook(
    notebook_id: str,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    nb = await _get_authorized_notebook(session, notebook_id, user_id, write=False)
    return notebook_to_ipynb_v4(nb)


@router.post(
    "/api/notebooks/{notebook_id}/publish",
    status_code=201,
    dependencies=[Depends(require_api_auth)],
)
async def publish_notebook_as_research_post(
    notebook_id: str,
    payload: PublishNotebookRequest,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    """Publish a sanitized ResearchPost built from notebook markdown & output artifacts."""
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="Sign in to publish research.")
    nb = await _get_authorized_notebook(session, notebook_id, str(user_id), write=True)

    title = sanitize_markdown_text(payload.title or nb.title)[:200] or "Research Study"
    sections: list[str] = []
    chart_titles: list[str] = []
    for idx, raw_cell in enumerate(nb.cells_json or [], start=1):
        ctype = raw_cell.get("cell_type")
        src = sanitize_markdown_text(str(raw_cell.get("source") or ""))
        if ctype == "markdown" and src:
            sections.append(src)
        elif ctype == "code":
            for out in raw_cell.get("outputs") or []:
                otype = out.get("output_type")
                if otype == "stream" and out.get("text"):
                    cleaned_stream = sanitize_markdown_text(str(out["text"]))[:1500]
                    sections.append(f"### Cell [{idx}] Output\n```\n{cleaned_stream}\n```")
                elif otype in {"chart", "chart_json"}:
                    ctitle = sanitize_markdown_text(str(out.get("title") or "Chart"))
                    chart_titles.append(ctitle)
                    sections.append(f"- Rendered interactive chart: **{ctitle}**")
                elif otype == "dataframe":
                    shape = out.get("shape") or [0, 0]
                    sections.append(
                        f"- Computed research table ({shape[0]} rows x {shape[1]} cols): "
                        + ", ".join(str(c) for c in (out.get("columns") or [])[:8])
                    )

    if not sections:
        sections.append(sanitize_markdown_text(payload.summary or title))

    body = "\n\n".join(sections)[:20000]
    summary = sanitize_markdown_text(payload.summary)[:2000] or (
        f"Published from notebook '{title}'"
        + (f" with {len(chart_titles)} chart(s)." if chart_titles else ".")
    )

    snap_metrics: dict[str, Any] = {}
    if payload.linked_backtest_id:
        run = await session.get(BacktestRun, payload.linked_backtest_id)
        if run is not None and (run.user_id is None or run.user_id == str(user_id)):
            raw_m = dict(run.metrics_json or {})
            snap_metrics = {k: raw_m[k] for k in ALLOWED_SNAPSHOT_KEYS if k in raw_m}

    post = ResearchPost(
        id=str(uuid.uuid4()),
        author_id=str(user_id),
        author_name=await _author_display_name(session, str(user_id)),
        title=title,
        summary=summary,
        body=body,
        tags_json=_clean_tags(payload.tags),
        linked_backtest_id=payload.linked_backtest_id,
        linked_notebook_id=nb.id,
        snapshot_metrics_json=snap_metrics,
        upvotes=0,
    )
    session.add(post)
    session.add(
        ActivityEvent(
            id=str(uuid.uuid4()),
            user_id=str(user_id),
            org_id=None,
            action="RESEARCH_PUBLISHED",
            target_type="research_post",
            target_id=post.id,
            metadata_json={"title": post.title, "notebook_id": nb.id},
            created_at=datetime.now(UTC),
        )
    )
    await session.commit()
    await session.refresh(post)
    return {
        "id": post.id,
        "author_id": post.author_id,
        "author_name": post.author_name,
        "title": post.title,
        "summary": post.summary,
        "body": post.body,
        "tags": post.tags_json or [],
        "linked_backtest_id": post.linked_backtest_id,
        "linked_notebook_id": post.linked_notebook_id,
        "snapshot_metrics": post.snapshot_metrics_json or {},
        "charts_included": chart_titles,
        "upvotes": post.upvotes,
        "created_at": post.created_at.isoformat(),
    }
