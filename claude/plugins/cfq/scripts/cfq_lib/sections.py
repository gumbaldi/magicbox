"""Fence-aware Markdown section splitting, shared by every place that cuts a file at "## " lines.

Fence rule: a line whose stripped text starts with three or more backticks opens a fenced code
block (an info string may follow, any indent). It closes at the first later line whose stripped
text consists only of backticks and is at least as long as the opening run, so a four-backtick
fence can contain three-backtick lines. An unterminated fence runs to the end of the text. Tilde
fences are not fences. Opening and closing marker lines count as inside the fence.
"""

import re

H2_RE = re.compile(r"^##\s+(.*)$", re.M)


def fence_flags(lines):
    """Return one bool per line: True when the line lies inside a fenced code block."""
    flags = []
    open_len = 0
    for line in lines:
        stripped = line.strip()
        if open_len:
            flags.append(True)
            if stripped and set(stripped) == {"`"} and len(stripped) >= open_len:
                open_len = 0
            continue
        run = len(stripped) - len(stripped.lstrip("`"))
        if run >= 3:
            open_len = run
            flags.append(True)
        else:
            flags.append(False)
    return flags


def h2_matches(text):
    """Return the `## ` heading matches of text that are not inside a fenced code block."""
    flags = fence_flags(text.split("\n"))
    return [m for m in H2_RE.finditer(text) if not flags[text.count("\n", 0, m.start())]]
