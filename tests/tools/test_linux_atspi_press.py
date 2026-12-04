"""The external AT-SPI helper can select controls with live-count names."""

from tools.linux_atspi_press import found


class _State:
    def contains(self, _wanted: object) -> bool:
        return True


class _Node:
    def __init__(self, name: str, role: str, *children: "_Node") -> None:
        self.name = name
        self._role = role
        self._children = children

    def __iter__(self):
        return iter(self._children)

    def getRoleName(self) -> str:
        return self._role

    def getState(self) -> _State:
        return _State()


class _Atspi:
    STATE_SHOWING = object()


def test_found_matches_a_page_tab_with_an_appended_count_by_prefix() -> None:
    tab = _Node("Saved words (12)", "page tab")
    root = _Node("Polyglotic", "application", tab)

    assert found(_Atspi(), root, ["Saved words"], {"page tab"}, prefix=True) == [
        (tab, True)
    ]
    assert found(_Atspi(), root, ["Saved words"], {"page tab"}) == []
