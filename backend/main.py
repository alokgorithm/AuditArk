"""AuditArk — FastAPI backend entry point."""

import sys
from pathlib import Path

import hmac
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

# Ensure backend package is on path for PyInstaller compatibility
sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import HOST, PORT, DATA_DIR, BRAND_DIR, API_TOKEN, CORS_ORIGINS, CORS_ORIGIN_REGEX, ALLOWED_HOSTS
from database.connection import get_connection
from database.init_db import init_db
from services.backup_service import auto_backup_if_due
from routes.batches import router as batches_router
from routes.receipts import router as receipts_router
from routes.vendors import router as vendors_router
from routes.reports import router as reports_router
from routes.exports import router as exports_router
from routes.staging import router as staging_router
from routes.ocr import router as ocr_router
from routes.settings import router as settings_router
from routes.templates import router as templates_router
from routes.backups import router as backups_router
from routes.license import router as license_router
from routes.stats import router as stats_router
from routes.auth import router as auth_router
from routes.queue import router as queue_router
from routes.budgets import router as budgets_router
from routes.watch import router as watch_router
from routes.search import router as search_router
from routes.accounting import router as accounting_router
from routes.review import router as review_router
from routes.backups import secure_router
from routes.finance import router as finance_router
from services import audit_service, auth_service, ocr_queue, watch_service, secure_backup


