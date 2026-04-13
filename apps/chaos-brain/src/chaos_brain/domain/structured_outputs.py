from pydantic import BaseModel, Field


class SuggestedTask(BaseModel):
    title: str
    dueHint: str | None = None
    notes: str | None = None


class SuggestedShoppingItem(BaseModel):
    name: str
    quantity: str | None = None
    store: str | None = None
    notes: str | None = None


class SuggestedNote(BaseModel):
    title: str
    content: str


class ClassificationResult(BaseModel):
    captureId: str
    classification: str
    confidence: float
    summary: str
    suggestedTasks: list[SuggestedTask] = Field(default_factory=list)
    suggestedShoppingItems: list[SuggestedShoppingItem] = Field(default_factory=list)
    suggestedNotes: list[SuggestedNote] = Field(default_factory=list)
