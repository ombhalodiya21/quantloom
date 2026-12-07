from __future__ import annotations

import secrets
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal, get_args

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import asc, delete, desc, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.dependencies import has_global_admin_role
from ..accounts.models import User
from ..accounts.router import db_session, require_user
from ..backtest.sandbox import collect_strategy_markers
from ..paper.models import PaperStrategyRun
from .models import (
    ActivityEvent,
    BacktestRun,
    OnboardingProgress,
    Organization,
    OrgMember,
    Project,
    ProjectFile,
    ProjectFileVersion,
)

router = APIRouter(tags=["projects-organizations"])
UserId = Annotated[str, Depends(require_user)]
DbSession = Annotated[AsyncSession, Depends(db_session)]
OrgRole = Literal["OWNER", "ADMIN", "QUANT", "VIEWER"]
VisibilityType = Literal["PRIVATE", "UNLISTED_LINK", "PUBLIC"]
MARKET_PRESETS = {"CRYPTO", "INDIA_NSE_NFO", "US_EQUITIES"}
CHECKLIST_STEPS = (
    "create_project",
    "run_backtest",
    "validate_4_gate",
    "deploy_paper_live",
)
CHECKLIST_ALIASES = {
    "create": "create_project",
    "backtest": "run_backtest",
    "deploy": "deploy_paper_live",
}


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)
    folder: str = Field(default="root", max_length=80)
    tags: list[str] = Field(default_factory=list, max_length=20)
    visibility: VisibilityType = "PRIVATE"
    market_preset: Literal["CRYPTO", "INDIA_NSE_NFO", "US_EQUITIES"] = "CRYPTO"
    language: Literal["python"] = "python"
    org_id: str | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("Project name cannot be blank.")
        return clean


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    folder: str | None = Field(default=None, max_length=80)
    tags: list[str] | None = Field(default=None, max_length=20)
    visibility: VisibilityType | None = None
    market_preset: Literal["CRYPTO", "INDIA_NSE_NFO", "US_EQUITIES"] | None = None


class ProjectFileUpdate(BaseModel):
    path: str = Field(min_length=1, max_length=240)
    new_path: str | None = Field(default=None, min_length=1, max_length=240)
    content: str = Field(max_length=200_000)
    commit_note: str = Field(default="Manual save", max_length=255)


class EditorValidateRequest(BaseModel):
    code: str = Field(default="", max_length=200_000)
    path: str = Field(default="strategy.py", max_length=240)


class OnboardingPatch(BaseModel):
    steps: dict[str, bool]


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("Organization name cannot be blank.")
        return clean


class OrganizationPatch(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class MemberAdd(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    role: Literal["ADMIN", "QUANT", "VIEWER"] = "VIEWER"


class MemberPatch(BaseModel):
    role: OrgRole


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _normalize_folder(raw: str | None) -> str:
    clean = (raw or "root").strip().strip("/")
    return clean[:80] if clean else "root"


def _normalize_tags(raw_tags: list[str] | None) -> list[str]:
    seen: list[str] = []
    for item in raw_tags or []:
        tag = str(item).strip().lower()
        if tag and tag not in seen:
            seen.append(tag[:32])
        if len(seen) >= 20:
            break
    return seen


def _log_activity(
    session: AsyncSession,
    *,
    user_id: str,
    org_id: str | None,
    action: str,
    target_type: str,
    target_id: str,
    metadata: dict[str, object] | None = None,
) -> None:
    session.add(
        ActivityEvent(
            id=str(uuid.uuid4()),
            user_id=user_id,
            org_id=org_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            metadata_json=metadata or {},
            created_at=_utc_now(),
        )
    )


async def _record_file_version(
    session: AsyncSession,
    *,
    file_row: ProjectFile,
    author_id: str,
    commit_note: str,
) -> int:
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
            project_id=file_row.project_id,
            version_num=next_ver,
            content=file_row.content,
            commit_note=(commit_note or "Snapshot")[:255],
            author_id=author_id,
            created_at=_utc_now(),
        )
    )
    return next_ver


