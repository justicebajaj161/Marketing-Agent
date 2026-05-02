"""OAuth endpoints for connecting a Gmail account.

Flow:
    GET  /oauth/start    -> redirects to Google's consent screen
    GET  /oauth/callback -> exchanges the code, persists token + inbox email,
                           bootstraps the first historyId, redirects to the dashboard.
"""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_session
from app.db.repositories import AppStateRepository
from app.email.inbound import gmail_client as gmail
from app.logging import get_logger

router = APIRouter(prefix="/oauth", tags=["oauth"])
log = get_logger(__name__)

# In-memory state -> nonce. Single-process is fine; if we ever scale the api process count
# beyond 1 we can move this to Redis. The state value is short-lived (~minutes).
_STATE_REGISTRY: set[str] = set()


@router.get("/start")
async def oauth_start() -> RedirectResponse:
    state = secrets.token_urlsafe(24)
    _STATE_REGISTRY.add(state)
    auth_url = gmail.build_auth_url(state=state)
    log.info("oauth.start", state_prefix=state[:6])
    return RedirectResponse(url=auth_url)


@router.delete("/disconnect")
async def oauth_disconnect(session: AsyncSession = Depends(get_session)) -> dict:
    await AppStateRepository(session).clear_oauth_token()
    await session.commit()
    log.info("oauth.disconnected")
    return {"disconnected": True}


@router.get("/status")
async def oauth_status(session: AsyncSession = Depends(get_session)) -> dict:
    repo = AppStateRepository(session)
    inbox = await repo.get_inbox_email()
    token = await repo.get_oauth_token()
    return {"connected": token is not None, "inbox_email": inbox}


@router.get("/callback")
async def oauth_callback(
    code: str = Query(...),
    state: str = Query(...),
    error: str | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    if error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"OAuth error: {error}")
    if state not in _STATE_REGISTRY:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown OAuth state")
    _STATE_REGISTRY.discard(state)

    token, inbox_email = gmail.exchange_code(code=code, state=state)

    # Bootstrap a fresh historyId so the poller starts watching from "now."
    client = gmail.GmailClient(token=token)
    profile = client.profile()
    history_id = profile.get("historyId")

    repo = AppStateRepository(session)
    await repo.set_oauth_token(client.credentials_dict, inbox_email=inbox_email)
    if history_id:
        await repo.set_history_id(str(history_id))
    await session.commit()

    log.info("oauth.callback.ok", inbox=inbox_email, history_id=history_id)

    body = f"""
    <html>
      <body style="font-family: system-ui, sans-serif; padding: 2rem;">
        <h2>✅ Gmail connected: {inbox_email or "(unknown)"}</h2>
        <p>Watermark history_id: <code>{history_id}</code></p>
        <p><a href="http://localhost:5173/">Open dashboard →</a></p>
      </body>
    </html>
    """
    return HTMLResponse(content=body)
