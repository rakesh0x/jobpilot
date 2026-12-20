from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import log_audit
from app.auth.deps import SESSION_TTL_DAYS, client_ip, get_current_user
from app.core.config import settings
from app.core.db import get_session
from app.core.rate_limit import auth_rate_limiter
from app.core.security import hash_password, hash_token, new_session_token, verify_password
from app.core.time import utcnow
from app.models import CandidateProfile, Session, User, UserSettings
from app.schemas.auth import LoginIn, RegisterIn, TokenOut, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


async def _create_session(session: AsyncSession, user: User) -> tuple[str, object]:
    token = new_session_token()
    expires_at = utcnow() + timedelta(days=SESSION_TTL_DAYS)
    session.add(Session(user_id=user.id, token_hash=hash_token(token), expires_at=expires_at))
    return token, expires_at


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterIn, request: Request, session: AsyncSession = Depends(get_session)):
    email = payload.email.strip().lower()
    ip = client_ip(request)
    auth_rate_limiter.check(f"register:ip:{ip}", limit=20, window_seconds=60)
    auth_rate_limiter.check(f"register:email:{email}", limit=5, window_seconds=300)
    existing = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    is_admin = email in settings.admin_emails
    user = User(email=email, password_hash=hash_password(payload.password), is_admin=is_admin)
    session.add(user)
    await session.flush()
    session.add(CandidateProfile(user_id=user.id, email=email))
    session.add(UserSettings(user_id=user.id))
    token, expires_at = await _create_session(session, user)
    await log_audit(session, "register", user_id=user.id, target=str(user.id), ip=ip)
    await session.commit()
    return TokenOut(token=token, expires_at=expires_at, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenOut)
async def login(payload: LoginIn, request: Request, session: AsyncSession = Depends(get_session)):
    email = payload.email.strip().lower()
    ip = client_ip(request)
    auth_rate_limiter.check(f"login:ip:{ip}", limit=20, window_seconds=60)
    auth_rate_limiter.check(f"login:email:{email}", limit=10, window_seconds=300)
    user = (
        await session.execute(select(User).where(User.email == email, User.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token, expires_at = await _create_session(session, user)
    await log_audit(session, "login", user_id=user.id, target=str(user.id), ip=ip)
    await session.commit()
    return TokenOut(token=token, expires_at=expires_at, user=UserOut.model_validate(user))


@router.post("/logout")
async def logout(
    request: Request,
    current: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header.split(" ", 1)[1].strip()
        await session.execute(
            delete(Session).where(Session.token_hash == hash_token(token), Session.user_id == current.id)
        )
    await log_audit(session, "logout", user_id=current.id, target=str(current.id), ip=client_ip(request))
    await session.commit()
    return {"ok": True}


@router.get("/me", response_model=UserOut)
async def me(current: User = Depends(get_current_user)):
    return UserOut.model_validate(current)
