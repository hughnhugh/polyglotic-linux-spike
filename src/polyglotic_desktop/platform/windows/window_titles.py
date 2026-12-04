"""An app's window titles on Windows, for History's call test only
(polyglotic-hq 1027, 1028 item 10): a browser whose title names a call site
keeps its lines only on the learner's Keep.

A title is read on this PC and only matched against the call-site list in
memory: never stored, logged or sent. `titles_of` takes the app list's
process id (`PlayingApp.process_id`: a browser's main process, which owns
its windows) and gives each visible top-level window's title - a browser
window's is its open tab's. None if Windows wouldn't list the windows.
"""

import ctypes
from ctypes import wintypes

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_EACH_WINDOW = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_EACH_WINDOW, wintypes.LPARAM]
_user32.EnumWindows.restype = wintypes.BOOL
_user32.GetWindowThreadProcessId.argtypes = [
    wintypes.HWND,
    ctypes.POINTER(wintypes.DWORD),
]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsWindowVisible.restype = wintypes.BOOL
_user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
_user32.GetWindowTextLengthW.restype = ctypes.c_int
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.restype = ctypes.c_int


def titles_of(process_id: int) -> tuple[str, ...] | None:
    """The titles of the visible top-level windows of `process_id`."""
    found: list[str] = []

    def each(window: int, _parameter: int) -> bool:
        owner = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value != process_id or not _user32.IsWindowVisible(window):
            return True
        length = _user32.GetWindowTextLengthW(window)
        if length > 0:
            text = ctypes.create_unicode_buffer(length + 1)
            if _user32.GetWindowTextW(window, text, length + 1):
                found.append(text.value)
        return True

    if not _user32.EnumWindows(_EACH_WINDOW(each), 0):
        return None
    return tuple(found)
