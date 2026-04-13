"""Provider router — tries AI providers in priority order with fallback."""
from __future__ import annotations

import json
import logging
import re
from difflib import SequenceMatcher

from chaos_brain.domain.structured_outputs import (
    ClassificationResult,
    SuggestedNote,
    SuggestedShoppingItem,
    SuggestedTask,
)
from chaos_brain.routing.base_provider import AIProvider
from chaos_brain.routing.prompt_loader import load_prompt

logger = logging.getLogger(__name__)

SIMILARITY_STOPWORDS = {
    "a",
    "an",
    "and",
    "before",
    "for",
    "from",
    "i",
    "my",
    "need",
    "remember",
    "the",
    "to",
}


class ProviderRouter:
    def __init__(self, providers: list[AIProvider]) -> None:
        self.providers = providers

    def get_active_provider(self) -> str | None:
        for p in self.providers:
            if p.is_available():
                return p.name()
        return None

    def get_available_providers(self) -> list[str]:
        return [p.name() for p in self.providers if p.is_available()]

    def complete(self, system_prompt: str, user_message: str, skip_heuristic: bool = False) -> str | None:
        """Try each provider in order. Return the first successful response."""
        errors = []
        for provider in self.providers:
            if not provider.is_available():
                continue
            if skip_heuristic and provider.name() == "heuristic":
                continue
            try:
                logger.info("Trying provider: %s", provider.name())
                result = provider.complete(system_prompt, user_message)
                logger.info("Provider %s succeeded", provider.name())
                return result
            except Exception as exc:
                logger.warning("Provider %s failed: %s", provider.name(), exc)
                errors.append((provider.name(), str(exc)))

        if skip_heuristic:
            return None
        raise RuntimeError(f"All providers failed: {errors}")

    def classify_capture(self, capture_id: str, text: str, *, source_type: str | None = None) -> ClassificationResult:
        listen_mode = source_type == "listen"
        system_prompt = (
            "You are CHA_OS Brain, an AI classifier for Listen Mode in a personal ADHD capture system."
            if listen_mode
            else "You are CHA_OS Brain, an AI classifier for a personal ADHD capture system."
        )
        user_prompt = load_prompt("listen_capture" if listen_mode else "classify_capture", text=text)

        raw = self.complete(system_prompt, user_prompt)
        data = _parse_json(raw)
        suggested_notes = [] if listen_mode else [_normalize_note(n) for n in data.get("suggestedNotes", [])]

        return ClassificationResult(
            captureId=capture_id,
            classification=data.get("classification", "mixed" if listen_mode else "note"),
            confidence=float(data.get("confidence", 0.5)),
            summary=data.get("summary", text[:100]),
            suggestedTasks=[_normalize_task(t) for t in data.get("suggestedTasks", [])],
            suggestedShoppingItems=[_normalize_shopping(s) for s in data.get("suggestedShoppingItems", [])],
            suggestedNotes=suggested_notes,
        )

    def daily_review(self, captures: list[str], tasks: list[str], memory_context: str | None = None) -> dict:
        system_prompt = "You are CHA_OS Brain, an AI assistant for a personal ADHD life management system."
        user_prompt = load_prompt(
            "daily_review",
            captures="\n".join(f"- {c}" for c in captures) or "(none)",
            tasks="\n".join(f"- {t}" for t in tasks) or "(none)",
        )
        if memory_context:
            user_prompt += f"\n\nRelevant memory:\n{memory_context}\n"

        # Skip heuristic — it can only classify, not review
        raw = self.complete(system_prompt, user_prompt, skip_heuristic=True)
        if raw:
            data = _parse_json(raw)
            if data.get("summary"):
                return {
                    "summary": data["summary"],
                    "topThree": data.get("topThree", tasks[:3]),
                }

        # Hardcoded fallback when no AI provider is available
        return _fallback_daily_review(captures, tasks)

    def next_action(self, tasks: list[str], memory_context: str | None = None) -> dict:
        system_prompt = "You are CHA_OS Brain, an AI assistant for a personal ADHD life management system."
        user_prompt = load_prompt(
            "next_action",
            tasks="\n".join(f"- {t}" for t in tasks) or "(none)",
        )
        if memory_context:
            user_prompt += f"\n\nRelevant memory:\n{memory_context}\n"

        # Skip heuristic — it can only classify, not suggest actions
        raw = self.complete(system_prompt, user_prompt, skip_heuristic=True)
        if raw:
            data = _parse_json(raw)
            if data.get("nextAction"):
                return {
                    "nextAction": data["nextAction"],
                    "reason": data.get("reason", ""),
                }

        # Hardcoded fallback
        suggestion = tasks[0] if tasks else None
        return {
            "nextAction": suggestion,
            "reason": "Picked the first visible task to reduce activation energy." if suggestion else "No tasks available yet.",
        }

    def review_task_duplicates(self, focus_task: dict, candidates: list[dict]) -> list[dict]:
        if not candidates:
            return []

        system_prompt = (
            "You are CHA_OS Brain, reviewing whether open tasks are true duplicates or merely related. "
            "Be conservative: only suggest duplicates when the tasks most likely describe the same underlying commitment."
        )
        user_prompt = load_prompt(
            "task_dedupe_review",
            focus_task=json.dumps(focus_task, ensure_ascii=False, indent=2),
            candidates=json.dumps(candidates, ensure_ascii=False, indent=2),
        )

        raw = self.complete(system_prompt, user_prompt, skip_heuristic=True)
        if raw:
            data = _parse_json(raw)
            suggestions = [
                _normalize_duplicate_suggestion(item)
                for item in data.get("suggestions", data.get("duplicates", []))
            ]
            suggestions = [item for item in suggestions if item["taskId"]]
            if suggestions:
                return suggestions

        return _fallback_duplicate_review(focus_task, candidates)


