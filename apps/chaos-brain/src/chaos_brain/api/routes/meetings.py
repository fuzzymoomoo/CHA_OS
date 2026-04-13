"""Meeting analysis endpoint — takes transcripts, returns tasks + notes."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from chaos_brain.api.dependencies import get_router
from chaos_brain.routing.provider_router import ProviderRouter
from chaos_brain.routing.prompt_loader import load_prompt
from chaos_brain.routing.provider_router import _parse_json, _normalize_task, _normalize_shopping, _normalize_note

router = APIRouter(prefix="/api/meetings", tags=["meetings"])


class AnalyzeRequest(BaseModel):
    title: str
    speaker: str
    mic_transcript: str
    sys_transcript: str


class AnalyzeResponse(BaseModel):
    summary: str
    tasks: list[dict]
    shoppingItems: list[dict]
    notes: list[dict]
    fullTranscript: str


@router.post("/analyze", response_model=AnalyzeResponse)
def analyze_meeting(
    req: AnalyzeRequest,
    ai: ProviderRouter = Depends(get_router),
) -> AnalyzeResponse:
    system_prompt = "You are CHA_OS Brain, an AI assistant for a personal ADHD life management system."
    user_prompt = load_prompt(
        "meeting_notes",
        title=req.title,
        speaker=req.speaker,
        mic_transcript=req.mic_transcript or "(no transcript — mic may not have been recorded)",
        sys_transcript=req.sys_transcript or "(no transcript — system audio may not have been recorded)",
    )

    raw = ai.complete(system_prompt, user_prompt, skip_heuristic=True)

    if not raw:
        # No AI available — return minimal structure
        return AnalyzeResponse(
            summary=f"Meeting: {req.title} with {req.speaker}. (AI analysis unavailable.)",
            tasks=[],
            shoppingItems=[],
            notes=[{"title": "Meeting transcript", "content": f"Me:\n{req.mic_transcript}\n\n{req.speaker}:\n{req.sys_transcript}"}],
            fullTranscript=f"Me:\n{req.mic_transcript}\n\n{req.speaker}:\n{req.sys_transcript}",
        )

    data = _parse_json(raw)

    return AnalyzeResponse(
        summary=data.get("summary", f"Meeting with {req.speaker}."),
        tasks=[{"title": t.title, "dueHint": t.dueHint, "notes": data.get("tasks", [{}])[i].get("notes") if i < len(data.get("tasks", [])) else None}
               for i, t in enumerate(_normalize_task(t) for t in data.get("tasks", []))],
        shoppingItems=[{"name": s.name, "quantity": s.quantity, "store": s.store}
                       for s in (_normalize_shopping(s) for s in data.get("shoppingItems", []))],
        notes=[{"title": n.title, "content": n.content}
               for n in (_normalize_note(n) for n in data.get("notes", []))],
        fullTranscript=data.get("fullTranscript", f"Me:\n{req.mic_transcript}\n\n{req.speaker}:\n{req.sys_transcript}"),
    )
