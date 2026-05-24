"""HTTP routes for the turn-up wizard."""

from __future__ import annotations

import secrets
import string
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.auth import COOKIE_NAME, check_login, login_required, session_cookie_value
from app.models import PLANS, POPS, TurnupRequest
from app.orchestrator import build_plan, execute_plan


templates = Jinja2Templates(directory="app/templates")
router = APIRouter()


# --- Auth --------------------------------------------------------------------


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("login.html", {"request": request})


@router.post("/login")
def login(
    request: Request,
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
) -> Response:
    if not check_login(username, password):
        return templates.TemplateResponse(
            "login.html", {"request": request, "error": "Invalid credentials"}, status_code=401
        )
    resp = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    resp.set_cookie(COOKIE_NAME, session_cookie_value(), httponly=True, samesite="lax")
    return resp


@router.post("/logout")
def logout() -> Response:
    resp = RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    resp.delete_cookie(COOKIE_NAME)
    return resp


# --- Wizard ------------------------------------------------------------------


@router.get("/", response_class=HTMLResponse, dependencies=[Depends(login_required)])
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "plans": PLANS,
            "pops": POPS,
            "suggested_pppoe": _generate_pppoe_username(),
            "suggested_password": _generate_password(),
        },
    )


@router.post(
    "/api/plan",
    response_class=HTMLResponse,
    dependencies=[Depends(login_required)],
)
def plan_endpoint(request: Request, req: Annotated[TurnupRequest, Form()]) -> HTMLResponse:
    """Build and return a dry-run plan as an HTMX-swappable partial."""
    if req.pop_slug not in POPS:
        raise HTTPException(400, f"unknown PoP: {req.pop_slug}")
    if req.plan_id not in PLANS:
        raise HTTPException(400, f"unknown plan: {req.plan_id}")
    if req.olt not in POPS[req.pop_slug].olts:
        raise HTTPException(400, f"OLT {req.olt} not in PoP {req.pop_slug}")
    plan = build_plan(req)
    return templates.TemplateResponse(
        "_plan.html", {"request": request, "plan": plan}
    )


@router.post(
    "/api/execute",
    response_class=HTMLResponse,
    dependencies=[Depends(login_required)],
)
def execute_endpoint(request: Request, req: Annotated[TurnupRequest, Form()]) -> HTMLResponse:
    plan = execute_plan(build_plan(req))
    return templates.TemplateResponse(
        "_plan.html", {"request": request, "plan": plan, "executed": True}
    )


# --- Helpers -----------------------------------------------------------------


def _generate_pppoe_username() -> str:
    alphabet = string.ascii_lowercase + string.digits
    return "cust-" + "".join(secrets.choice(alphabet) for _ in range(6))


def _generate_password(length: int = 12) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))