def _normalize_task(t: dict) -> SuggestedTask:
    """Handle field name variations from different LLMs."""
    title = t.get("title") or t.get("taskName") or t.get("task") or "Untitled task"
    due = t.get("dueHint") or t.get("dueDate") or t.get("due") or None
    notes = t.get("notes") or t.get("note") or t.get("context") or t.get("details") or None
    return SuggestedTask(title=title, dueHint=due, notes=notes)


def _normalize_shopping(s: dict) -> SuggestedShoppingItem:
    """Handle field name variations (item vs name, qty vs quantity)."""
    name = s.get("name") or s.get("item") or s.get("itemName") or "Unknown item"
    qty = s.get("quantity") or s.get("qty") or None
    store = s.get("store") or s.get("category") or None
    notes = s.get("notes") or s.get("note") or s.get("details") or None
    return SuggestedShoppingItem(name=name, quantity=qty, store=store, notes=notes)


def _normalize_note(n: dict) -> SuggestedNote:
    """Handle field name variations."""
    title = n.get("title") or n.get("name") or "Untitled note"
    content = n.get("content") or n.get("text") or n.get("body") or ""
    return SuggestedNote(title=title, content=content)


def _normalize_duplicate_suggestion(item: dict) -> dict:
    task_id = item.get("taskId") or item.get("id") or item.get("candidateId") or ""
    confidence = item.get("confidence") or item.get("score") or 0.0
    try:
        confidence_value = float(confidence)
    except (TypeError, ValueError):
        confidence_value = 0.0
    reason = item.get("reason") or item.get("why") or "Suggested as a likely duplicate."
    return {
        "taskId": str(task_id),
        "confidence": max(0.0, min(1.0, confidence_value)),
        "reason": str(reason),
    }


