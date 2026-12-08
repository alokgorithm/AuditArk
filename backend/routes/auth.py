"""Login, user management and the audit log."""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from database.connection import get_db
from services import audit_service, auth_service
from services.auth_service import AuthError

router = APIRouter(tags=["auth"])


def _session_token(request: Request) -> str | None:
    return request.headers.get("x-session") or request.query_params.get("session")


# ── auth ───────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str
    password: str


class RecoverRequest(BaseModel):
    code: str
    username: str
    new_password: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


@router.get("/api/auth/status")
def auth_status(request: Request):
    """Whether logins are on, and who (if anyone) this session belongs to."""
    with get_db() as conn:
        required = auth_service.users_exist(conn)
    s = auth_service.get_session(_session_token(request))
    return {
        "login_required": required,
        "user": {"username": s.username, "role": s.role} if s else None,
    }


@router.post("/api/auth/login")
def login(body: LoginRequest):
    with get_db() as conn:
        try:
            user = auth_service.authenticate(conn, body.username, body.password)
        except AuthError as e:
            audit_service.log(conn, "login_failed", "user", None,
                              {"username": body.username}, username=body.username or "?")
            conn.commit()
            raise HTTPException(status_code=401, detail=str(e))
        audit_service.log(conn, "login", "user", user["id"], username=user["username"])
    token = auth_service.start_session(user)
    return {"session": token, "user": user}


@router.post("/api/auth/logout")
def logout(request: Request):
    auth_service.end_session(_session_token(request))
    return {"status": "ok"}


@router.post("/api/auth/recover")
def recover(body: RecoverRequest):
    """Reset an admin's password with the recovery code shown when logins were turned on."""
    with get_db() as conn:
        try:
            user = auth_service.recover_admin(conn, body.code, body.username, body.new_password)
        except AuthError as e:
            raise HTTPException(status_code=400, detail=str(e))
        audit_service.log(conn, "password_recovered", "user", user["id"], username=user["username"])
    # The code is single-use: issue a new one.
    return {"user": user, "new_recovery_code": auth_service.new_recovery_code()}


@router.post("/api/auth/password")
def change_own_password(body: ChangePasswordRequest, request: Request):
    s = auth_service.get_session(_session_token(request))
    if not s:
        raise HTTPException(status_code=400, detail="Logins are not turned on.")
    with get_db() as conn:
        try:
            user = auth_service.authenticate(conn, s.username, body.current_password)
            auth_service.update_user(conn, user["id"], password=body.new_password)
        except AuthError as e:
            raise HTTPException(status_code=400, detail=str(e))
        audit_service.log(conn, "password_changed", "user", user["id"])
    # update_user dropped all of this user's sessions; start a fresh one.
    return {"session": auth_service.start_session(user)}


# ── users (admin only; enforced by the middleware) ────────────────────────

class UserCreate(BaseModel):
    username: str
    password: str
    role: str
    display_name: Optional[str] = None


class UserUpdate(BaseModel):
    role: Optional[str] = None
    display_name: Optional[str] = None
    active: Optional[bool] = None
    password: Optional[str] = None


@router.get("/api/users")
def list_users():
    with get_db() as conn:
        return auth_service.list_users(conn)


@router.post("/api/users", status_code=201)
def create_user(body: UserCreate):
    with get_db() as conn:
        first = not auth_service.users_exist(conn)
        try:
            user, recovery = auth_service.create_user(
                conn, body.username, body.password, body.role, body.display_name)
        except AuthError as e:
            raise HTTPException(status_code=400, detail=str(e))
        audit_service.log(conn, "create", "user", user["id"],
                          {"username": user["username"], "role": user["role"]})
    result = {"user": user, "recovery_code": recovery}
    if first:
        # Logins just turned on: sign the creator in so they aren't locked out.
        result["session"] = auth_service.start_session(user)
    return result


@router.patch("/api/users/{user_id}")
def update_user(user_id: int, body: UserUpdate):
    with get_db() as conn:
        try:
            user = auth_service.update_user(
                conn, user_id, role=body.role, display_name=body.display_name,
                active=body.active, password=body.password)
        except AuthError as e:
            raise HTTPException(status_code=400, detail=str(e))
        changes = body.model_dump(exclude_none=True)
        if "password" in changes:
            changes["password"] = "(reset)"
        audit_service.log(conn, "edit", "user", user_id, changes)
        auth_service.refresh_roles(conn)
    return user


# ── audit log ──────────────────────────────────────────────────────────────

@router.get("/api/audit")
def audit_events(
    entity: Optional[str] = Query(None),
    entity_id: Optional[str] = Query(None),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    with get_db() as conn:
        return audit_service.list_events(conn, entity, entity_id, limit, offset)


@router.post("/api/audit/verify")
def audit_verify():
    return audit_service.verify()
