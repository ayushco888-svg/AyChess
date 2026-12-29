"""Small language helpers shared by the coach brain and the grade explainer.

The board facts write pieces together with their square ("your knight on g6
forks the opponent's queen on b7 and rook on f8").  That is exact, but a
coach note does not need a square every time.  ``plain`` drops the
"on <square>" parts so the text reads like simple chess talk:

    "your knight on g6 forks the opponent's rook on f8"
    -> "your knight forks the opponent's rook"
"""
from __future__ import annotations

import re

_ON_SQUARE_RE = re.compile(r"\s+on\s+[a-h][1-8]\b")
_ON_TWO_RE = re.compile(r"\s+on\s+[a-h][1-8]\s+and\s+[a-h][1-8]\b")
_LEFT_SQUARE_RE = re.compile(r"\bleft\s+[a-h][1-8]\s+and\s+")


def plain(text: object) -> str:
    """Drop unneeded square names from a fact text and tidy the spaces."""
    t = str(text or "")
    t = _LEFT_SQUARE_RE.sub("", t)
    t = _ON_TWO_RE.sub("", t)
    t = _ON_SQUARE_RE.sub("", t)
    t = re.sub(r"\s+", " ", t).strip()
    # Tidy a few leftovers that the removal can create.
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"(?<!,) and no piece defends it", ", and no piece defends it", t)
    t = t.replace(", ,", ",")
    return t
