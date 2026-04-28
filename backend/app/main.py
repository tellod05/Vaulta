import traceback

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.db.session import init_db
from app.routers import audit, approvals, auth, chat, docs, email, google_oauth, notes
from app.routers import google_calendar
from app.routers import google_gmail
from app.routers import google_sheets


def create_app() -> FastAPI:
    app = FastAPI(title="Private Workplace Assistant API", version="0.1.0")

    if settings.APP_ENV == "dev":
        @app.exception_handler(Exception)
        async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:  # noqa: ARG001
            return JSONResponse(
                status_code=500,
                content={
                    "detail": str(exc),
                    "traceback": traceback.format_exc(limit=20),
                },
            )

    # In dev, allow_origin_regex covers LAN URLs (e.g. http://192.168.x.x:3000) so login works when not using localhost.
    _cors_regex = None
    if settings.APP_ENV == "dev":
        # Include IPv6 loopback and all 127.* loopback variants (browsers may use any of these vs localhost).
        _cors_regex = (
            r"https?://("
            r"\[::1\]"
            r"|localhost"
            r"|127\.\d{1,3}\.\d{1,3}\.\d{1,3}"
            r"|192\.168\.\d{1,3}\.\d{1,3}"
            r"|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
            r")(?::\d+)?$"
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list(),
        allow_origin_regex=_cors_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.on_event("startup")
    def _startup() -> None:
        init_db()

    app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
    app.include_router(chat.router, prefix="/api", tags=["chat"])
    app.include_router(docs.router, prefix="/api", tags=["docs"])
    app.include_router(audit.router, prefix="/api", tags=["audit"])
    app.include_router(approvals.router, prefix="/api", tags=["approvals"])
    app.include_router(email.router, prefix="/api", tags=["email"])
    app.include_router(notes.router, prefix="/api", tags=["notes"])
    app.include_router(google_oauth.router, prefix="/api", tags=["google"])
    app.include_router(google_calendar.router, prefix="/api", tags=["google-calendar"])
    app.include_router(google_gmail.router, prefix="/api", tags=["google-gmail"])
    app.include_router(google_sheets.router, prefix="/api", tags=["google-sheets"])

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True}

    return app


app = create_app()

