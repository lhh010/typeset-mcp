"""Let a list break where a pasted no-break space stops it.

Text pasted from a PDF or a web page often carries U+00A0 where a space was
intended. Between a comma and the next item it is only a separator, but it also
forbids a line break there, so a run of code spans joined with a comma and a
no-break space becomes one unbreakable line that runs off the page. A real Java
textbook had 134 such characters and one line 125pt past the page edge.

Only the ones after a comma are replaced. Between a value and its unit, or
between CJK and a code span, a no-break space is harmless and is kept, since
preventing a break there may be exactly what the author wanted. Raw code is
never touched: it is shown as written.
"""

from __future__ import annotations

import re

NBSP = chr(160)
TICK = chr(96)
_AFTER_COMMA = re.compile("," + NBSP)
# A fence closes with the marker that opened it, and a code span with a run of
# backticks as long as the one that opened it. Named groups say so without
# sharing numbers between the two alternatives.
_TAB = chr(9)
_NEWLINE = chr(10)
_FENCE = (
    "^[ " + _TAB + "]*(?P<fence>" + TICK * 3 + "|~~~)[^" + _NEWLINE + "]*" + _NEWLINE
    + ".*?^[ " + _TAB + "]*(?P=fence)[ " + _TAB + "]*$"
)
_INLINE = (
    "(?P<open>" + TICK + "+)(?!" + TICK + ")[^" + _NEWLINE + "]*?"
    + "(?<!" + TICK + ")(?P=open)(?!" + TICK + ")"
)
_CODE = re.compile("(?:" + _FENCE + "|" + _INLINE + ")", re.MULTILINE | re.DOTALL)


def loosen_lists(markdown: str) -> str:
    """Replace a no-break space after a comma, outside code, with a space."""
    out = []
    pos = 0
    for block in _CODE.finditer(markdown):
        out.append(_AFTER_COMMA.sub(", ", markdown[pos : block.start()]))
        out.append(block.group(0))
        pos = block.end()
    out.append(_AFTER_COMMA.sub(", ", markdown[pos:]))
    return "".join(out)
