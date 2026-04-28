from __future__ import annotations

import datetime as dt
import json

import google_auth_httplib2
import httplib2
from fastapi import HTTPException, status
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import credentials as oauth2_credentials
from google.oauth2.credentials import Credentials
from googleapiclient.errors import HttpError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import GoogleOAuthToken


def authorized_http(creds: Credentials, *, timeout: float = 90.0) -> google_auth_httplib2.AuthorizedHttp:
    """
    Outbound Google API calls use httplib2; without an explicit timeout a stuck TLS/discovery
    request can hang the worker until the browser shows a generic 'Failed to fetch'.
    """
    inner = httplib2.Http(timeout=timeout)
    return google_auth_httplib2.AuthorizedHttp(creds, http=inner)


def parse_granted_scope_set(scope_json: str | None) -> set[str]:
    """Google returns space-separated scope URLs; never use substring checks (`.../calendar` ⊆ `.../calendar.events`)."""
    raw = (scope_json or "").strip()
    return {p.strip() for p in raw.replace(",", " ").split() if p.strip()}


def missing_exact_https_scopes(scope_json: str | None, required: list[str]) -> list[str]:
    granted = parse_granted_scope_set(scope_json)
    out: list[str] = []
    for req in required:
        if req.startswith("https://") and req not in granted:
            out.append(req)
    return out


def scopes_from_stored_token(scope_json: str | None) -> list[str]:
    """
    Build the scope list for google.oauth2.credentials.Credentials.
    Stored values are usually space-separated; normalize commas and whitespace so
    refresh/API calls do not receive a single malformed scope string.
    """
    raw = (scope_json or "").strip()
    if not raw:
        return list(settings.google_scopes_list())
    parts = [p for p in raw.replace(",", " ").split() if p]
    return parts if parts else list(settings.google_scopes_list())


def format_google_http_error(e: HttpError) -> str:
    """Readable detail from googleapiclient HttpError bodies."""
    parts: list[str] = [f"HTTP {getattr(e.resp, 'status', '') or '?'}"]
    if not e.content:
        return "; ".join(parts) + f"; {e!s}"
    raw = e.content.decode("utf-8", errors="replace")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        parts.append(raw[:800])
        return "; ".join(parts)
    err = data.get("error")
    if isinstance(err, str):
        parts.append(err)
        return "; ".join(parts)
    if isinstance(err, dict):
        if err.get("message"):
            parts.append(str(err["message"]))
        for sub in err.get("errors") or []:
            if not isinstance(sub, dict):
                continue
            if sub.get("message"):
                parts.append(str(sub["message"]))
            if sub.get("reason"):
                parts.append(f"reason={sub['reason']}")
    return "; ".join(parts)

_oauth2_refresh_patch_applied = False


def _expiry_naive_utc_for_google_auth(raw: dt.datetime | None) -> dt.datetime | None:
    """
    google.auth._helpers.utcnow() returns naive UTC datetimes (see google-auth source).
    google.oauth2.credentials compares expiry against that value — mixing aware expiry
    with naive utcnow() raises: can't compare offset-naive and offset-aware datetimes.
    Always pass naive UTC for Credentials.expiry and normalize again after refresh.
    """
    if raw is None:
        return None
    if raw.tzinfo is None:
        return raw
    return raw.astimezone(dt.timezone.utc).replace(tzinfo=None)


def _patch_oauth2_refresh_expiry_naive_utc() -> None:
    """After token refresh, google sets expiry as naive UTC; keep it naive (do not add tzinfo)."""
    global _oauth2_refresh_patch_applied
    if _oauth2_refresh_patch_applied:
        return
    _orig = oauth2_credentials.Credentials.refresh

    def _refresh_keep_naive_utc_expiry(self, request):  # type: ignore[no-untyped-def]
        _orig(self, request)
        if self.expiry is not None and self.expiry.tzinfo is not None:
            self.expiry = self.expiry.astimezone(dt.timezone.utc).replace(tzinfo=None)

    oauth2_credentials.Credentials.refresh = _refresh_keep_naive_utc_expiry  # type: ignore[method-assign]
    _oauth2_refresh_patch_applied = True


_patch_oauth2_refresh_expiry_naive_utc()


def _require_google_config() -> None:
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Google OAuth is not configured (missing GOOGLE_CLIENT_ID/GOOGLE_CLIENT_SECRET)",
        )


def get_google_credentials(db: Session, *, user_id: int) -> Credentials:
    _require_google_config()
    row = db.query(GoogleOAuthToken).filter(GoogleOAuthToken.user_id == user_id).one_or_none()
    if not row:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Google account not connected")

    creds = Credentials(
        token=row.access_token,
        refresh_token=row.refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=settings.GOOGLE_CLIENT_SECRET,
        scopes=scopes_from_stored_token(row.scope_json),
        expiry=_expiry_naive_utc_for_google_auth(row.expires_at),
    )

    # Refresh if expired/near-expiry
    if creds.expired and creds.refresh_token:
        try:
            creds.refresh(GoogleRequest())
        except RefreshError as e:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=(
                    "Google could not refresh your access (token revoked or expired). "
                    "Open Integrations → Disconnect, then connect Google again."
                ),
            ) from e
        if creds.expiry is not None and creds.expiry.tzinfo is not None:
            creds.expiry = creds.expiry.astimezone(dt.timezone.utc).replace(tzinfo=None)
        row.access_token = creds.token
        if creds.refresh_token:
            row.refresh_token = creds.refresh_token
        if creds.expiry:
            row.expires_at = _expiry_naive_utc_for_google_auth(creds.expiry)
        # google.oauth2.credentials.Credentials has no token_type; keep DB value or default Bearer.
        row.token_type = getattr(creds, "token_type", None) or row.token_type or "Bearer"
        row.scope_json = " ".join(creds.scopes or settings.google_scopes_list())
        db.commit()

    return creds
