"""Caption-window focus activation and line copy helpers (polyglotic-hq 1424).

Kept outside `caption_window.py` so the window stays below its size ceiling
while hover, click-focus and held-selection Ctrl+C share one path.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent, QKeySequence
from PySide6.QtWidgets import QApplication, QWidget

from polyglotic_desktop.core.listening.captions import Language
from polyglotic_desktop.core.listening.display import LIVE_TRAIL
from polyglotic_desktop.ui_next.copying import copied_to_clipboard
from polyglotic_desktop.ui_next.toast import show_toast
from polyglotic_desktop.ui_next.views.captions import CaptionLines, Line


def activate_caption_window(widget: QWidget) -> None:
    """Activate and focus a caption window after an explicit click inside it.

    Uses `QApplication.setActiveWindow` (matching `transcript_window.py`) so
    clicking back onto a caption or joined window activates it even where Qt's
    `activateWindow()` is ignored on passive or offscreen windows.
    """
    QApplication.setActiveWindow(widget.window())
    widget.setFocus(Qt.FocusReason.MouseFocusReason)


def caption_line_text(view: CaptionLines, line: Line) -> str:
    """What hover Copy and Ctrl+C copy: the caption's own words and nothing
    else - no time, speaker or translation."""
    captions = view.captions_of([line])
    if captions:
        said = captions[0].original
        said = (said.removesuffix(LIVE_TRAIL) if line.live else said).strip()
        if said:
            return said
    rows = [
        (row.text.removesuffix(LIVE_TRAIL) if line.live else row.text).strip()
        for row in line.rows
    ]
    return "\n".join(part for part in rows if part)


def copy_line_with_translations(
    owner: QWidget,
    view: CaptionLines,
    finished: Sequence[Line],
    key: int,
    target: Language | None,
    second: Language | None,
) -> None:
    """Copy one finished caption's original text and shown translations."""
    line = next((item for item in finished if item.key == key), None)
    if line is None:
        return
    captions = view.captions_of([line])
    if not captions:
        return
    caption = captions[0]
    rows = [caption.original.strip()]
    languages = [] if target is None else [target]
    if second is not None and second != target:
        languages.append(second)
    for language in languages:
        translated = caption.translation(language)
        if translated and translated.strip() not in rows:
            rows.append(translated.strip())
    text = "\n".join(row for row in rows if row)
    if text:
        QGuiApplication.clipboard().setText(text)
        show_toast(copied_to_clipboard(), owner)


def copy_line_by_key(
    owner: QWidget,
    view: CaptionLines,
    key: int | None,
    *,
    at: QPoint | None = None,
) -> bool:
    """Copy the caption line identified by `key` to the clipboard with a toast."""
    if key is None:
        return False
    line = next((item for item in view.lines if item.key == key), None)
    if line is None:
        return False
    text = caption_line_text(view, line)
    if not text:
        return False
    QGuiApplication.clipboard().setText(text)
    show_toast(copied_to_clipboard(), owner, at)
    return True


def handle_caption_copy_key(
    owner: QWidget,
    event: QKeyEvent,
    *,
    has_selection: bool,
    copy_selection: Callable[[], bool],
    view: CaptionLines,
    hovered_line: int | None,
    clicked_line: int | None,
) -> bool:
    """Handle Ctrl+C on a focused caption window: held selection, else hovered
    line, else the last clicked line."""
    if not event.matches(QKeySequence.StandardKey.Copy) or event.isAutoRepeat():
        return False
    if has_selection and copy_selection():
        return True
    if hovered_line is not None and copy_line_by_key(owner, view, hovered_line):
        return True
    return clicked_line is not None and copy_line_by_key(owner, view, clicked_line)