def _project_view(project: Project) -> dict[str, object]:
    return {
        "id": project.id,
        "org_id": project.org_id,
        "owner_id": project.owner_id,
        "name": project.name,
        "description": project.description,
        "folder": getattr(project, "folder", "root") or "root",
        "tags": list(getattr(project, "tags_json", None) or []),
        "visibility": getattr(project, "visibility", "PRIVATE") or "PRIVATE",
        "share_token": getattr(project, "share_token", None),
        "market_preset": project.market_preset,
        "language": project.language,
        "last_sharpe": project.last_sharpe,
        "last_max_drawdown": project.last_max_drawdown,
        "updated_at": project.updated_at,
    }


async def _org_role(session: AsyncSession, org_id: str, user_id: str) -> str | None:
    return await session.scalar(
        select(OrgMember.role).where(OrgMember.org_id == org_id, OrgMember.user_id == user_id)
    )


async def _require_org_role(
    session: AsyncSession, org_id: str, user_id: str, roles: set[str]
) -> str:
    if await has_global_admin_role(session, user_id):
        return "OWNER"
    role = await _org_role(session, org_id, user_id)
    if role is None:
        raise HTTPException(status_code=404, detail="Organization not found.")
    if role not in roles:
        raise HTTPException(status_code=403, detail="Your organization role cannot do this.")
    return role


async def require_project_role(
    session: AsyncSession, project_id: str, user_id: str, *, write: bool
) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    if await has_global_admin_role(session, user_id):
        return project
    if project.org_id is None:
        if project.owner_id != user_id:
            raise HTTPException(status_code=404, detail="Project not found.")
        return project
    role = await _org_role(session, project.org_id, user_id)
    if role is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    if write and role not in {"OWNER", "ADMIN", "QUANT"}:
        raise HTTPException(status_code=403, detail="Your organization role cannot edit projects.")
    return project


def _clean_project_path(raw_path: str) -> str:
    if "\\" in raw_path or "\x00" in raw_path:
        raise HTTPException(status_code=422, detail="Project file path is invalid.")
    path = PurePosixPath(raw_path.strip())
    if path.is_absolute() or not path.parts or any(part in {".", ".."} for part in path.parts):
        raise HTTPException(status_code=422, detail="Project file path is invalid.")
    clean = str(path)
    if len(clean) > 240:
        raise HTTPException(status_code=422, detail="Project file path is too long.")
    return clean


@router.get("/api/projects")
async def list_projects(
    user_id: UserId,
    session: DbSession,
    q: str | None = Query(default=None, max_length=120),
    sort: Literal["updated", "name", "sharpe"] = Query(default="updated"),
    folder: str | None = Query(default=None, max_length=80),
    tag: str | None = Query(default=None, max_length=40),
    market: str | None = Query(default=None, max_length=32),
):
    stmt = select(Project)
    if not await has_global_admin_role(session, user_id):
        org_ids = select(OrgMember.org_id).where(OrgMember.user_id == user_id)
        stmt = stmt.where(
            (Project.org_id.is_(None) & (Project.owner_id == user_id)) | Project.org_id.in_(org_ids)
        )
    if folder and folder.strip() and folder.strip().lower() != "all":
        stmt = stmt.where(Project.folder == folder.strip())
    if market and market.strip() and market.strip().upper() != "ALL":
        stmt = stmt.where(Project.market_preset == market.strip().upper())
    if q and q.strip():
        needle = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Project.name).like(needle),
                func.lower(Project.description).like(needle),
                func.lower(Project.folder).like(needle),
            )
        )
    if sort == "name":
        stmt = stmt.order_by(asc(func.lower(Project.name)), desc(Project.updated_at))
    elif sort == "sharpe":
        stmt = stmt.order_by(
            desc(func.coalesce(Project.last_sharpe, -999999.0)), desc(Project.updated_at)
        )
    else:
        stmt = stmt.order_by(desc(Project.updated_at))

    rows = list((await session.scalars(stmt)).all())
    if tag and tag.strip():
        clean_tag = tag.strip().lower()
        rows = [
            row
            for row in rows
            if clean_tag in {str(t).lower() for t in (row.tags_json or [])}
        ]
    return [_project_view(row) for row in rows]


