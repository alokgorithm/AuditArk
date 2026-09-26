"""AuditArk — FastAPI backend entry point."""

import os
import sys
from pathlib import Path

# Fix onnxruntime DLL loading in PyInstaller bundles.
# The pyd needs onnxruntime.dll from the capi dir, but PyInstaller doesn't
# add subpackage dirs to the DLL search path automatically.
if sys.platform == "win32" and getattr(sys, "frozen", False):
    _meipass = getattr(sys, "_MEIPASS", None)
    if _meipass:
        _ort_capi = os.path.join(_meipass, "onnxruntime", "capi")
        if os.path.isdir(_ort_capi):
            os.add_dll_directory(_ort_capi)
            # Also add to PATH as fallback for older DLL resolution
            os.environ["PATH"] = _ort_capi + os.pathsep + os.environ.get("PATH", "")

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


# Track startup readiness
_db_ready = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database on app startup."""
    global _db_ready
    init_db()
    _db_ready = True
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
    version="2.1.0",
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
def health_check():
    return {"status": "ok", "version": "2.1.0", "db_ready": _db_ready}


if __name__ == "__main__":
    import sys
    import uvicorn
    if getattr(sys, "frozen", False):
        # Packaged exe — run app object directly (no reload, no import string)
        uvicorn.run(app, host=HOST, port=PORT)
    else:
        # Dev mode — use string import for hot reload
        uvicorn.run("main:app", host=HOST, port=PORT, reload=True)
