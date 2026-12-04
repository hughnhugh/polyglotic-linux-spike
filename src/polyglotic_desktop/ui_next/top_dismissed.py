"""Rows clipped off a caption window's top stay dismissed across glides
(polyglotic-hq 1400): out of `caption_layout` for its size ceiling.

Holds caption text in what it lays out: never log it.
"""

from dataclasses import replace

from polyglotic_desktop.core.listening.display import RowKind
from polyglotic_desktop.ui_next.caption_layout import LaidLine
from polyglotic_desktop.ui_next.views.captions import Line


def sync_top_dismissed(
    shown: list[tuple[Line, LaidLine, float]],
    top: float,
    foot: float,
    dismissed: set[tuple[int, int, RowKind, int]],
    *,
    gliding: bool,
    record: bool,
) -> None:
    """Keep top-clipped rows and orphan translations dismissed across glides.

    At rest (`not gliding`), drop any translation whose original is clipped
    above `top` (except when the newest caption exceeds the viewport), and when
    `record` is true remember every clipped or dropped row so a subsequent
    glide cannot flash it back when the top clip relaxes to `PAD`.
    """
    if gliding:
        if not dismissed:
            return
        for i, (line, laid, y) in enumerate(shown):
            rows = tuple(
                r
                for r in laid.rows
                if (line.key, r.row.clause, r.row.kind, r.visual_line) not in dismissed
            )
            if len(rows) < len(laid.rows):
                shown[i] = line, replace(laid, rows=rows, link_paint=None), y
        return
    dropped: list[tuple[int, int, RowKind, int]] = []
    for i, (line, laid, y) in enumerate(shown):
        if y >= top:
            continue
        sources = [r for r in laid.rows if r.row.kind is RowKind.ORIGINAL]
        clipped = {r.row.clause for r in sources} - {
            r.row.clause
            for r in sources
            if y + r.top + r.layout.boundingRect().bottom() > top + 0.01
        }
        if i == len(shown) - 1 and laid.height > foot - top:
            clipped.clear()
        rows = tuple(
            r
            for r in laid.rows
            if not (
                r.row.kind is RowKind.TRANSLATION
                and r.row.clause in clipped
                and y + r.top >= top
            )
        )
        if len(rows) < len(laid.rows):
            dropped.extend(
                (line.key, r.row.clause, r.row.kind, r.visual_line)
                for r in laid.rows
                if r not in rows
            )
            shown[i] = line, replace(laid, rows=rows, link_paint=None), y
    if not record:
        return
    keys = {line.key for line, _, _ in shown}
    dismissed -= {k for k in dismissed if k[0] not in keys}
    dismissed.update(dropped)
    for line, laid, y in shown:
        for r in laid.rows:
            if y + r.top + r.layout.boundingRect().bottom() <= top + 0.01:
                dismissed.add((line.key, r.row.clause, r.row.kind, r.visual_line))
