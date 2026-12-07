"""Local CLI synchronization routes (`ql projects`, `ql pull`, `ql push`, `ql watch`)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.router import db_session
from ..backtest.sandbox import StrategyValidationError, validate_strategy_ast
from ..security import require_api_auth
from .models import ActivityEvent, Project, ProjectFile, ProjectFileVersion

router = APIRouter(prefix="/api/v1/cli", tags=["cli"], dependencies=[Depends(require_api_auth)])
DbSession = Annotated[AsyncSession, Depends(db_session)]


class CliFilePayload(BaseModel):
    path: str = Field(min_length=1, max_length=240)
    content: str = Field(max_length=200_000)


class CliPushRequest(BaseModel):
    project_id: str | None = None
    name: str = Field(default="QuantLoom Strategy", min_length=1, max_length=120)
    filename: str = Field(default="strategy.py", min_length=1, max_length=240)
    code: str = Field(default="", max_length=200_000)
    files: list[CliFilePayload] | None = None
    commit_note: str = Field(default="CLI push snapshot", max_length=255)
    symbol: str = Field(default="BTCUSDT", max_length=32)
    timeframe: str = Field(default="1h", max_length=12)
    market_preset: str = Field(default="CRYPTO", max_length=24)


def _fallback_owner(request: Request) -> str:
    uid = getattr(request.state, "user_id", None)
    return str(uid) if uid else "local-cli-operator"


def _clean_rel_path(raw: str) -> str:
    clean = raw.strip().replace("\\", "/")
    path = PurePosixPath(clean)
    if path.is_absolute() or not path.parts or any(part in {".", ".."} for part in path.parts):
        raise HTTPException(status_code=422, detail=f"Invalid project file path: '{raw}'")
    return str(path)


@router.get("/projects")
async def list_cli_projects(request: Request, session: DbSession) -> list[dict[str, Any]]:
    uid = getattr(request.state, "user_id", None)
    stmt = select(Project).order_by(desc(Project.updated_at)).limit(50)
    if uid:
        stmt = (
            select(Project)
            .where(Project.owner_id == str(uid))
            .order_by(desc(Project.updated_at))
            .limit(50)
        )
    rows = (await session.scalars(stmt)).all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "folder": p.folder,
            "tags": list(p.tags_json or []),
            "visibility": p.visibility,
            "market_preset": p.market_preset,
            "language": p.language,
            "last_sharpe": p.last_sharpe,
            "updated_at": p.updated_at.isoformat(),
        }
        for p in rows
    ]


@router.get("/projects/{project_id}/pull")
async def pull_cli_project(
    project_id: str,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    project = await session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    uid = getattr(request.state, "user_id", None)
    if uid and project.owner_id not in {str(uid), "local-cli-operator"}:
        raise HTTPException(status_code=403, detail="You do not own this project.")

    files = (
        await session.scalars(
            select(ProjectFile)
            .where(ProjectFile.project_id == project.id)
            .order_by(ProjectFile.path)
        )
    ).all()
    primary = (
        next((f for f in files if f.path == "strategy.py"), None)
        or next((f for f in files if f.path.endswith(".py") and "(Strategy)" in f.content), None)
        or next((f for f in files if f.path.endswith(".py")), None)
    )
    return {
        "project_id": project.id,
        "name": project.name,
        "folder": project.folder,
        "tags": list(project.tags_json or []),
        "visibility": project.visibility,
        "market_preset": project.market_preset,
        "language": project.language,
        "filename": primary.path if primary else "strategy.py",
        "code": primary.content if primary else "",
        "files": [{"id": f.id, "path": f.path, "content": f.content} for f in files],
        "updated_at": project.updated_at.isoformat(),
    }


@router.post("/projects/push")
async def push_cli_project(
    payload: CliPushRequest,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    file_items: list[CliFilePayload] = (
        payload.files
        if payload.files
        else [CliFilePayload(path=payload.filename, content=payload.code)]
    )
    if not file_items:
        raise HTTPException(status_code=422, detail="Provide at least one file to push.")

    validated_files: list[tuple[str, str]] = []
    for item in file_items:
        rel_path = _clean_rel_path(item.path)
        if rel_path.endswith(".py"):
            try:
                compile(item.content, rel_path, "exec")
                validate_strategy_ast(item.content)
            except (SyntaxError, StrategyValidationError) as exc:
                raise HTTPException(
                    status_code=400, detail=f"Validation failed in {rel_path}: {exc}"
                ) from exc
        validated_files.append((rel_path, item.content))

    owner_id = _fallback_owner(request)
    project: Project | None = None
    if payload.project_id:
        project = await session.get(Project, payload.project_id)
    if project is None:
        project = await session.scalar(
            select(Project).where(Project.name == payload.name, Project.owner_id == owner_id)
        )

    now = datetime.now(UTC)
    created = False
    if project is None:
        created = True
        project = Project(
            id=payload.project_id or str(uuid.uuid4()),
            owner_id=owner_id,
            name=payload.name.strip(),
            description=f"Synced from quantloom-cli ({payload.symbol} {payload.timeframe})",
            market_preset=payload.market_preset,
            language="python",
            created_at=now,
            updated_at=now,
        )
        session.add(project)
    else:
        project.updated_at = now

    pushed_paths: list[str] = []
    version_nums: dict[str, int] = {}
    any_changed = False
    total_bytes = 0
    note = payload.commit_note.strip() or "CLI push snapshot"

    for rel_path, content in validated_files:
        total_bytes += len(content.encode("utf-8"))
        file_row = await session.scalar(
            select(ProjectFile).where(
                ProjectFile.project_id == project.id,
                ProjectFile.path == rel_path,
            )
        )
        prev_content = file_row.content if file_row is not None else ""
        if file_row is None:
            file_row = ProjectFile(
                id=str(uuid.uuid4()),
                project_id=project.id,
                path=rel_path,
                content=content,
                updated_at=now,
            )
            session.add(file_row)
            await session.flush()
            changed = True
        else:
            changed = prev_content != content
            file_row.content = content
            file_row.updated_at = now

        any_changed = any_changed or changed
        max_ver = await session.scalar(
            select(func.coalesce(func.max(ProjectFileVersion.version_num), 0)).where(
                ProjectFileVersion.file_id == file_row.id
            )
        )
        next_ver = int(max_ver or 0) + 1
        session.add(
            ProjectFileVersion(
                id=str(uuid.uuid4()),
                file_id=file_row.id,
                project_id=project.id,
                version_num=next_ver,
                content=content,
                commit_note=note,
                author_id=owner_id,
                created_at=now,
            )
        )
        pushed_paths.append(rel_path)
        version_nums[rel_path] = next_ver

    session.add(
        ActivityEvent(
            id=str(uuid.uuid4()),
            user_id=owner_id,
            org_id=project.org_id,
            action="CLI_PUSH",
            target_type="project",
            target_id=project.id,
            metadata_json={
                "project_name": project.name,
                "files": pushed_paths,
                "commit_note": note,
            },
            created_at=now,
        )
    )
    await session.commit()
    return {
        "project_id": project.id,
        "name": project.name,
        "filename": pushed_paths[0],
        "files_pushed": pushed_paths,
        "version_nums": version_nums,
        "created": created,
        "changed": any_changed,
        "bytes": total_bytes,
        "commit_note": note,
        "updated_at": now.isoformat(),
    }
