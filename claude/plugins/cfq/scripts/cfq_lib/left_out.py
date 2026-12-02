"""Markers of a planned CLAUDE.md edit the worker left out, shared by the worker and the tester."""

EDIT_PREFIX = "CLAUDE.md edit left out:"
SKIP_REASON_PREFIX = "depends on the left-out CLAUDE.md edit"


def parse_deviation(text):
    """`{"path", "where"}` of a `CLAUDE.md edit left out:` deviation, else None."""
    if not isinstance(text, str) or not text.startswith(EDIT_PREFIX):
        return None
    pieces = text[len(EDIT_PREFIX):].split(" — ")
    where = ""
    for piece in pieces[1:]:
        if piece.strip().startswith("where:"):
            where = piece.strip()[len("where:"):].strip()
            break
    return {"path": pieces[0].strip(), "where": where}