# Track startup readiness
_db_ready = False
_db_error: str | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database on app startup."""
    global _db_ready, _db_error
    try:
        init_db()
        conn = get_connection()
        try:
            conn.execute("SELECT 1").fetchone()
        finally:
            conn.close()
        _db_error = None
        _db_ready = True
    except Exception as e:
        _db_ready = False
        _db_error = str(e)
        print(f"Database initialization failed: {e}", file=sys.stderr)
        raise
    # Daily automatic backup, in the background so startup isn't delayed.
    threading.Thread(target=_auto_backup, daemon=True).start()
    audit_service.start_sealer()
    ocr_queue.start_worker()
    watch_service.start()
    secure_backup.start_scheduler()
    yield
    ocr_queue.stop_worker()
    watch_service.stop()


def _auto_backup():
    try:
        auto_backup_if_due()
    except Exception as e:
        print(f"Automatic backup failed: {e}", file=sys.stderr)


app = FastAPI(
    title="AuditArk",
    version="2.2.0",
    description="Offline Financial Data & Reporting Engine",
    lifespan=lifespan,
)


# Middleware order: the last one added runs first.
# TrustedHost (blocks DNS rebinding) -> CORS -> API token check.

@app.middleware("http")
async def require_api_token(request: Request, call_next):
    """Reject requests that don't carry the per-session token from the desktop shell.

    Header `X-API-Token` for API calls; `?token=` query param for URLs the
    browser loads directly (<img src>, downloads).
    """
    if API_TOKEN and request.method != "OPTIONS" and request.url.path != "/api/health":
        supplied = request.headers.get("x-api-token") or request.query_params.get("token") or ""
        if not hmac.compare_digest(supplied.encode(), API_TOKEN.encode()):
            return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    if request.url.path.startswith("/data"):
        import posixpath
        norm = posixpath.normpath(request.url.path)
        if (
            norm == "/data/receipts.db"
            or norm.startswith("/data/receipts.db-")
            or norm == "/data/backups"
            or norm.startswith("/data/backups/")
            or norm == "/data/keys"
            or norm.startswith("/data/keys/")
        ):
            return JSONResponse({"detail": "Forbidden"}, status_code=403)

    # Logins + roles (only once at least one user exists; see auth_service).
    denied = _check_user_access(request)
    if denied is not None:
        return denied
    return await call_next(request)


_OPEN_PATHS = ("/api/health", "/api/auth/status", "/api/auth/login", "/api/auth/recover")


def _check_user_access(request: Request):
    path = request.url.path
    if request.method == "OPTIONS" or not path.startswith("/api/") or path in _OPEN_PATHS:
        # /data and /brand (images, logos) stay behind the API token only:
        # <img> tags can't send the session header.
        return None
    if not auth_service.login_required():
        audit_service.current_user.set(None)
        return None
    token = request.headers.get("x-session") or request.query_params.get("session")
    session = auth_service.get_session(token)
    if session is None:
        return JSONResponse({"detail": "Login required", "code": "login_required"}, status_code=401)
    if not auth_service.allowed(session.role, request.method, path):
        return JSONResponse(
            {"detail": f"Your role ({session.role}) can't do this.", "code": "forbidden"},
            status_code=403,
        )
    audit_service.current_user.set(session.username)
    request.state.role = session.role
    return None


app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=CORS_ORIGIN_REGEX,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-Exported", "X-Skipped"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)

app.include_router(batches_router)
app.include_router(receipts_router)
app.include_router(vendors_router)
app.include_router(reports_router)
app.include_router(exports_router)
app.include_router(staging_router)
app.include_router(ocr_router)
app.include_router(settings_router)
app.include_router(templates_router)
app.include_router(backups_router)
app.include_router(license_router)
app.include_router(stats_router)
app.include_router(auth_router)
app.include_router(queue_router)
app.include_router(budgets_router)
app.include_router(watch_router)
app.include_router(search_router)
app.include_router(accounting_router)
app.include_router(review_router)
app.include_router(secure_router)
app.include_router(finance_router)

# Serve uploaded receipt images as static files
# Only mount if DATA_DIR exists (it should, config.py creates it)
try:
    from fastapi.staticfiles import StaticFiles
    app.mount("/data", StaticFiles(directory=str(DATA_DIR)), name="data")
    if BRAND_DIR.is_dir():
        app.mount("/brand", StaticFiles(directory=str(BRAND_DIR)), name="brand")
except Exception:
    pass


@app.get("/api/health")
def health_check(request: Request):
    db_ok = _db_ready
    db_error = _db_error
    if db_ok:
        try:
            conn = get_connection()
            try:
                conn.execute("SELECT 1").fetchone()
            finally:
                conn.close()
        except Exception as e:
            db_ok = False
            db_error = str(e)

    supplied = request.headers.get("x-api-token") or request.query_params.get("token") or ""
    auth_required = bool(API_TOKEN)
    token_valid = hmac.compare_digest(supplied.encode(), API_TOKEN.encode()) if auth_required else True
    return {
        "status": "ok" if db_ok else "error",
        "version": "2.2.0",
        "db_ready": db_ok,
        "db_error": db_error,
        "auth_required": auth_required,
        "token_valid": token_valid,
    }


def _start_parent_watchdog() -> None:
    """Exit when the desktop app that launched us goes away.

    The Tauri shell passes its PID in RPP_PARENT_PID. If the shell crashes or
    is killed, nothing else stops this process, and an orphaned backend left
    running would answer the next session's requests with the wrong token.
    """
    import os
    raw = os.environ.get("RPP_PARENT_PID", "")
    if not raw.isdigit():
        return
    parent_pid = int(raw)

    def _watch() -> None:
        if sys.platform == "win32":
            import ctypes
            SYNCHRONIZE = 0x00100000
            INFINITE = 0xFFFFFFFF
            kernel32 = ctypes.windll.kernel32
            kernel32.OpenProcess.restype = ctypes.c_void_p
            kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            handle = kernel32.OpenProcess(SYNCHRONIZE, False, parent_pid)
            if not handle:
                # Parent already gone (or not openable): don't linger.
                os._exit(0)
            kernel32.WaitForSingleObject(handle, INFINITE)
            kernel32.CloseHandle(handle)
        else:
            import time
            while os.getppid() == parent_pid:
                time.sleep(2)
        print("Desktop app exited; shutting down backend.", file=sys.stderr)
        os._exit(0)

    threading.Thread(target=_watch, name="parent-watchdog", daemon=True).start()


if __name__ == "__main__":
    import sys
    import uvicorn
    _start_parent_watchdog()
    if getattr(sys, "frozen", False):
        # Packaged exe — run app object directly (no reload, no import string)
        uvicorn.run(app, host=HOST, port=PORT)
    else:
        # Dev mode — use string import for hot reload
        uvicorn.run("main:app", host=HOST, port=PORT, reload=True)
