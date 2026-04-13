from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from chaos_brain.api.routes.classify import router as classify_router
from chaos_brain.api.routes.health import router as health_router
from chaos_brain.api.routes.meetings import router as meetings_router
from chaos_brain.api.routes.memory import router as memory_router
from chaos_brain.api.routes.next_action import router as next_action_router
from chaos_brain.api.routes.review import router as review_router
from chaos_brain.api.routes.settings import router as settings_router
from chaos_brain.api.routes.tasks import router as tasks_router


def create_app() -> FastAPI:
    app = FastAPI(title="CHA_OS Brain", version="0.0.1")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    app.include_router(classify_router)
    app.include_router(review_router)
    app.include_router(next_action_router)
    app.include_router(settings_router)
    app.include_router(meetings_router)
    app.include_router(memory_router)
    app.include_router(tasks_router)
    return app
