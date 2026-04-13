from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from chaos_capture.api.dependencies import get_db
from chaos_capture.domain.capture_item import ShoppingItem
from chaos_capture.storage.sqlite import Database

router = APIRouter(prefix="/api/shopping-items", tags=["shopping"])


class CreateShoppingItemRequest(BaseModel):
    name: str
    quantity: str | None = None
    store: str | None = None
    notes: str | None = None
    sourceCaptureId: str | None = None


@router.get("", response_model=list[ShoppingItem])
def list_shopping_items(db: Database = Depends(get_db)) -> list[ShoppingItem]:
    return db.list_shopping_items()


@router.get("/{item_id}", response_model=ShoppingItem)
def get_shopping_item(item_id: str, db: Database = Depends(get_db)) -> ShoppingItem:
    item = db.get_shopping_item(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Shopping item not found")
    return item


@router.post("", response_model=ShoppingItem)
def create_shopping_item(payload: CreateShoppingItemRequest, db: Database = Depends(get_db)) -> ShoppingItem:
    return db.create_shopping_item(
        name=payload.name.strip(),
        quantity=payload.quantity,
        store=payload.store,
        notes=payload.notes,
        source_capture_id=payload.sourceCaptureId,
    )


@router.post("/{item_id}/toggle")
def toggle_shopping_item(item_id: str, db: Database = Depends(get_db)) -> dict:
    if not db.toggle_shopping_item(item_id):
        raise HTTPException(status_code=404, detail="Shopping item not found")
    return {"ok": True}


@router.delete("/{item_id}")
def delete_shopping_item(item_id: str, db: Database = Depends(get_db)) -> dict:
    if not db.delete_shopping_item(item_id):
        raise HTTPException(status_code=404, detail="Shopping item not found")
    return {"ok": True}
