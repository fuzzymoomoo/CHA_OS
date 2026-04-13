from fastapi import APIRouter, Depends

from chaos_capture.api.dependencies import get_db
from chaos_capture.storage.sqlite import Database

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/dashboard")
def get_dashboard(db: Database = Depends(get_db)) -> dict[str, int | str | None]:
    return db.get_dashboard()