@router.post("/api/projects", status_code=201)
async def create_project(payload: ProjectCreate, user_id: UserId, session: DbSession):
    if payload.org_id:
        await _require_org_role(session, payload.org_id, user_id, {"OWNER", "ADMIN", "QUANT"})
    visibility = payload.visibility
    share_token = secrets.token_urlsafe(18) if visibility != "PRIVATE" else None
    project = Project(
        id=str(uuid.uuid4()),
        org_id=payload.org_id,
        owner_id=user_id,
        name=payload.name,
        description=payload.description,
        folder=_normalize_folder(payload.folder),
        tags_json=_normalize_tags(payload.tags),
        visibility=visibility,
        share_token=share_token,
        market_preset=payload.market_preset,
        language=payload.language,
    )
    session.add(project)
    _log_activity(
        session,
        user_id=user_id,
        org_id=project.org_id,
        action="PROJECT_CREATED",
        target_type="project",
        target_id=project.id,
        metadata={"name": project.name, "folder": project.folder},
    )
    await session.commit()
    await session.refresh(project)
    return _project_view(project)


@router.get("/api/projects/{project_id}")
async def get_project(project_id: str, user_id: UserId, session: DbSession):
    return _project_view(await require_project_role(session, project_id, user_id, write=False))


@router.patch("/api/projects/{project_id}")
async def update_project(
    project_id: str, payload: ProjectPatch, user_id: UserId, session: DbSession
):
    project = await require_project_role(session, project_id, user_id, write=True)
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if field == "name" and value is not None:
            value = value.strip()
            if not value:
                raise HTTPException(status_code=422, detail="Project name cannot be blank.")
            project.name = value
        elif field == "folder":
            project.folder = _normalize_folder(value)
        elif field == "tags":
            project.tags_json = _normalize_tags(value)
        elif field == "visibility" and value is not None:
            project.visibility = value
            if value == "PRIVATE":
                project.share_token = None
            elif not project.share_token:
                project.share_token = secrets.token_urlsafe(18)
        else:
            setattr(project, field, value)
    project.updated_at = _utc_now()
    _log_activity(
        session,
        user_id=user_id,
        org_id=project.org_id,
        action="PROJECT_UPDATED",
        target_type="project",
        target_id=project.id,
        metadata={"name": project.name, "fields": sorted(updates.keys())},
    )
    await session.commit()
    await session.refresh(project)
    return _project_view(project)


@router.delete("/api/projects/{project_id}")
async def delete_project(project_id: str, user_id: UserId, session: DbSession):
    project = await require_project_role(session, project_id, user_id, write=True)
    if project.org_id:
        await _require_org_role(session, project.org_id, user_id, {"OWNER", "ADMIN"})
    deleted_name = project.name
    org_id = project.org_id
    await session.execute(
        delete(ProjectFileVersion).where(ProjectFileVersion.project_id == project_id)
    )
    await session.execute(delete(ProjectFile).where(ProjectFile.project_id == project_id))
    await session.execute(
        update(BacktestRun).where(BacktestRun.project_id == project_id).values(project_id=None)
    )
    await session.delete(project)
    _log_activity(
        session,
        user_id=user_id,
        org_id=org_id,
        action="PROJECT_DELETED",
        target_type="project",
        target_id=project_id,
        metadata={"name": deleted_name},
    )
    await session.commit()
    return {"deleted": True}


@router.post("/api/projects/{project_id}/clone", status_code=201)
async def clone_project(project_id: str, user_id: UserId, session: DbSession):
    original = await require_project_role(session, project_id, user_id, write=False)
    clone = Project(
        id=str(uuid.uuid4()),
        org_id=None,
        owner_id=user_id,
        name=f"{original.name} copy",
        description=original.description,
        folder=original.folder,
        tags_json=list(original.tags_json or []),
        visibility="PRIVATE",
        share_token=None,
        market_preset=original.market_preset,
        language=original.language,
    )
    session.add(clone)
    await session.flush()
    files = (
        await session.scalars(select(ProjectFile).where(ProjectFile.project_id == project_id))
    ).all()
    for file in files:
        cloned_file = ProjectFile(
            id=str(uuid.uuid4()), project_id=clone.id, path=file.path, content=file.content
        )
        session.add(cloned_file)
        await session.flush()
        await _record_file_version(
            session,
            file_row=cloned_file,
            author_id=user_id,
            commit_note=f"Cloned from {original.name}",
        )
    _log_activity(
        session,
        user_id=user_id,
        org_id=None,
        action="PROJECT_CLONED",
        target_type="project",
        target_id=clone.id,
        metadata={"name": clone.name, "source_id": original.id},
    )
    await session.commit()
    await session.refresh(clone)
    return _project_view(clone)


