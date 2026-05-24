"""Minimal cookie-session auth — single shared operator credential.

For a NOC tool behind the ISP's VPN/firewall this is fine. Swap for real SSO
later if multiple operators need individual audit trails.
"""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Cookie, HTTPException, Request, status

from app.config import settings


COOKIE_NAME = "turnup-session"


def login_required(request: Request) -> None:
    """FastAPI dependency: raise 401 / redirect to /login if no valid session."""
    cookie = request.cookies.get(COOKIE_NAME, "")
    if not _valid_session(cookie):
        raise HTTPException(
            status_code=status.HTTP_303_SEE_OTHER,
            headers={"Location": "/login"},
        )


def _valid_session(cookie_value: str) -> bool:
    return hmac.compare_digest(cookie_value, settings.session_secret)


def check_login(username: str, password: str) -> bool:
    return (
        hmac.compare_digest(username, settings.operator_username)
        and hmac.compare_digest(password, settings.operator_password)
    )


def session_cookie_value() -> str:
    return settings.session_secret
