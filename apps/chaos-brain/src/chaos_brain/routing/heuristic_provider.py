"""The original keyword-matching classifier, wrapped as an AIProvider for fallback use."""
from __future__ import annotations

import json
import re

from chaos_brain.routing.base_provider import AIProvider


SHOPPING_WORDS = {
    "buy", "milk", "bread", "cheese", "eggs", "butter", "dog food", "cat food",
    "groceries", "shopping", "dishwasher tablets", "toothpaste", "shampoo", "coffee",
}
TASK_WORDS = {
    "call", "book", "email", "send", "pay", "finish", "fix", "schedule",
    "remember", "remind", "reply", "do", "prepare", "renew",
}
IDEA_WORDS = {"idea", "maybe", "build", "design", "plan", "think", "someday"}
DUE_HINT_WORDS = ["today", "tomorrow", "tonight", "this weekend", "next week"]
LISTEN_DEPLETION_PATTERNS = [
    r"\brunning low on\b",
    r"\bout of\b",
    r"\bneed more\b",
    r"\bbuy more\b",
    r"\bneed to buy\b",
    r"\bfinished\b",
    r"\bempty\b",
]
LISTEN_SUFFICIENCY_PATTERNS = [
    r"\bstill have\b",
    r"\benough\b",
    r"\bplenty of\b",
    r"\ball good for\b",
]
LISTEN_TASK_PREFIXES = [
    "don't forget to ",
    "dont forget to ",
    "don't forget ",
    "dont forget ",
    "remember to ",
    "remember ",
    "need to ",
]


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def _extract_due_hint(text: str) -> str | None:
    lower = text.lower()
    for hint in DUE_HINT_WORDS:
        if hint in lower:
            return hint
    return None


def _extract_prompt_text(user_message: str) -> str:
    for marker in ("Listen session transcript:\n", "Raw capture text:\n", "Text:\n"):
        if marker in user_message:
            return user_message.split(marker, 1)[1]
    return user_message


def _is_listen_mode(system_prompt: str, user_message: str) -> bool:
    marker_text = f"{system_prompt}\n{user_message}".lower()
    return "listen mode" in marker_text or "listen session transcript" in marker_text


def _split_listen_fragments(text: str) -> list[str]:
    raw_parts = re.split(r"[\n\r]+|[.!?]+", text)
    return [part.strip(" -\t") for part in raw_parts if part.strip()]


def _looks_like_sufficiency(fragment: str) -> bool:
    lower = fragment.lower()
    return any(re.search(pattern, lower) for pattern in LISTEN_SUFFICIENCY_PATTERNS) and not any(
        re.search(pattern, lower) for pattern in LISTEN_DEPLETION_PATTERNS
    )


def _looks_like_task(fragment: str) -> bool:
    lower = fragment.lower()
    if any(lower.startswith(prefix) for prefix in LISTEN_TASK_PREFIXES):
        return True
    return any(word in lower for word in TASK_WORDS)


def _looks_like_shopping(fragment: str) -> bool:
    lower = fragment.lower()
    if any(re.search(pattern, lower) for pattern in LISTEN_DEPLETION_PATTERNS):
        return True
    return any(word in lower for word in SHOPPING_WORDS) and "need" in lower


def _extract_listen_item_name(fragment: str) -> str:
    lower = fragment.lower().strip()
    patterns = [
        r"enough (?P<item>.+?)(?: for| but|$)",
        r"still have (?P<item>.+?)(?: for| but|$)",
        r"running low on (?P<item>.+)$",
        r"out of (?P<item>.+)$",
        r"need more (?P<item>.+)$",
        r"buy more (?P<item>.+)$",
        r"need to buy (?P<item>.+)$",
        r"(?P<item>.+?) (?:are|is) finished$",
        r"(?P<item>.+?) finished$",
        r"(?P<item>.+?) (?:are|is) empty$",
    ]
    for pattern in patterns:
        match = re.search(pattern, lower)
        if not match:
            continue
        item = match.group("item").strip(" .")
        item = re.sub(r"\b(for|this|week|next)\b.*$", "", item).strip(" .")
        return item.title() if item else fragment.title()

    cleaned = re.sub(
        r"^(we still have|there is|there are|we have|buy|get|grab|need|remember)\s+",
        "",
        lower,
    ).strip(" .")
    cleaned = re.sub(r"\b(next week|this week|tomorrow|tonight)\b", "", cleaned).strip(" .")
    return (cleaned or fragment).title()


def _extract_listen_item_notes(fragment: str) -> str | None:
    details: list[str] = []
    lower = fragment.lower()
    for hint in DUE_HINT_WORDS:
        if hint in lower:
            details.append(hint.capitalize() + ".")
    if "running low" in lower:
        details.append("Running low.")
    if "finished" in lower or "empty" in lower or "out of" in lower:
        details.append("Fully depleted.")
    if "need more" in lower or "buy more" in lower:
        details.append("Needs replenishment.")
    if not details:
        return None
    return " ".join(dict.fromkeys(details))


