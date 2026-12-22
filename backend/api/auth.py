# DockForge — Developed by Shuvadip Khanra (ORCID: 0009-0007-7782-2909)
"""Authentication, registration, recovery, and session endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from backend.auth import (
    AuthError,
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    get_auth_store,
    get_current_user,
    check_guest_rate_limit,
    is_auth_enabled,
)
from backend.config import FRONTEND

router = APIRouter(tags=['Authentication'])


class RegisterPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    user_id: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(default='', max_length=80)


class LoginPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    user_id: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class RecoverPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    user_id: str = Field(min_length=1, max_length=64)
    recovery_code: str = Field(min_length=6, max_length=64)
    new_password: str = Field(min_length=8, max_length=128)


class ChangePasswordPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class RegenerateCodesPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    current_password: str = Field(min_length=1, max_length=128)


def _client_key(request: Request) -> str:
    return request.client.host if request.client and request.client.host else 'local'


def _set_session_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite='lax',
        secure=(request.url.scheme == 'https'),
        path='/',
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path='/')


def _user_payload(user, store) -> dict:
    is_guest = user.role == 'guest'
    return {
        'user_id': user.user_id,
        'display_name': user.display_name,
        'role': user.role,
        'is_guest': is_guest,
        'expires_at': getattr(user, 'expires_at', None),
        'workspace_dir': str(user.workspace_dir),
        'remaining_recovery_codes': 0 if is_guest else store.remaining_recovery_codes(user.user_id),
    }


@router.get('/auth/status')
def auth_status(request: Request):
    enabled = is_auth_enabled()
    store = get_auth_store()
    user = get_current_user()
    if enabled:
        store.purge_expired_guests()
    if user is None and enabled:
        user = store.resolve_session(request.cookies.get(SESSION_COOKIE_NAME))
    return {
        'auth_enabled': enabled,
        'authenticated': user is not None,
        'has_users': store.user_count() > 0 if enabled else False,
        'user': _user_payload(user, store) if user is not None else None,
        'developer': {
            'name': 'Shuvadip Khanra',
            'orcid': '0009-0007-7782-2909',
            'github': 'https://github.com/shuvadipkhanra/DockForge',
        },
    }


@router.post('/auth/register', status_code=201)
def register(payload: RegisterPayload, request: Request, response: Response):
    store = get_auth_store()
    try:
        user, recovery_codes = store.register_user(
            payload.user_id, payload.password, payload.display_name
        )
    except AuthError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
    token = store.create_session(user.user_id, request.headers.get('user-agent', ''))
    _set_session_cookie(response, request, token)
    return {
        'authenticated': True,
        'user': _user_payload(user, store),
        'recovery_codes': recovery_codes,
    }


@router.post('/auth/login')
def login(payload: LoginPayload, request: Request, response: Response):
    store = get_auth_store()
    try:
        user = store.authenticate(payload.user_id, payload.password, _client_key(request))
    except AuthError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
    token = store.create_session(user.user_id, request.headers.get('user-agent', ''))
    _set_session_cookie(response, request, token)
    return {
        'authenticated': True,
        'user': _user_payload(user, store),
    }


@router.post('/auth/guest', status_code=201)
def create_guest_session(request: Request, response: Response):
    if not is_auth_enabled():
        raise HTTPException(400, 'Authentication is disabled')
    store = get_auth_store()
    try:
        check_guest_rate_limit(_client_key(request))
        user = store.create_guest_user()
    except AuthError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
    token = store.create_session(user.user_id, user_agent=request.headers.get('user-agent', ''))
    _set_session_cookie(response, request, token)
    return {
        'authenticated': True,
        'user': _user_payload(user, store),
        'retention_days': 30,
    }


@router.post('/auth/logout')
def logout(request: Request, response: Response):
    store = get_auth_store()
    token = request.cookies.get(SESSION_COOKIE_NAME)
    user = get_current_user()
    if user is None and is_auth_enabled() and token:
        user = store.resolve_session(token)
    store.revoke_session(token)
    _clear_session_cookie(response)
    guest_deleted = False
    if user is not None and user.role == 'guest':
        guest_deleted = store.cleanup_unsaved_guest(user.user_id)
    return {'ok': True, 'guest_deleted': guest_deleted}

@router.post('/auth/recover')
def recover(payload: RecoverPayload, request: Request, response: Response):
    store = get_auth_store()
    try:
        user = store.recover_password(
            payload.user_id,
            payload.recovery_code,
            payload.new_password,
            _client_key(request),
        )
    except AuthError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
    token = store.create_session(user.user_id, request.headers.get('user-agent', ''))
    _set_session_cookie(response, request, token)
    return {
        'authenticated': True,
        'user': _user_payload(user, store),
    }


@router.post('/auth/change-password')
def change_password(payload: ChangePasswordPayload, request: Request, response: Response):
    store = get_auth_store()
    user = get_current_user() or store.resolve_session(request.cookies.get(SESSION_COOKIE_NAME))
    if user is None:
        raise HTTPException(401, 'Authentication required.')
    try:
        store.change_password(user.user_id, payload.current_password, payload.new_password)
    except AuthError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
    token = store.create_session(user.user_id, request.headers.get('user-agent', ''))
    _set_session_cookie(response, request, token)
    return {'ok': True, 'user': _user_payload(user, store)}


@router.post('/auth/recovery-codes/regenerate')
def regenerate_recovery_codes(payload: RegenerateCodesPayload, request: Request):
    store = get_auth_store()
    user = get_current_user() or store.resolve_session(request.cookies.get(SESSION_COOKIE_NAME))
    if user is None:
        raise HTTPException(401, 'Authentication required.')
    try:
        codes = store.regenerate_recovery_codes(user.user_id, payload.current_password)
    except AuthError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
    return {'recovery_codes': codes, 'remaining_recovery_codes': len(codes)}


@router.get('/auth/logo/{slot}', include_in_schema=False)
def brand_logo(slot: str):
    if slot not in ('primary', 'secondary'):
        raise HTTPException(404, 'Logo slot not found')
    assets = (FRONTEND / 'assets').resolve()
    candidates = [
        (f'logo-{slot}.svg', 'image/svg+xml'),
        (f'logo-{slot}.png', 'image/png'),
        (f'logo-{slot}.webp', 'image/webp'),
        (f'logo-{slot}.jpg', 'image/jpeg'),
    ]
    if slot == 'primary':
        candidates += [('logo.svg', 'image/svg+xml'), ('logo.png', 'image/png')]
    for name, media in candidates:
        p = (assets / name).resolve()
        if p.is_file() and p.parent == assets:
            return FileResponse(p, media_type=media, headers={'Cache-Control': 'no-cache'})
    if slot == 'primary' and (FRONTEND / 'favicon.svg').is_file():
        return FileResponse(FRONTEND / 'favicon.svg', media_type='image/svg+xml')
    raise HTTPException(404, 'Logo not configured')
