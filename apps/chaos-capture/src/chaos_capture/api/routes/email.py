"""Email configuration and polling endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from chaos_capture.api.dependencies import get_db, get_email_service, get_settings
from chaos_capture.email.email_service import EmailConfig, EmailService
from chaos_capture.settings import Settings
from chaos_capture.storage.sqlite import Database

router = APIRouter(prefix="/api/email", tags=["email"])


class ConfigureRequest(BaseModel):
    username: str
    app_password: str
    poll_interval_minutes: int = 5
    enabled: bool = True
    allowed_senders: list[str] = []


class UpdateFiltersRequest(BaseModel):
    allowed_senders: list[str] = []
    poll_interval_minutes: int | None = None
    enabled: bool | None = None


class StatusResponse(BaseModel):
    configured: bool
    enabled: bool
    username: str | None
    poll_interval_minutes: int
    running: bool
    last_poll: str | None
    last_count: int
    allowed_senders: list[str] = []


@router.get("/status", response_model=StatusResponse)
def email_status(svc: EmailService = Depends(get_email_service)) -> StatusResponse:
    return StatusResponse(**svc.status())


@router.post("/configure")
def configure_email(
    req: ConfigureRequest,
    svc: EmailService = Depends(get_email_service),
) -> dict:
    """Save email credentials and test the connection."""
    ok = svc.test_connection(req.username, req.app_password)
    if not ok:
        raise HTTPException(status_code=400, detail="Could not connect to Gmail. Check username and app password.")

    config = EmailConfig(
        username=req.username,
        app_password=req.app_password,
        poll_interval_minutes=req.poll_interval_minutes,
        enabled=req.enabled,
        allowed_senders=req.allowed_senders,
    )
    svc.save_config(config)
    svc.restart()
    return {"ok": True, "message": f"Connected to {req.username}. Polling every {req.poll_interval_minutes} min."}


@router.patch("/configure")
def update_email_filters(
    req: UpdateFiltersRequest,
    svc: EmailService = Depends(get_email_service),
) -> dict:
    """Update senders/interval/enabled without re-entering credentials."""
    config = svc.load_config()
    if not config:
        raise HTTPException(status_code=404, detail="Email not configured yet.")

    config.allowed_senders = req.allowed_senders
    if req.poll_interval_minutes is not None:
        config.poll_interval_minutes = req.poll_interval_minutes
    if req.enabled is not None:
        config.enabled = req.enabled

    svc.save_config(config)
    svc.restart()
    return {"ok": True, "message": "Email filters updated."}


@router.post("/poll")
def poll_now(svc: EmailService = Depends(get_email_service)) -> dict:
    """Trigger an immediate email poll."""
    count = svc.poll_now()
    return {"ok": True, "new_captures": count}


@router.delete("/configure")
def remove_email(svc: EmailService = Depends(get_email_service)) -> dict:
    """Remove email configuration."""
    svc.stop()
    svc.delete_config()
    return {"ok": True}
