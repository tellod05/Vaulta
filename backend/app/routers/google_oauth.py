from __future__ import annotations

import datetime as dt
import secrets
from urllib.parse import quote, urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.auth import get_current_user
from app.core.config import settings
from app.core.google import get_google_credentials, missing_exact_https_scopes
from app.db.deps import get_db
from app.db.models import GoogleOAuthState, GoogleOAuthToken, User

router = APIRouter()


def _utc_aware(d: dt.datetime) -> dt.datetime:
    """SQLite returns naive datetimes; treat them as UTC for comparisons."""
    if d.tzinfo is None:
        return d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(dt.timezone.utc)


def _require_google_config() -> None:
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Google OAuth is not configured (missing GOOGLE_CLIENT_ID/GOOGLE_CLIENT_SECRET)",
        )


@router.post("/google/oauth/connect-url")
def google_connect_url(
    request: Request,
    redirect_to: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """
    Returns a Google authorization URL. The frontend should navigate to it.

    `redirect_to` is a frontend path to return to after OAuth completes (e.g. "/calendar").
    """
    _require_google_config()

    state = secrets.token_urlsafe(32)
    now = dt.datetime.now(dt.timezone.utc)
    row = GoogleOAuthState(
        user_id=user.id,
        state=state,
        redirect_to=(redirect_to or "/").strip()[:500],
        expires_at=now + dt.timedelta(minutes=10),
    )
    db.add(row)
    db.commit()

    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": " ".join(settings.google_scopes_list()),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "include_granted_scopes": "true",
    }
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)
    # Lets the SPA verify the browser can open this URL (Google redirects here after consent).
    oauth_callback = settings.GOOGLE_REDIRECT_URI.strip()

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="google.oauth.start",
        resource_type="user",
        resource_id=str(user.id),
        outcome="success",
    )

    return {"url": url, "oauth_callback": oauth_callback}


@router.get("/google/oauth/callback")
async def google_oauth_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """
    Google redirects here after consent. We exchange the code for tokens and store them for the user.

    Note: we do NOT rely on the user's JWT cookie/header here; we use the persisted `state`.
    """
    if error:
        base = settings.FRONTEND_PUBLIC_URL.rstrip("/")
        return RedirectResponse(
            url=f"{base}/integrations/google?google_error={quote(error, safe='')}",
            status_code=302,
        )
    if not code or not state:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing code/state")

    _require_google_config()

    st = db.query(GoogleOAuthState).filter(GoogleOAuthState.state == state).one_or_none()
    if not st:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OAuth state")
    if _utc_aware(st.expires_at) < dt.datetime.now(dt.timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Expired OAuth state")

    # Exchange code for tokens
    import httpx

    token_resp = None
    async with httpx.AsyncClient(timeout=30.0) as client:
        token_resp = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
            headers={"content-type": "application/x-www-form-urlencoded"},
        )

    if token_resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Token exchange failed: {token_resp.text}",
        )

    token = token_resp.json()
    access_token = token.get("access_token")
    refresh_token = token.get("refresh_token")
    token_type = token.get("token_type")
    expires_in = token.get("expires_in")
    scope = token.get("scope")

    if not access_token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Token exchange missing access_token")

    expires_at = None
    if isinstance(expires_in, int):
        expires_at = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=expires_in)

    existing = db.query(GoogleOAuthToken).filter(GoogleOAuthToken.user_id == st.user_id).one_or_none()
    if existing:
        existing.access_token = access_token
        if refresh_token:
            existing.refresh_token = refresh_token
        existing.token_type = token_type
        existing.expires_at = expires_at
        existing.scope_json = scope
    else:
        db.add(
            GoogleOAuthToken(
                user_id=st.user_id,
                access_token=access_token,
                refresh_token=refresh_token,
                token_type=token_type,
                expires_at=expires_at,
                scope_json=scope,
            )
        )

    # one-time state
    redirect_to = st.redirect_to or "/"
    db.delete(st)
    db.commit()

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=st.user_id,
        action="google.oauth.complete",
        resource_type="user",
        resource_id=str(st.user_id),
        outcome="success",
    )

    base = settings.FRONTEND_PUBLIC_URL.rstrip("/")
    path = redirect_to if redirect_to.startswith("/") else f"/{redirect_to}"
    return RedirectResponse(url=f"{base}{path}?google_connected=1", status_code=302)


@router.get("/google/oauth/status")
def google_oauth_status(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    tok = db.query(GoogleOAuthToken).filter(GoogleOAuthToken.user_id == user.id).one_or_none()
    granted_raw = (tok.scope_json or "").strip() if tok else ""
    granted_parts = [s for s in granted_raw.replace(",", " ").split() if s]
    required = settings.google_scopes_list()
    # Must match exact scope URLs — `.../calendar` is a substring of `.../calendar.events` (bug if we use `in` on raw).
    missing = missing_exact_https_scopes(tok.scope_json if tok else None, required)
    google_email = None
    if tok:
        try:
            creds = get_google_credentials(db, user_id=user.id)
            with httpx.Client(timeout=10.0) as client:
                r = client.get(
                    "https://www.googleapis.com/oauth2/v2/userinfo",
                    headers={"Authorization": f"Bearer {creds.token}"},
                )
                r.raise_for_status()
                google_email = (r.json().get("email") or "").strip() or None
        except Exception:
            google_email = None
    return {
        "connected": bool(tok),
        "google_email": google_email,
        "missing_scopes": missing,
        "granted_scope_count": len(granted_parts),
        "granted_scopes": granted_parts,
    }


@router.post("/google/oauth/disconnect")
def google_oauth_disconnect(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    tok = db.query(GoogleOAuthToken).filter(GoogleOAuthToken.user_id == user.id).one_or_none()
    if tok:
        db.delete(tok)
        db.commit()

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="google.oauth.disconnect",
        resource_type="user",
        resource_id=str(user.id),
        outcome="success",
    )
    return {"ok": True}

