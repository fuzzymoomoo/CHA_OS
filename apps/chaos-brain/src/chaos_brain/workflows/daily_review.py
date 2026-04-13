def run_daily_review(captures: list[str], tasks: list[str]) -> dict[str, list[str] | str]:
    if not captures and not tasks:
        return {
            "summary": "Quiet day. Either you rested or nothing made it into CHA_OS yet.",
            "topThree": []
        }

    summary = (
        f"You captured {len(captures)} thoughts and currently have {len(tasks)} open tasks. "
        "The goal is not to finish everything; it is to keep the next few steps visible."
    )

    top_three = tasks[:3]
    if len(top_three) < 3:
        extras = [capture for capture in captures[: 3 - len(top_three)] if capture not in top_three]
        top_three.extend(extras)

    return {
        "summary": summary,
        "topThree": top_three,
    }
