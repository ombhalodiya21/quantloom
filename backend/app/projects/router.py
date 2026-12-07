from __future__ import annotations

import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal, get_args

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.dependencies import has_global_admin_role
from ..accounts.models import User
from ..accounts.router import db_session, require_user
from ..paper.models import PaperStrategyRun
from .models import (
    BacktestRun,
    OnboardingProgress,
    Organization,
    OrgMember,
    Project,
    ProjectFile,
)

router = APIRouter(tags=["projects-organizations"])
UserId = Annotated[str, Depends(require_user)]
DbSession = Annotated[AsyncSession, Depends(db_session)]
OrgRole = Literal["OWNER", "ADMIN", "QUANT", "VIEWER"]
MARKET_PRESETS = {"CRYPTO", "INDIA_NSE_NFO", "US_EQUITIES"}
CHECKLIST_STEPS = (
    "create_project",
    "run_backtest",
    "validate_4_gate",
    "deploy_paper_live",
)


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)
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
    market_preset: Literal["CRYPTO", "INDIA_NSE_NFO", "US_EQUITIES"] | None = None


class ProjectFileUpdate(BaseModel):
    path: str = Field(min_length=1, max_length=240)
    content: str = Field(max_length=200_000)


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


def _project_view(project: Project) -> dict[str, object]:
    return {
        "id": project.id,
        "org_id": project.org_id,
        "owner_id": project.owner_id,
        "name": project.name,
        "description": project.description,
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
async def list_projects(user_id: UserId, session: DbSession):
    if await has_global_admin_role(session, user_id):
        rows = (await session.scalars(select(Project).order_by(Project.updated_at.desc()))).all()
        return [_project_view(row) for row in rows]
    org_ids = select(OrgMember.org_id).where(OrgMember.user_id == user_id)
    rows = (
        await session.scalars(
            select(Project)
            .where(
                (Project.org_id.is_(None) & (Project.owner_id == user_id))
                | Project.org_id.in_(org_ids)
            )
            .order_by(Project.updated_at.desc())
        )
    ).all()
    return [_project_view(row) for row in rows]


@router.post("/api/projects", status_code=201)
async def create_project(payload: ProjectCreate, user_id: UserId, session: DbSession):
    if payload.org_id:
        await _require_org_role(session, payload.org_id, user_id, {"OWNER", "ADMIN", "QUANT"})
    project = Project(
        id=str(uuid.uuid4()),
        org_id=payload.org_id,
        owner_id=user_id,
        name=payload.name,
        description=payload.description,
        market_preset=payload.market_preset,
        language=payload.language,
    )
    session.add(project)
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
    for field, value in payload.model_dump(exclude_unset=True).items():
        if field == "name" and value is not None:
            value = value.strip()
            if not value:
                raise HTTPException(status_code=422, detail="Project name cannot be blank.")
        setattr(project, field, value)
    project.updated_at = _utc_now()
    await session.commit()
    await session.refresh(project)
    return _project_view(project)


@router.delete("/api/projects/{project_id}")
async def delete_project(project_id: str, user_id: UserId, session: DbSession):
    project = await require_project_role(session, project_id, user_id, write=True)
    if project.org_id:
        await _require_org_role(session, project.org_id, user_id, {"OWNER", "ADMIN"})
    await session.execute(delete(ProjectFile).where(ProjectFile.project_id == project_id))
    await session.execute(
        update(BacktestRun).where(BacktestRun.project_id == project_id).values(project_id=None)
    )
    await session.delete(project)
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
        market_preset=original.market_preset,
        language=original.language,
    )
    session.add(clone)
    files = (
        await session.scalars(select(ProjectFile).where(ProjectFile.project_id == project_id))
    ).all()
    for file in files:
        session.add(
            ProjectFile(
                id=str(uuid.uuid4()), project_id=clone.id, path=file.path, content=file.content
            )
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
        {"path": row.path, "content": row.content, "updated_at": row.updated_at} for row in rows
    ]


@router.put("/api/projects/{project_id}/files")
async def write_project_file(
    project_id: str, payload: ProjectFileUpdate, user_id: UserId, session: DbSession
):
    await require_project_role(session, project_id, user_id, write=True)
    file_path = _clean_project_path(payload.path)
    row = await session.scalar(
        select(ProjectFile).where(
            ProjectFile.project_id == project_id, ProjectFile.path == file_path
        )
    )
    if row is None:
        row = ProjectFile(
            id=str(uuid.uuid4()), project_id=project_id, path=file_path, content=payload.content
        )
        session.add(row)
    else:
        row.content = payload.content
        row.updated_at = _utc_now()
    project = await session.get(Project, project_id)
    if project is not None:
        project.updated_at = _utc_now()
    await session.commit()
    return {"path": row.path, "content": row.content, "updated_at": row.updated_at}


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
    if set(payload.steps) - set(CHECKLIST_STEPS):
        raise HTTPException(status_code=422, detail="Unknown onboarding checklist step.")
    progress = await session.get(OnboardingProgress, user_id)
    if progress is None:
        progress = OnboardingProgress(
            user_id=user_id, steps={step: False for step in CHECKLIST_STEPS}
        )
        session.add(progress)
    progress.steps = {**{step: False for step in CHECKLIST_STEPS}, **payload.steps}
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
