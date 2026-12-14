"""Markers of a planned CLAUDE.md edit the worker left out, shared by the worker and the tester."""

EDIT_PREFIX = "CLAUDE.md edit left out:"
SKIP_REASON_PREFIX = "depends on the left-out CLAUDE.md edit"


def parse_deviation(text):
    """`{"path", "where", "step"}` of a `CLAUDE.md edit left out:` deviation, else None.

    `step` is the number of the plan step that holds the edit, `None` when the text names none."""
    if not isinstance(text, str) or not text.startswith(EDIT_PREFIX):
        return None
    pieces = text[len(EDIT_PREFIX):].split(" — ")
    where = ""
    step = None
    for piece in pieces[1:]:
        piece = piece.strip()
        if piece.startswith("old:"):
            break
        if piece.startswith("where:"):
            where = piece[len("where:"):].strip()
        elif piece.startswith("step:"):
            number = piece[len("step:"):].strip()
            if number.isascii() and number.isdigit():
                step = int(number)
    return {"path": pieces[0].strip(), "where": where, "step": step}
