from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from chaos_capture.api.routes.calendar import router as calendar_router
from chaos_capture.api.routes.captures import router as captures_router
from chaos_capture.api.routes.dashboard import router as dashboard_router
from chaos_capture.api.routes.email import router as email_router
from chaos_capture.api.routes.health import router as health_router
from chaos_capture.api.routes.ingest import router as ingest_router
from chaos_capture.api.routes.meetings import router as meetings_router
from chaos_capture.api.routes.notes import router as notes_router
from chaos_capture.api.routes.shopping import router as shopping_router
from chaos_capture.api.routes.tasks import router as tasks_router
from chaos_capture.api.routes.watcher import router as watcher_router


def create_app() -> FastAPI:
    app = FastAPI(title="CHA_OS Capture", version="0.0.1")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    app.include_router(ingest_router)
    app.include_router(captures_router)
    app.include_router(tasks_router)
    app.include_router(shopping_router)
    app.include_router(notes_router)
    app.include_router(dashboard_router)
    app.include_router(meetings_router)
    app.include_router(email_router)
    app.include_router(calendar_router)
    app.include_router(watcher_router)

    # Kick off background email polling if configured
    @app.on_event("startup")
    async def _start_email() -> None:
        from chaos_capture.api.dependencies import get_email_service
        get_email_service()  # initialises and starts polling thread

    # Start folder watcher for C:\Public\CHA_OS_IN
    @app.on_event("startup")
    async def _start_folder_watcher() -> None:
        from chaos_capture.api.dependencies import get_folder_watcher
        get_folder_watcher().start()

    return app
