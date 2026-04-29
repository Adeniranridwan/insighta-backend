import os
import secrets
import hashlib
import base64
import httpx
import uuid

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User, RefreshToken
from app.schemas import TokenResponse, RefreshRequest, MeResponse
from app.auth.tokens import (
    create_access_token,
    create_refresh_token,
    decode_token,
    refresh_token_expiry,
)
from app.auth.dependencies import get_current_user

router = APIRouter(prefix="/auth", tags=["auth"])

GITHUB_CLIENT_ID     = os.getenv("GITHUB_CLIENT_ID", "")
GITHUB_CLIENT_SECRET = os.getenv("GITHUB_CLIENT_SECRET", "")
GITHUB_REDIRECT_URI  = os.getenv("GITHUB_REDIRECT_URI", "http://localhost:8000/auth/github/callback")
FRONTEND_URL         = os.getenv("FRONTEND_URL", "http://localhost:3000")

# Separate OAuth app for CLI (falls back to main app if not set)
GITHUB_CLI_CLIENT_ID     = os.getenv("GITHUB_CLI_CLIENT_ID") or GITHUB_CLIENT_ID
GITHUB_CLI_CLIENT_SECRET = os.getenv("GITHUB_CLI_CLIENT_SECRET") or GITHUB_CLIENT_SECRET

# In-memory state store (use Redis in production)
_pkce_store: dict[str, dict] = {}


def _generate_pkce():
    code_verifier  = secrets.token_urlsafe(64)
    digest         = hashlib.sha256(code_verifier.encode()).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return code_verifier, code_challenge


# ── GET /auth/github ──────────────────────────────────────────────────────────

@router.get("/github")
def github_login(is_cli: bool = Query(default=False), cli_port: int = Query(default=None)):
    state = secrets.token_urlsafe(32)
    code_verifier, code_challenge = _generate_pkce()

    _pkce_store[state] = {
        "code_verifier": code_verifier,
        "is_cli": is_cli,
        "cli_port": cli_port,
    }

    redirect_uri = GITHUB_REDIRECT_URI
    if is_cli and cli_port:
        redirect_uri = GITHUB_REDIRECT_URI
        #redirect_uri = f"http://localhost:{cli_port}/callback"

    #client_id = GITHUB_CLI_CLIENT_ID if is_cli else GITHUB_CLIENT_ID
    client_id = GITHUB_CLIENT_ID

    params = (
        f"client_id={client_id}"
        f"&redirect_uri={redirect_uri}"
        f"&scope=read:user user:email"
        f"&state={state}"
        f"&code_challenge={code_challenge}"
        f"&code_challenge_method=S256"
    )
    return RedirectResponse(f"https://github.com/login/oauth/authorize?{params}")


# ── GET /auth/github/callback ─────────────────────────────────────────────────

