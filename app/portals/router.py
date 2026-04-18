"""HTMX + Jinja2 dual-portal router.

User portal  (/app/*):   register, login, dashboard (upload + history),
                         transcript detail with segments, audit log view.
Admin portal (/admin/*): login / home (unchanged).
"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    PasswordPolicyError,
    clear_failed_login,
    create_access_token,
    decode_token,
    hash_password,
    is_locked,
    register_failed_login,
    validate_password_policy,
    verify_password,
)
from app.db.models import (
    AudioFile,
    AudioStatus,
    AuditLog,
    Project,
    Segment,
    User,
    UserRole,
)
from app.db.session import get_session
from app.services.audit import record_event
from app.services.storage import upload_audio_blob
from app.services.upload_validation import UploadValidationError, validate_audio_upload

SessionDep = Annotated[AsyncSession, Depends(get_session)]
EmailForm = Annotated[str, Form(...)]
PasswordForm = Annotated[str, Form(...)]

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))

portal_router = APIRouter()

_DEFAULT_PROJECT_NAME = "My transcripts"


# ---------- helpers ---------------------------------------------------------

async def _current_user(request: Request, session: AsyncSession) -> Optional[User]:
    token = request.cookies.get("its_user")
    if not token:
        return None
    try:
        payload = decode_token(token, "user")
        user_id = uuid.UUID(payload.sub)
    except (ValueError, Exception):  # noqa: BLE001 - invalid cookie == anonymous
        return None
    return (
        await session.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()


async def _default_project(session: AsyncSession, user: User) -> Project:
    q = select(Project).where(Project.owner_id == user.id).order_by(Project.created_at).limit(1)
    proj = (await session.execute(q)).scalar_one_or_none()
    if proj is not None:
        return proj
    proj = Project(owner_id=user.id, name=_DEFAULT_PROJECT_NAME, language="th-TH")
    session.add(proj)
    await session.commit()
    await session.refresh(proj)
    return proj


def _set_user_cookie(resp, user: User) -> None:
    token = create_access_token(str(user.id), "user")
    resp.set_cookie(
        "its_user", token,
        httponly=True, samesite="lax", secure=settings.cookie_secure,
        path="/", max_age=settings.access_ttl_min * 60,
    )


# ---------- User portal: auth -----------------------------------------------

@portal_router.get("/app/register", response_class=HTMLResponse)
async def user_register_form(request: Request):
    return templates.TemplateResponse(request, "user_register.html", {"error": None})


@portal_router.post("/app/register")
async def user_register_submit(
    request: Request,
    session: SessionDep,
    email: EmailForm,
    password: PasswordForm,
    password2: PasswordForm,
    consent_pdpa: Annotated[Optional[str], Form()] = None,
):
    def _err(msg: str, code: int = 400):
        return templates.TemplateResponse(
            request, "user_register.html",
            {"error": msg, "email": email}, status_code=code,
        )

    if password != password2:
        return _err("Passwords do not match.")
    try:
        validate_password_policy(password)
    except PasswordPolicyError as exc:
        return _err(str(exc))
    if not consent_pdpa:
        return _err("You must accept the PDPA notice to register.")

    exists = (
        await session.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()
    if exists:
        return _err("That email is already registered.", code=409)

    user = User(
        email=email,
        password_hash=hash_password(password),
        salt="",
        role=UserRole.user,
        consent_pdpa=True,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)

    await record_event(session, user.id, "user.register", "user", str(user.id), request=request)
    await session.commit()

    resp = RedirectResponse("/app", status_code=303)
    _set_user_cookie(resp, user)
    return resp


@portal_router.get("/app", response_class=HTMLResponse)
async def user_home(request: Request, session: SessionDep):
    user = await _current_user(request, session)
    if user is None:
        return RedirectResponse("/app/login", status_code=303)

    project = await _default_project(session, user)

    rows = (await session.execute(
        select(AudioFile)
        .where(AudioFile.project_id == project.id, AudioFile.deleted_at.is_(None))
        .order_by(desc(AudioFile.created_at))
        .limit(25)
    )).scalars().all()

    total = (await session.execute(
        select(func.count(AudioFile.id)).where(
            AudioFile.project_id == project.id, AudioFile.deleted_at.is_(None),
        )
    )).scalar_one()

    return templates.TemplateResponse(request, "user_home.html", {
        "user": user,
        "project": project,
        "audios": rows,
        "total_count": total,
    })


@portal_router.get("/app/login", response_class=HTMLResponse)
async def user_login_form(request: Request):
    return templates.TemplateResponse(request, "user_login.html", {"error": None})


@portal_router.post("/app/login")
async def user_login_submit(
    request: Request,
    session: SessionDep,
    email: EmailForm,
    password: PasswordForm,
):
    user = (
        await session.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()

    if user is not None and is_locked(user):
        return templates.TemplateResponse(
            request, "user_login.html",
            {"error": "Account temporarily locked. Try again in a few minutes."},
            status_code=423,
        )

    if not user or not verify_password(password, user.password_hash):
        if user is not None:
            await register_failed_login(session, user)
        await record_event(session, user.id if user else None, "user.login.failed", "user",
                           target_id=email, request=request)
        await session.commit()
        return templates.TemplateResponse(
            request, "user_login.html", {"error": "Invalid credentials"}, status_code=401,
        )

    await clear_failed_login(session, user)
    await record_event(session, user.id, "user.login", "user", str(user.id), request=request)
    await session.commit()

    resp = RedirectResponse("/app", status_code=303)
    _set_user_cookie(resp, user)
    return resp


@portal_router.post("/app/logout")
async def user_logout(request: Request, session: SessionDep):
    user = await _current_user(request, session)
    if user is not None:
        await record_event(session, user.id, "user.logout", "user", str(user.id), request=request)
        await session.commit()
    resp = RedirectResponse("/app/login", status_code=303)
    resp.delete_cookie("its_user", path="/")
    return resp


# ---------- User portal: transcript workflow --------------------------------

@portal_router.post("/app/upload")
async def user_upload(
    request: Request,
    session: SessionDep,
    file: Annotated[UploadFile, File(...)],
    language: Annotated[str, Form()] = "th-TH",
):
    user = await _current_user(request, session)
    if user is None:
        return RedirectResponse("/app/login", status_code=303)

    project = await _default_project(session, user)
    try:
        validated = await validate_audio_upload(
            file, max_bytes=settings.upload_max_size_mb * 1024 * 1024,
        )
    except UploadValidationError as exc:
        return templates.TemplateResponse(
            request, "user_home.html",
            {
                "user": user, "project": project, "audios": [], "total_count": 0,
                "error": f"Upload rejected: {exc}",
            },
            status_code=400,
        )

    blob_url = await upload_audio_blob(file)
    audio = AudioFile(
        project_id=project.id,
        blob_url=blob_url,
        status=AudioStatus.queued,
        original_filename=(file.filename or "")[:512] or None,
        content_type=validated.content_type,
        size_bytes=getattr(file, "size", None),
    )
    session.add(audio)
    await session.commit()
    await session.refresh(audio)

    await record_event(
        session, user.id, "audio.upload", "audio_file", str(audio.id),
        payload={"filename": file.filename, "language": language},
        request=request,
    )
    await session.commit()

    # Kick off pipeline (late import to avoid worker cycles at API boot).
    try:
        from app.workers.celery_app import celery_app  # noqa: PLC0415
        celery_app.send_task(
            "pipeline.run",
            kwargs={"audio_id": str(audio.id), "language": language},
            queue="cpu",
        )
    except Exception:  # noqa: BLE001 - broker outages shouldn't break uploads
        pass

    return RedirectResponse(f"/app/transcripts/{audio.id}", status_code=303)


@portal_router.get("/app/transcripts/{audio_id}", response_class=HTMLResponse)
async def transcript_detail(request: Request, session: SessionDep, audio_id: uuid.UUID):
    user = await _current_user(request, session)
    if user is None:
        return RedirectResponse("/app/login", status_code=303)

    q = (
        select(AudioFile)
        .join(Project, Project.id == AudioFile.project_id)
        .where(AudioFile.id == audio_id, Project.owner_id == user.id)
    )
    audio = (await session.execute(q)).scalar_one_or_none()
    if audio is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transcript not found")

    segments = (await session.execute(
        select(Segment).where(Segment.audio_id == audio.id).order_by(Segment.start_ms)
    )).scalars().all()

    return templates.TemplateResponse(request, "transcript_detail.html", {
        "user": user,
        "audio": audio,
        "segments": segments,
    })


@portal_router.get("/app/history", response_class=HTMLResponse)
async def user_history(request: Request, session: SessionDep):
    user = await _current_user(request, session)
    if user is None:
        return RedirectResponse("/app/login", status_code=303)

    events = (await session.execute(
        select(AuditLog)
        .where(AuditLog.user_id == user.id)
        .order_by(desc(AuditLog.created_at))
        .limit(100)
    )).scalars().all()

    return templates.TemplateResponse(request, "user_history.html", {
        "user": user,
        "events": events,
    })


# ---------- Admin portal ----------------------------------------------------

@portal_router.get("/admin", response_class=HTMLResponse)
async def admin_home(request: Request):
    if not request.cookies.get("its_admin"):
        return RedirectResponse("/admin/login", status_code=303)
    return templates.TemplateResponse(request, "admin_home.html")


@portal_router.get("/admin/login", response_class=HTMLResponse)
async def admin_login_form(request: Request):
    return templates.TemplateResponse(request, "admin_login.html", {"error": None})


@portal_router.post("/admin/login")
async def admin_login_submit(
    request: Request,
    session: SessionDep,
    email: EmailForm,
    password: PasswordForm,
):
    user = (
        await session.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()

    if user is not None and is_locked(user):
        return templates.TemplateResponse(
            request, "admin_login.html",
            {"error": "Account temporarily locked. Try again in a few minutes."},
            status_code=423,
        )

    if not user or not verify_password(password, user.password_hash) or user.role != UserRole.admin:
        if user is not None:
            await register_failed_login(session, user)
        await record_event(session, user.id if user else None, "admin.login.failed", "user",
                           target_id=email, request=request)
        await session.commit()
        return templates.TemplateResponse(
            request, "admin_login.html", {"error": "Invalid credentials"}, status_code=401,
        )

    await clear_failed_login(session, user)
    await record_event(session, user.id, "admin.login", "user", str(user.id), request=request)
    await session.commit()

    token = create_access_token(str(user.id), "admin")
    resp = RedirectResponse("/admin", status_code=303)
    resp.set_cookie(
        "its_admin", token,
        httponly=True, samesite="lax", secure=settings.cookie_secure,
        path="/", max_age=settings.access_ttl_min * 60,
    )
    return resp


@portal_router.post("/admin/logout")
async def admin_logout():
    resp = RedirectResponse("/admin/login", status_code=303)
    resp.delete_cookie("its_admin", path="/")
    return resp
