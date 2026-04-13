"""Folder watcher status endpoint."""

from fastapi import APIRouter

from chaos_capture.api.dependencies import get_folder_watcher

router = APIRouter(prefix="/api/watcher", tags=["watcher"])


@router.get("/status")
def watcher_status():
    return get_folder_watcher().status()
