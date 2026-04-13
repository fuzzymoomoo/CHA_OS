from pydantic import BaseModel, Field
from typing import Optional


class CaptureItem(BaseModel):
    id: str
    createdAt: str
    sourceType: str
    rawContent: str
    transcript: str
    status: str
    aiType: Optional[str] = None
    aiConfidence: Optional[float] = None
    aiSummary: Optional[str] = None
    tags: list[str] = Field(default_factory=list)
    linkedProjectId: Optional[str] = None


class TaskItem(BaseModel):
    id: str
    createdAt: str
    title: str
    notes: Optional[str] = None
    status: str
    sourceCaptureId: Optional[str] = None
    sourceCaptureIds: list[str] = Field(default_factory=list)
    dueHint: Optional[str] = None
    priority: Optional[str] = None


class TaskDuplicateCandidate(BaseModel):
    task: TaskItem
    score: float
    reason: str


class ShoppingItem(BaseModel):
    id: str
    createdAt: str
    name: str
    quantity: Optional[str] = None
    store: Optional[str] = None
    notes: Optional[str] = None
    checked: bool = False
    sourceCaptureId: Optional[str] = None
    sourceCaptureIds: list[str] = Field(default_factory=list)


class NoteItem(BaseModel):
    id: str
    createdAt: str
    title: str
    content: str
    sourceCaptureId: Optional[str] = None