@router.get("/api/share/project/{share_token}")
async def get_shared_project(share_token: str, session: DbSession):
    project = await session.scalar(
        select(Project).where(
            Project.share_token == share_token.strip(),
            Project.visibility.in_(("UNLISTED_LINK", "PUBLIC")),
        )
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Shared project not found or private.")
    files = (
        await session.scalars(
            select(ProjectFile)
            .where(ProjectFile.project_id == project.id)
            .order_by(ProjectFile.path)
        )
    ).all()
    return {
        "project": _project_view(project),
        "files": [
            {"id": row.id, "path": row.path, "content": row.content, "updated_at": row.updated_at}
            for row in files
        ],
    }


@router.post("/api/share/project/{share_token}/clone", status_code=201)
async def clone_shared_project(share_token: str, user_id: UserId, session: DbSession):
    original = await session.scalar(
        select(Project).where(
            Project.share_token == share_token.strip(),
            Project.visibility.in_(("UNLISTED_LINK", "PUBLIC")),
        )
    )
    if original is None:
        raise HTTPException(status_code=404, detail="Shared project not found or private.")
    clone = Project(
        id=str(uuid.uuid4()),
        org_id=None,
        owner_id=user_id,
        name=f"{original.name} (Fork)",
        description=original.description,
        folder="forks",
        tags_json=list(original.tags_json or []),
        visibility="PRIVATE",
        share_token=None,
        market_preset=original.market_preset,
        language=original.language,
    )
    session.add(clone)
    await session.flush()
    files = (
        await session.scalars(select(ProjectFile).where(ProjectFile.project_id == original.id))
    ).all()
    for file in files:
        cloned_file = ProjectFile(
            id=str(uuid.uuid4()), project_id=clone.id, path=file.path, content=file.content
        )
        session.add(cloned_file)
        await session.flush()
        await _record_file_version(
            session,
            file_row=cloned_file,
            author_id=user_id,
            commit_note=f"Forked from shared project {original.name}",
        )
    _log_activity(
        session,
        user_id=user_id,
        org_id=None,
        action="PROJECT_FORKED",
        target_type="project",
        target_id=clone.id,
        metadata={"name": clone.name, "source_id": original.id},
    )
    await session.commit()
    await session.refresh(clone)
    return _project_view(clone)


@router.get("/api/projects/{project_id}/files")
async def list_project_files(
    project_id: str,
    user_id: UserId,
    session: DbSession,
    path: str | None = Query(default=None, max_length=240),
):
    await require_project_role(session, project_id, user_id, write=False)
    query = select(ProjectFile).where(ProjectFile.project_id == project_id)
    if path:
        query = query.where(ProjectFile.path == _clean_project_path(path))
    rows = (await session.scalars(query.order_by(ProjectFile.path))).all()
    if path and not rows:
        raise HTTPException(status_code=404, detail="Project file not found.")
    return [
        {"id": row.id, "path": row.path, "content": row.content, "updated_at": row.updated_at}
        for row in rows
    ]


@router.put("/api/projects/{project_id}/files")
async def write_project_file(
    project_id: str, payload: ProjectFileUpdate, user_id: UserId, session: DbSession
):
    project = await require_project_role(session, project_id, user_id, write=True)
    file_path = _clean_project_path(payload.path)
    target_path = _clean_project_path(payload.new_path) if payload.new_path else file_path
    row = await session.scalar(
        select(ProjectFile).where(
            ProjectFile.project_id == project_id, ProjectFile.path == file_path
        )
    )
    now = _utc_now()
    should_snapshot = False
    if row is None:
        if target_path != file_path:
            existing_target = await session.scalar(
                select(ProjectFile).where(
                    ProjectFile.project_id == project_id, ProjectFile.path == target_path
                )
            )
            if existing_target is not None:
                raise HTTPException(status_code=409, detail="Target file path already exists.")
        row = ProjectFile(
            id=str(uuid.uuid4()),
            project_id=project_id,
            path=target_path,
            content=payload.content,
            updated_at=now,
        )
        session.add(row)
        await session.flush()
        should_snapshot = True
    else:
        if target_path != file_path:
            existing_target = await session.scalar(
                select(ProjectFile).where(
                    ProjectFile.project_id == project_id, ProjectFile.path == target_path
                )
            )
            if existing_target is not None:
                raise HTTPException(status_code=409, detail="Target file path already exists.")
            row.path = target_path
            should_snapshot = True
        if row.content != payload.content:
            row.content = payload.content
            should_snapshot = True
        row.updated_at = now

    ver_num: int | None = None
    if should_snapshot:
        ver_num = await _record_file_version(
            session,
            file_row=row,
            author_id=user_id,
            commit_note=payload.commit_note.strip() or "Manual save",
        )
        _log_activity(
            session,
            user_id=user_id,
            org_id=project.org_id,
            action="FILE_SAVED",
            target_type="project_file",
            target_id=row.id,
            metadata={
                "project_id": project_id,
                "project_name": project.name,
                "path": row.path,
                "version_num": ver_num,
            },
        )
    project.updated_at = now
    await session.commit()
    return {
        "id": row.id,
        "path": row.path,
        "content": row.content,
        "updated_at": row.updated_at,
        "version_num": ver_num,
    }


@router.get("/api/projects/{project_id}/files/{file_id}/versions")
async def list_file_versions(
    project_id: str,
    file_id: str,
    user_id: UserId,
    session: DbSession,
):
    await require_project_role(session, project_id, user_id, write=False)
    file_row = await session.scalar(
        select(ProjectFile).where(
            ProjectFile.project_id == project_id, ProjectFile.id == file_id
        )
    )
    if file_row is None:
        raise HTTPException(status_code=404, detail="Project file not found.")
    versions = (
        await session.scalars(
            select(ProjectFileVersion)
            .where(
                ProjectFileVersion.project_id == project_id,
                ProjectFileVersion.file_id == file_id,
            )
            .order_by(desc(ProjectFileVersion.version_num))
            .limit(50)
        )
    ).all()
    return [
        {
            "id": v.id,
            "file_id": v.file_id,
            "project_id": v.project_id,
            "version_num": v.version_num,
            "content": v.content,
            "commit_note": v.commit_note,
            "author_id": v.author_id,
            "created_at": v.created_at,
        }
        for v in versions
    ]


@router.post("/api/projects/{project_id}/files/{file_id}/restore/{version_id}")
async def restore_file_version(
    project_id: str,
    file_id: str,
    version_id: str,
    user_id: UserId,
    session: DbSession,
):
    project = await require_project_role(session, project_id, user_id, write=True)
    file_row = await session.scalar(
        select(ProjectFile).where(
            ProjectFile.project_id == project_id, ProjectFile.id == file_id
        )
    )
    if file_row is None:
        raise HTTPException(status_code=404, detail="Project file not found.")
    version = await session.scalar(
        select(ProjectFileVersion).where(
            ProjectFileVersion.id == version_id,
            ProjectFileVersion.file_id == file_id,
            ProjectFileVersion.project_id == project_id,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="File version not found.")

    now = _utc_now()
    file_row.content = version.content
    file_row.updated_at = now
    project.updated_at = now
    new_ver = await _record_file_version(
        session,
        file_row=file_row,
        author_id=user_id,
        commit_note=f"Restored v{version.version_num}",
    )
    _log_activity(
        session,
        user_id=user_id,
        org_id=project.org_id,
        action="FILE_RESTORED",
        target_type="project_file",
        target_id=file_row.id,
        metadata={
            "project_id": project_id,
            "project_name": project.name,
            "path": file_row.path,
            "restored_from": version.version_num,
            "version_num": new_ver,
        },
    )
    await session.commit()
    return {
        "id": file_row.id,
        "path": file_row.path,
        "content": file_row.content,
        "updated_at": file_row.updated_at,
        "version_num": new_ver,
        "restored_from": version.version_num,
    }


@router.delete("/api/projects/{project_id}/files")
async def delete_project_file(
    project_id: str,
    user_id: UserId,
    session: DbSession,
    path: str = Query(min_length=1, max_length=240),
):
    await require_project_role(session, project_id, user_id, write=True)
    row = await session.scalar(
        select(ProjectFile).where(
            ProjectFile.project_id == project_id,
            ProjectFile.path == _clean_project_path(path),
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Project file not found.")
    await session.execute(
        delete(ProjectFileVersion).where(ProjectFileVersion.file_id == row.id)
    )
    await session.delete(row)
    await session.commit()
    return {"deleted": True}


@router.get("/api/onboarding/checklist")
async def get_checklist(user_id: UserId, session: DbSession):
    progress = await session.get(OnboardingProgress, user_id)
    steps = progress.steps if progress else {step: False for step in CHECKLIST_STEPS}
    return {"steps": {step: bool(steps.get(step, False)) for step in CHECKLIST_STEPS}}


@router.patch("/api/onboarding/checklist")
async def update_checklist(payload: OnboardingPatch, user_id: UserId, session: DbSession):
    normalized_steps: dict[str, bool] = {}
    for key, val in payload.steps.items():
        canonical = CHECKLIST_ALIASES.get(key, key)
        if canonical not in CHECKLIST_STEPS:
            raise HTTPException(status_code=422, detail="Unknown onboarding checklist step.")
        normalized_steps[canonical] = bool(val)
    progress = await session.get(OnboardingProgress, user_id)
    if progress is None:
        progress = OnboardingProgress(
            user_id=user_id, steps={step: False for step in CHECKLIST_STEPS}
        )
        session.add(progress)
    progress.steps = {
        **{step: False for step in CHECKLIST_STEPS},
        **progress.steps,
        **normalized_steps,
    }
    progress.updated_at = _utc_now()
    await session.commit()
    return {"steps": progress.steps}


@router.get("/api/orgs")
async def list_organizations(user_id: UserId, session: DbSession):
    if await has_global_admin_role(session, user_id):
        admin_orgs = (await session.scalars(select(Organization).order_by(Organization.name))).all()
        return [{"id": org.id, "name": org.name, "role": "GLOBAL_ADMIN"} for org in admin_orgs]
    member_rows = (
        await session.execute(
            select(Organization, OrgMember.role)
            .join(OrgMember, OrgMember.org_id == Organization.id)
            .where(OrgMember.user_id == user_id)
            .order_by(Organization.name)
        )
    ).all()
    return [{"id": org.id, "name": org.name, "role": role} for org, role in member_rows]


@router.post("/api/orgs", status_code=201)
async def create_organization(payload: OrganizationCreate, user_id: UserId, session: DbSession):
    org = Organization(id=str(uuid.uuid4()), name=payload.name, created_by=user_id)
    session.add(org)
    session.add(OrgMember(org_id=org.id, user_id=user_id, role="OWNER"))
    await session.commit()
    return {"id": org.id, "name": org.name, "role": "OWNER"}


@router.get("/api/orgs/{org_id}")
async def get_organization(org_id: str, user_id: UserId, session: DbSession):
    role = await _require_org_role(session, org_id, user_id, set(get_args(OrgRole)))
    org = await session.get(Organization, org_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Organization not found.")
    return {"id": org.id, "name": org.name, "role": role}


@router.patch("/api/orgs/{org_id}")
async def update_organization(
    org_id: str, payload: OrganizationPatch, user_id: UserId, session: DbSession
):
    await _require_org_role(session, org_id, user_id, {"OWNER", "ADMIN"})
    org = await session.get(Organization, org_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Organization not found.")
    org.name = payload.name.strip()
    if not org.name:
        raise HTTPException(status_code=422, detail="Organization name cannot be blank.")
    org.updated_at = _utc_now()
    await session.commit()
    return {"id": org.id, "name": org.name}


@router.delete("/api/orgs/{org_id}")
async def delete_organization(org_id: str, user_id: UserId, session: DbSession):
    await _require_org_role(session, org_id, user_id, {"OWNER"})
    org = await session.get(Organization, org_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Organization not found.")
    org_name = org.name
    await session.execute(update(Project).where(Project.org_id == org_id).values(org_id=None))
    await session.execute(delete(OrgMember).where(OrgMember.org_id == org_id))
    await session.delete(org)
    _log_activity(
        session,
        user_id=user_id,
        org_id=None,
        action="ORG_DELETED",
        target_type="organization",
        target_id=org_id,
        metadata={"name": org_name},
    )
    await session.commit()
    return {"deleted": True}


@router.get("/api/activity/recent")
async def recent_activity(
    user_id: UserId,
    session: DbSession,
    limit: int = Query(default=30, ge=1, le=100),
):
    stmt = select(ActivityEvent).order_by(desc(ActivityEvent.created_at)).limit(limit)
    if not await has_global_admin_role(session, user_id):
        org_ids = select(OrgMember.org_id).where(OrgMember.user_id == user_id)
        stmt = (
            select(ActivityEvent)
            .where(
                (ActivityEvent.user_id == user_id) | ActivityEvent.org_id.in_(org_ids)
            )
            .order_by(desc(ActivityEvent.created_at))
            .limit(limit)
        )
    rows = (await session.scalars(stmt)).all()
    return [
        {
            "id": row.id,
            "user_id": row.user_id,
            "org_id": row.org_id,
            "action": row.action,
            "target_type": row.target_type,
            "target_id": row.target_id,
            "metadata": dict(row.metadata_json or {}),
            "created_at": row.created_at,
        }
        for row in rows
    ]


@router.post("/api/editor/validate")
async def validate_editor_code(payload: EditorValidateRequest, _user_id: UserId):
    markers = collect_strategy_markers(payload.code, payload.path)
    has_errors = any(m["severity"] == "error" for m in markers)
    return {"valid": not has_errors, "markers": markers}


@router.get("/api/orgs/{org_id}/members")
async def list_members(org_id: str, user_id: UserId, session: DbSession):
    await _require_org_role(session, org_id, user_id, set(get_args(OrgRole)))
    rows = (
        await session.execute(
            select(User.id, User.email, User.full_name, OrgMember.role, OrgMember.joined_at)
            .join(OrgMember, OrgMember.user_id == User.id)
            .where(OrgMember.org_id == org_id)
            .order_by(OrgMember.joined_at)
        )
    ).all()
    return [
        {"user_id": uid, "email": email, "full_name": name, "role": role, "joined_at": joined}
        for uid, email, name, role, joined in rows
    ]


@router.post("/api/orgs/{org_id}/members", status_code=201)
async def add_member(org_id: str, payload: MemberAdd, user_id: UserId, session: DbSession):
    actor_role = await _require_org_role(session, org_id, user_id, {"OWNER", "ADMIN"})
    if actor_role == "ADMIN" and payload.role == "ADMIN":
        raise HTTPException(status_code=403, detail="Only an owner can grant admin access.")
    target = await session.scalar(select(User).where(User.email == payload.email.lower().strip()))
    if target is None or not target.email_verified:
        raise HTTPException(status_code=404, detail="A verified QuantLoom account was not found.")
    existing = await session.get(OrgMember, (org_id, target.id))
    if existing is not None:
        raise HTTPException(status_code=409, detail="User is already an organization member.")
    member = OrgMember(org_id=org_id, user_id=target.id, role=payload.role)
    session.add(member)
    await session.commit()
    return {
        "user_id": target.id,
        "email": target.email,
        "full_name": target.full_name,
        "role": member.role,
    }


@router.patch("/api/orgs/{org_id}/members/{member_user_id}")
async def update_member(
    org_id: str,
    member_user_id: str,
    payload: MemberPatch,
    user_id: UserId,
    session: DbSession,
):
    actor_role = await _require_org_role(session, org_id, user_id, {"OWNER", "ADMIN"})
    member = await session.get(OrgMember, (org_id, member_user_id))
    if member is None:
        raise HTTPException(status_code=404, detail="Organization member not found.")
    if member.role == "OWNER" or payload.role == "OWNER":
        raise HTTPException(status_code=403, detail="Owner role cannot be changed here.")
    if actor_role == "ADMIN" and member.role == "ADMIN":
        raise HTTPException(status_code=403, detail="Only an owner can change an admin role.")
    if actor_role == "ADMIN" and payload.role == "ADMIN":
        raise HTTPException(status_code=403, detail="Only an owner can grant admin access.")
    member.role = payload.role
    await session.commit()
    return {"user_id": member_user_id, "role": member.role}


@router.delete("/api/orgs/{org_id}/members/{member_user_id}")
async def remove_member(org_id: str, member_user_id: str, user_id: UserId, session: DbSession):
    actor_role = await _require_org_role(session, org_id, user_id, {"OWNER", "ADMIN"})
    member = await session.get(OrgMember, (org_id, member_user_id))
    if member is None:
        raise HTTPException(status_code=404, detail="Organization member not found.")
    if member.role == "OWNER":
        raise HTTPException(status_code=403, detail="The organization owner cannot be removed.")
    if actor_role == "ADMIN" and member.role == "ADMIN":
        raise HTTPException(status_code=403, detail="Only an owner can remove an admin.")
    await session.delete(member)
    await session.commit()
    return {"removed": True}


@router.get("/api/resources/usage")
async def resource_usage(request: Request, user_id: UserId, session: DbSession):
    org_ids = select(OrgMember.org_id).where(OrgMember.user_id == user_id)
    project_count = await session.scalar(
        select(func.count(Project.id)).where(
            (Project.org_id.is_(None) & (Project.owner_id == user_id)) | Project.org_id.in_(org_ids)
        )
    )
    backtest_count = await session.scalar(
        select(func.count(BacktestRun.id)).where(BacktestRun.user_id == user_id)
    )
    paper_workers = await session.scalar(
        select(func.count(PaperStrategyRun.id)).where(PaperStrategyRun.status == "RUNNING")
    )
    live_workers = sum(
        1 for run in request.app.state.live_strategy_runs.values() if run.status == "RUNNING"
    )
    db_url = request.app.state.paper_db_engine.url
    db_bytes: int | None = None
    if db_url.get_backend_name() == "sqlite" and db_url.database not in {None, ":memory:"}:
        db_path = Path(db_url.database or "").resolve()
        if db_path.exists():
            db_bytes = db_path.stat().st_size
            for sidecar in (Path(f"{db_path}-wal"), Path(f"{db_path}-shm")):
                if sidecar.exists():
                    db_bytes += sidecar.stat().st_size
    candle_cache = request.app.state.market_registry._candle_cache
    cache_bytes = sys.getsizeof(candle_cache) + sum(
        sys.getsizeof(key) + sys.getsizeof(value) + sys.getsizeof(value[1])
        for key, value in candle_cache.items()
    )
    return {
        "projects": int(project_count or 0),
        "backtest_runs": int(backtest_count or 0),
        "active_workers": int(paper_workers or 0) + live_workers,
        "database_storage_bytes": db_bytes,
        "cache_entries": len(candle_cache),
        "cache_storage_bytes_estimate": cache_bytes,
        "database_dialect": db_url.get_backend_name(),
    }


@router.post("/api/resources/cache/cleanup")
async def cleanup_expired_cache(request: Request, _user_id: UserId):
    cache = request.app.state.market_registry._candle_cache
    before = len(cache)
    now = time.monotonic()
    expired = [key for key, (expires_at, _bars) in cache.items() if expires_at <= now]
    freed = sum(sys.getsizeof(key) + sys.getsizeof(cache[key]) for key in expired)
    for key in expired:
        cache.pop(key, None)
    return {"removed_entries": before - len(cache), "estimated_bytes_freed": freed}
