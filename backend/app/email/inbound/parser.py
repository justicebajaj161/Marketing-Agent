"""Inbound email parser.

Two responsibilities:
    1. Extract a clean plain-text body from a Gmail message payload (which is
       MIME-tree shaped with base64url-encoded parts).
    2. Strip the quoted-reply tail so the agent doesn't re-process old text.

The quoted-reply detection is heuristic — Gmail/Outlook clients use different
markers. We cover the common ones and bail out fast if none match.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass


@dataclass
class ParsedEmail:
    gmail_message_id: str
    gmail_thread_id: str
    sender: str           # bare email address
    sender_name: str | None
    recipient: str        # the To: address (bare email)
    subject: str | None
    body_text: str        # cleaned, quoted-reply stripped
    body_raw: str         # original plain-text body (or html-converted) before stripping
    rfc_message_id: str | None  # this message's own RFC 2822 Message-ID
    in_reply_to: str | None
    references: str | None


# ---- header helpers ----


def _decode_base64url(data: str) -> bytes:
    pad = 4 - (len(data) % 4)
    if pad and pad != 4:
        data = data + "=" * pad
    return base64.urlsafe_b64decode(data)


def _header(headers: list[dict], name: str) -> str | None:
    target = name.lower()
    for h in headers:
        if h.get("name", "").lower() == target:
            return h.get("value")
    return None


_EMAIL_RE = re.compile(r"<([^>]+)>")


def _extract_email(value: str | None) -> tuple[str, str | None]:
    """Returns (bare_email, display_name_or_None)."""
    if not value:
        return ("", None)
    m = _EMAIL_RE.search(value)
    if m:
        bare = m.group(1).strip()
        name = value[: m.start()].strip().strip('"').strip()
        return (bare, name or None)
    return (value.strip(), None)


# ---- body extraction ----


def _walk_for_text(part: dict) -> str | None:
    """DFS for the first text/plain part with non-empty data. Falls back to text/html."""

    mime = part.get("mimeType", "")
    body = part.get("body", {}) or {}
    data = body.get("data")
    parts = part.get("parts", []) or []

    if mime == "text/plain" and data:
        try:
            return _decode_base64url(data).decode("utf-8", errors="replace")
        except Exception:
            return None

    for sub in parts:
        text = _walk_for_text(sub)
        if text:
            return text

    if mime == "text/html" and data:
        try:
            html = _decode_base64url(data).decode("utf-8", errors="replace")
            return _strip_html_to_text(html)
        except Exception:
            return None

    return None


_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html_to_text(html: str) -> str:
    # Crude but adequate: strip tags, decode common entities, collapse whitespace.
    text = _TAG_RE.sub(" ", html)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
    )
    text = re.sub(r"\s+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---- quoted-reply stripping ----

_QUOTE_PATTERNS = [
    # "On Tue, Mar 5, 2024 at 10:23 PM Justice <a@b.com> wrote:"
    re.compile(r"\nOn\s.+\swrote:\s*\n", flags=re.IGNORECASE),
    # Outlook: "From: ... Sent: ... To: ..."
    re.compile(r"\n-{2,}\s*Original Message\s*-{2,}\n", flags=re.IGNORECASE),
    re.compile(r"\nFrom:\s.+\nSent:\s.+\nTo:\s.+\n", flags=re.IGNORECASE),
    # Lines that begin with ">"
    re.compile(r"\n(?:>.*\n)+", flags=re.IGNORECASE),
]


def strip_quoted_reply(text: str) -> str:
    if not text:
        return ""
    earliest: int | None = None
    for pat in _QUOTE_PATTERNS:
        m = pat.search(text)
        if m:
            idx = m.start()
            earliest = idx if earliest is None else min(earliest, idx)
    cleaned = text if earliest is None else text[:earliest]
    # Trim trailing signatures of the form "\n--\n..."
    cleaned = re.sub(r"\n-- \n.*$", "", cleaned, flags=re.DOTALL)
    return cleaned.strip()


# ---- public API ----


def parse_gmail_message(msg: dict) -> ParsedEmail:
    """msg is a full Gmail API message resource (format=full)."""
    payload = msg.get("payload", {}) or {}
    headers = payload.get("headers", []) or []

    raw_body = _walk_for_text(payload) or ""
    body_text = strip_quoted_reply(raw_body)

    from_value = _header(headers, "From")
    to_value = _header(headers, "To") or _header(headers, "Delivered-To") or ""
    sender, sender_name = _extract_email(from_value)
    recipient, _ = _extract_email(to_value)

    return ParsedEmail(
        gmail_message_id=msg["id"],
        gmail_thread_id=msg["threadId"],
        sender=sender,
        sender_name=sender_name,
        recipient=recipient,
        subject=_header(headers, "Subject"),
        body_text=body_text,
        body_raw=raw_body,
        rfc_message_id=_header(headers, "Message-Id") or _header(headers, "Message-ID"),
        in_reply_to=_header(headers, "In-Reply-To"),
        references=_header(headers, "References"),
    )


_MSGID_RE = re.compile(r"<[^<>\s]+@[^<>\s]+>")


def extract_first_msgid(value: str | None) -> str | None:
    """Pull the first <local@host> token from an In-Reply-To/References header value."""
    if not value:
        return None
    m = _MSGID_RE.search(value)
    return m.group(0) if m else None