@router.get("/github/callback")
async def github_callback(
    code: str,
    state: str,
    response: Response,
    db: Session = Depends(get_db),
):
    pkce = _pkce_store.pop(state, None)
    if not pkce:
        raise HTTPException(status_code=400, detail="Invalid or expired state")

    code_verifier = pkce["code_verifier"]
    is_cli        = pkce.get("is_cli", False)
    cli_port      = pkce.get("cli_port")

    # Exchange code for GitHub access token
    async with httpx.AsyncClient() as client:
        token_resp = await client.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data={
                
                #"client_id":     GITHUB_CLI_CLIENT_ID if pkce.get("is_cli") else GITHUB_CLIENT_ID,
                #"client_secret": GITHUB_CLI_CLIENT_SECRET if pkce.get("is_cli") else GITHUB_CLIENT_SECRET,
                "client_id": GITHUB_CLIENT_ID,
                "client_secret": GITHUB_CLIENT_SECRET,
                "code":          code,
                "code_verifier": code_verifier,
            },
        )
    token_data = token_resp.json()
    gh_access_token = token_data.get("access_token")
    if not gh_access_token:
        raise HTTPException(status_code=400, detail="GitHub OAuth failed")

    # Fetch GitHub user info
    async with httpx.AsyncClient() as client:
        user_resp  = await client.get(
            "https://api.github.com/user",
            headers={"Authorization": f"token {gh_access_token}"},
        )
        email_resp = await client.get(
            "https://api.github.com/user/emails",
            headers={"Authorization": f"token {gh_access_token}"},
        )
    gh_user   = user_resp.json()
    gh_emails = email_resp.json()

    primary_email = None
    if isinstance(gh_emails, list):
        for e in gh_emails:
            if e.get("primary") and e.get("verified"):
                primary_email = e["email"]
                break

    # Upsert user
    user = db.query(User).filter(User.github_id == str(gh_user["id"])).first()
    if not user:
        user = User(
            id=uuid.uuid4(),
            github_id=str(gh_user["id"]),
            username=gh_user.get("login", ""),
            email=primary_email,
            avatar_url=gh_user.get("avatar_url"),
            role="analyst",
            is_active=True,
        )
        db.add(user)

    user.username      = gh_user.get("login", user.username)
    user.email         = primary_email or user.email
    user.avatar_url    = gh_user.get("avatar_url", user.avatar_url)
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)

    # Issue tokens
    access_token  = create_access_token(str(user.id), user.role)
    refresh_token = create_refresh_token(str(user.id))

    rt = RefreshToken(
        id=uuid.uuid4(),
        user_id=user.id,
        token=refresh_token,
        expires_at=refresh_token_expiry(),
    )
    db.add(rt)
    db.commit()

    # CLI flow — redirect to local callback server
    if is_cli and cli_port:
        return RedirectResponse(
            f"http://localhost:{cli_port}/callback"
            f"?access_token={access_token}&refresh_token={refresh_token}"
        )

    # Web flow — set HTTP-only cookies and redirect to dashboard
    web_response = RedirectResponse(url=f"{FRONTEND_URL}/dashboard")
    web_response.set_cookie("access_token",  access_token,  httponly=True, samesite="lax", max_age=180)
    web_response.set_cookie("refresh_token", refresh_token, httponly=True, samesite="lax", max_age=300)
    return web_response


# ── POST /auth/refresh ────────────────────────────────────────────────────────

@router.post("/refresh", response_model=TokenResponse)
def refresh_tokens(
    payload: RefreshRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    import jwt as pyjwt

    try:
        data = decode_token(payload.refresh_token)
    except pyjwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Refresh token expired")
    except pyjwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    if data.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid token type")

    rt = db.query(RefreshToken).filter(
        RefreshToken.token == payload.refresh_token,
        RefreshToken.is_revoked == False,
    ).first()
    if not rt:
        raise HTTPException(status_code=401, detail="Refresh token revoked or not found")

    # Invalidate old token immediately
    rt.is_revoked = True
    db.commit()

    user = db.query(User).filter(User.id == data["sub"]).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=403, detail="Account disabled")

    # Issue new pair
    new_access  = create_access_token(str(user.id), user.role)
    new_refresh = create_refresh_token(str(user.id))

    new_rt = RefreshToken(
        id=uuid.uuid4(),
        user_id=user.id,
        token=new_refresh,
        expires_at=refresh_token_expiry(),
    )
    db.add(new_rt)
    db.commit()

    return {"status": "success", "access_token": new_access, "refresh_token": new_refresh}


# ── POST /auth/logout ─────────────────────────────────────────────────────────

@router.post("/logout")
def logout(
    payload: RefreshRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    rt = db.query(RefreshToken).filter(RefreshToken.token == payload.refresh_token).first()
    if rt:
        rt.is_revoked = True
        db.commit()

    response.delete_cookie("access_token")
    response.delete_cookie("refresh_token")
    return {"status": "success", "message": "Logged out"}


# ── GET /auth/me ──────────────────────────────────────────────────────────────

@router.get("/me", response_model=MeResponse)
def me(current_user: User = Depends(get_current_user)):
    return {"status": "success", "data": current_user}
