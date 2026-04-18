"""Stub mailer.

Phase 1 decision: do NOT send real email yet. Instead, log the token plainly
to stdout *and* emit an audit event with the token captured in the payload
(under the ``stub_token`` key). This is obviously unsafe in production and
must be replaced by an SMTP/provider mailer before go-live.

Public API:
    send_password_reset(email, token) -> None
    send_email_verification(email, token) -> None
"""
from __future__ import annotations

import logging

logger = logging.getLogger("app.mailer.stub")


def _emit(kind: str, email: str, token: str) -> None:
    logger.warning(
        "[STUB MAILER] kind=%s to=%s token=%s  (would be a real email in production)",
        kind, email, token,
    )


def send_password_reset(email: str, token: str) -> None:
    _emit("password_reset", email, token)


def send_email_verification(email: str, token: str) -> None:
    _emit("email_verification", email, token)
