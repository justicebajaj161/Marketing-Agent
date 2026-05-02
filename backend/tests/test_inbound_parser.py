"""Quoted-reply stripping + Gmail message parsing."""

from __future__ import annotations

import base64

from app.email.inbound.parser import parse_gmail_message, strip_quoted_reply


def test_strip_quoted_reply_handles_gmail_on_wrote():
    body = (
        "Sounds good — happy to chat Tuesday at 10am.\n"
        "\n"
        "On Mon, May 4, 2026 at 10:23 AM Justice <justice@example.com> wrote:\n"
        "> Want to grab a quick call this week?\n"
        "> Tue 10am or Wed 2pm work?\n"
    )
    cleaned = strip_quoted_reply(body)
    assert "Sounds good" in cleaned
    assert "wrote:" not in cleaned
    assert "Want to grab" not in cleaned


def test_strip_quoted_reply_handles_outlook_marker():
    body = (
        "Yes, let's do Wednesday.\n"
        "\n"
        "----- Original Message -----\n"
        "From: Justice\n"
        "Sent: Mon\n"
        "To: Priya\n"
        "Subject: chat?\n"
    )
    cleaned = strip_quoted_reply(body)
    assert "Yes, let's do Wednesday." in cleaned
    assert "Original Message" not in cleaned


def test_strip_quoted_reply_handles_gt_quotes():
    body = "OK that works.\n\n> earlier text\n> more earlier text\n"
    cleaned = strip_quoted_reply(body)
    assert cleaned.startswith("OK that works.")
    assert "earlier text" not in cleaned


def test_strip_signature_dash_dash():
    body = "Sounds great.\n-- \nJustice\nSenior Designer"
    cleaned = strip_quoted_reply(body)
    assert cleaned == "Sounds great."


def _b64(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode("utf-8")).decode("ascii").rstrip("=")


def test_parse_gmail_message_extracts_text_and_headers():
    msg = {
        "id": "abc123",
        "threadId": "thread-xyz",
        "payload": {
            "headers": [
                {"name": "From", "value": "Priya Kapoor <priya@example.com>"},
                {"name": "To", "value": "agent@example.com"},
                {"name": "Subject", "value": "Re: Quick question"},
                {"name": "In-Reply-To", "value": "<earlier@msg.id>"},
            ],
            "mimeType": "multipart/alternative",
            "parts": [
                {
                    "mimeType": "text/plain",
                    "body": {"data": _b64("Sure, $4500 works for me. — Priya")},
                },
                {
                    "mimeType": "text/html",
                    "body": {"data": _b64("<p>Sure, $4500 works for me. — Priya</p>")},
                },
            ],
        },
    }
    parsed = parse_gmail_message(msg)
    assert parsed.gmail_message_id == "abc123"
    assert parsed.gmail_thread_id == "thread-xyz"
    assert parsed.sender == "priya@example.com"
    assert parsed.sender_name == "Priya Kapoor"
    assert parsed.recipient == "agent@example.com"
    assert "$4500" in parsed.body_text
    assert parsed.in_reply_to == "<earlier@msg.id>"
