"""Each UI test module finishes destroying the Qt objects it made."""

import gc
import weakref

import shiboken6
from PySide6.QtWidgets import QApplication, QWidget
from tests.ui_next.conftest import _destroy_module_widgets


class CaptionWindow(QWidget):
    """The relevant ownership shape without constructing the product window."""


def test_module_cleanup_destroys_caption_windows_before_the_next_event_pump(
    qapp: QApplication,
) -> None:
    before = {id(widget) for widget in qapp.allWidgets()}
    window = CaptionWindow()
    window.show()
    watched = weakref.ref(window)

    _destroy_module_widgets(qapp, before)

    assert not shiboken6.isValid(window)
    del window
    gc.collect()
    assert watched() is None
