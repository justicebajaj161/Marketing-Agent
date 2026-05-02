"""Gmail API client wrapper.

Responsibilities:
    * OAuth web flow: build_auth_url() / exchange_code() — token persisted to AppState.
    * Authenticated build of `gmail.users()` resource via stored refresh token.
    * Convenience methods: profile(), history_list(), get_message(), list_recent_message_ids().

Design note: Gmail credentials live in `credentials.json` (gitignored, mounted into the
container). The OAuth refresh token is stored in `app_state.gmail_oauth_token` so the
poller can resurrect a session across restarts without re-auth.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.logging import get_logger
from app.settings import get_settings

log = get_logger(__name__)

GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/userinfo.email",
    "openid",
]


def _load_client_config() -> dict[str, Any]:
    s = get_settings()
    creds_path = Path(s.gmail_credentials_path)
    if not creds_path.exists():
        raise FileNotFoundError(
            f"Gmail credentials.json not found at {creds_path}. "
            "Mount the OAuth client config from Google Cloud Console."
        )
    with creds_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _build_flow(state: str | None = None) -> Flow:
    s = get_settings()
    flow = Flow.from_client_config(
        _load_client_config(),
        scopes=GMAIL_SCOPES,
        state=state,
    )
    flow.redirect_uri = s.oauth_callback_url
    return flow


def build_auth_url(state: str) -> str:
    flow = _build_flow(state=state)
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    return auth_url


def exchange_code(*, code: str, state: str | None = None) -> tuple[dict[str, Any], str | None]:
    """Exchange an OAuth code for a token dict + the user's email."""
    flow = _build_flow(state=state)
    flow.fetch_token(code=code)
    creds = flow.credentials
    token_dict = _credentials_to_dict(creds)
    inbox_email = _fetch_email(creds)
    return token_dict, inbox_email


def _credentials_to_dict(creds: Credentials) -> dict[str, Any]:
    return {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": list(creds.scopes or []),
        "expiry": creds.expiry.isoformat() if creds.expiry else None,
    }


def _credentials_from_dict(data: dict[str, Any]) -> Credentials:
    expiry = data.get("expiry")
    creds = Credentials(
        token=data.get("token"),
        refresh_token=data.get("refresh_token"),
        token_uri=data.get("token_uri"),
        client_id=data.get("client_id"),
        client_secret=data.get("client_secret"),
        scopes=data.get("scopes"),
    )
    if expiry:
        from datetime import datetime
        try:
            creds.expiry = datetime.fromisoformat(expiry)
        except ValueError:
            pass
    return creds


def _fetch_email(creds: Credentials) -> str | None:
    """Read the OIDC userinfo endpoint to get the connected Gmail account."""
    try:
        oauth2 = build("oauth2", "v2", credentials=creds, cache_discovery=False)
        info = oauth2.userinfo().get().execute()
        return info.get("email")
    except Exception as e:  # noqa: BLE001
        log.warning("gmail.userinfo.failed", error=str(e))
        return None


# ---------- Authenticated client ----------


class GmailClient:
    """Thin wrapper over `users()` resource. Refreshes the token in-place if needed."""

    def __init__(self, token: dict[str, Any]) -> None:
        self._creds = _credentials_from_dict(token)
        if self._creds.expired and self._creds.refresh_token:
            self._creds.refresh(GoogleRequest())
        self._service = build("gmail", "v1", credentials=self._creds, cache_discovery=False)

    @property
    def credentials_dict(self) -> dict[str, Any]:
        return _credentials_to_dict(self._creds)

    def profile(self) -> dict[str, Any]:
        return self._service.users().getProfile(userId="me").execute()

    def list_recent_message_ids(self, *, q: str = "newer_than:1d", max_results: int = 25) -> list[str]:
        result = self._service.users().messages().list(userId="me", q=q, maxResults=max_results).execute()
        return [m["id"] for m in result.get("messages", [])]

    def get_message(self, message_id: str) -> dict[str, Any]:
        return self._service.users().messages().get(userId="me", id=message_id, format="full").execute()

    def history_list(self, *, start_history_id: str) -> dict[str, Any]:
        try:
            return (
                self._service.users()
                .history()
                .list(
                    userId="me",
                    startHistoryId=start_history_id,
                    historyTypes=["messageAdded"],
                )
                .execute()
            )
        except HttpError as e:
            # 404 = history_id too old (Gmail expires after ~7 days). Caller bootstraps fresh.
            if e.resp.status == 404:
                log.warning("gmail.history.expired", history_id=start_history_id)
                return {"_expired": True}
            raise
