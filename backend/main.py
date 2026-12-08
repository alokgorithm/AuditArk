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
    yield


def _auto_backup():
    try:
        auto_backup_if_due()
    except Exception as e:
        print(f"Automatic backup failed: {e}", file=sys.stderr)


app = FastAPI(
    title="AuditArk",
    version="2.1.2",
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
        ):
            return JSONResponse({"detail": "Forbidden"}, status_code=403)
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=CORS_ORIGIN_REGEX,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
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
        "version": "2.1.2",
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