def _extract_listen_task_title(fragment: str) -> str:
    cleaned = fragment.strip()
    lower = cleaned.lower()
    for prefix in LISTEN_TASK_PREFIXES:
        if lower.startswith(prefix):
            cleaned = cleaned[len(prefix):]
            break
    cleaned = cleaned.strip(" .")
    if not cleaned:
        cleaned = fragment.strip(" .")
    if cleaned:
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned[:120]


def _listen_summary(tasks: list[dict], shopping: list[dict], cleaned: str) -> str:
    if tasks and shopping:
        return f"{tasks[0]['title']} and buy {shopping[0]['name'].lower()}."
    if tasks:
        return f"Listen Mode captured an action: {tasks[0]['title']}."
    if shopping:
        return f"Listen Mode captured a shopping need: {shopping[0]['name']}."
    return f"Listen Mode captured context but no actionable shopping or task items. {cleaned}"


def _run_listen_mode_classification(text: str) -> str:
    cleaned = _normalize(text)
    tasks: list[dict] = []
    shopping: list[dict] = []

    for fragment in _split_listen_fragments(cleaned):
        if _looks_like_sufficiency(fragment):
            continue
        if _looks_like_shopping(fragment):
            shopping.append(
                {
                    "name": _extract_listen_item_name(fragment),
                    "quantity": None,
                    "store": None,
                    "notes": _extract_listen_item_notes(fragment),
                }
            )
            continue
        if _looks_like_task(fragment):
            tasks.append(
                {
                    "title": _extract_listen_task_title(fragment),
                    "dueHint": _extract_due_hint(fragment),
                    "notes": "Captured during Listen Mode.",
                }
            )

    if tasks and shopping:
        classification = "mixed"
        confidence = 0.91
    elif shopping:
        classification = "shopping"
        confidence = 0.88
    elif tasks:
        classification = "task"
        confidence = 0.84
    else:
        classification = "note"
        confidence = 0.62

    return json.dumps(
        {
            "classification": classification,
            "confidence": confidence,
            "summary": _listen_summary(tasks, shopping, cleaned),
            "suggestedTasks": tasks,
            "suggestedShoppingItems": shopping,
            "suggestedNotes": [],
        }
    )


def _run_default_classification(text: str) -> str:
    cleaned = _normalize(text)
    lower = cleaned.lower()

    shopping_hits = sum(1 for word in SHOPPING_WORDS if word in lower)
    task_hits = sum(1 for word in TASK_WORDS if word in lower)
    idea_hits = sum(1 for word in IDEA_WORDS if word in lower)
    due_hint = _extract_due_hint(lower)

    classification = "note"
    confidence = 0.63
    suggested_tasks = []
    suggested_shopping = []
    suggested_notes = []

    if shopping_hits and task_hits:
        classification = "mixed"
        confidence = 0.91
    elif shopping_hits:
        classification = "shopping"
        confidence = 0.88
    elif task_hits:
        classification = "task"
        confidence = 0.84
    elif idea_hits:
        classification = "note"
        confidence = 0.79

    if classification in {"task", "mixed"}:
        title = cleaned
        for prefix in ["remember to ", "please ", "need to "]:
            if lower.startswith(prefix):
                title = cleaned[len(prefix):]
                break
        suggested_tasks.append({"title": title[:120], "dueHint": due_hint})

    if classification in {"shopping", "mixed"}:
        fragments = re.split(r",| and ", cleaned, flags=re.IGNORECASE)
        for fragment in fragments:
            frag = fragment.strip(" .")
            if not frag:
                continue
            if any(word in frag.lower() for word in SHOPPING_WORDS):
                item_name = re.sub(r"^(buy|get|grab)\s+", "", frag, flags=re.IGNORECASE)
                suggested_shopping.append({"name": item_name[:100]})
        if not suggested_shopping:
            suggested_shopping.append({"name": cleaned[:100]})

    if classification == "note" or idea_hits:
        title = cleaned[:60] + ("..." if len(cleaned) > 60 else "")
        suggested_notes.append({"title": title, "content": cleaned})

    summary_prefix = {
        "task": "This sounds like a task.",
        "shopping": "This sounds like a shopping item.",
        "mixed": "This capture contains both action items and shopping.",
        "note": "This looks like a note or idea.",
    }[classification]

    return json.dumps(
        {
            "classification": classification,
            "confidence": confidence,
            "summary": f"{summary_prefix} {cleaned}",
            "suggestedTasks": suggested_tasks,
            "suggestedShoppingItems": suggested_shopping,
            "suggestedNotes": suggested_notes,
        }
    )


class HeuristicProvider(AIProvider):
    def name(self) -> str:
        return "heuristic"

    def is_available(self) -> bool:
        return True

    def complete(self, system_prompt: str, user_message: str) -> str:
        """Run keyword-based classification and return a JSON string matching ClassificationResult."""
        text = _extract_prompt_text(user_message)
        if _is_listen_mode(system_prompt, user_message):
            return _run_listen_mode_classification(text)
        return _run_default_classification(text)