def _parse_json(raw: str) -> dict:
    """Extract and parse JSON from a response that might contain markdown fences or preamble."""
    text = raw.strip()
    # Strip markdown code fences
    if "```" in text:
        lines = text.split("\n")
        in_fence = False
        json_lines = []
        for line in lines:
            if line.strip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                json_lines.append(line)
        if json_lines:
            text = "\n".join(json_lines)

    # Try to find the JSON object
    start = text.find("{")
    end = text.rfind("}") + 1
    if start >= 0 and end > start:
        text = text[start:end]

    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        logger.error("Failed to parse AI response as JSON: %s\nRaw: %s", exc, raw[:500])
        return {}


def _fallback_daily_review(captures: list[str], tasks: list[str]) -> dict:
    if not captures and not tasks:
        return {
            "summary": "Quiet day. Either you rested or nothing made it into CHA_OS yet.",
            "topThree": [],
        }
    summary = (
        f"You captured {len(captures)} thoughts and currently have {len(tasks)} open tasks. "
        "The goal is not to finish everything; it is to keep the next few steps visible."
    )
    top_three = tasks[:3]
    if len(top_three) < 3:
        extras = [c for c in captures[: 3 - len(top_three)] if c not in top_three]
        top_three.extend(extras)
    return {"summary": summary, "topThree": top_three}


def _fallback_duplicate_review(focus_task: dict, candidates: list[dict]) -> list[dict]:
    focus_title = str(focus_task.get("title") or "")
    focus_notes = str(focus_task.get("notes") or "")
    suggestions: list[dict] = []

    for candidate in candidates:
        candidate_id = str(candidate.get("id") or "")
        candidate_title = str(candidate.get("title") or "")
        candidate_notes = str(candidate.get("notes") or "")
        title_ratio = SequenceMatcher(None, _normalize_similarity_text(focus_title), _normalize_similarity_text(candidate_title)).ratio()
        token_overlap = _token_overlap(
            "\n".join(filter(None, [focus_title, focus_notes])),
            "\n".join(filter(None, [candidate_title, candidate_notes])),
        )

        confidence = 0.0
        if title_ratio >= 0.92:
            confidence = 0.9
        elif token_overlap >= 0.7:
            confidence = 0.82
        elif token_overlap >= 0.45 and title_ratio >= 0.55:
            confidence = 0.72

        if confidence < 0.7 or not candidate_id:
            continue

        reason = (
            "Very similar wording and overlapping task focus."
            if title_ratio >= 0.92
            else "Overlapping task context and subject suggest the same underlying commitment."
        )
        suggestions.append(
            {
                "taskId": candidate_id,
                "confidence": confidence,
                "reason": reason,
            }
        )

    suggestions.sort(key=lambda item: item["confidence"], reverse=True)
    return suggestions


def _normalize_similarity_text(value: str) -> str:
    return " ".join(sorted(_similarity_tokens(value)))


def _token_overlap(left_text: str, right_text: str) -> float:
    left = _similarity_tokens(left_text)
    right = _similarity_tokens(right_text)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _similarity_tokens(text: str) -> set[str]:
    tokens = set()
    for raw in re.findall(r"[a-z0-9]+", text.lower()):
        token = _normalize_similarity_token(raw)
        if token and token not in SIMILARITY_STOPWORDS:
            tokens.add(token)
    return tokens


def _normalize_similarity_token(token: str) -> str:
    if token.endswith("ing") and len(token) > 5:
        return token[:-3]
    if token.endswith("ed") and len(token) > 4:
        return token[:-2]
    if token.endswith("al") and len(token) > 5:
        return token[:-2]
    if token.endswith("s") and len(token) > 4 and not token.endswith("ss"):
        return token[:-1]
    return token


# Backwards compatibility: module-level function used by the old classify route
def classify_capture(capture_id: str, text: str, source_type: str | None = None) -> ClassificationResult:
    """Fallback for old code that imports classify_capture directly."""
    from chaos_brain.routing.heuristic_provider import HeuristicProvider

    router = ProviderRouter([HeuristicProvider()])
    return router.classify_capture(capture_id, text, source_type=source_type)
