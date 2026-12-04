from polyglotic_desktop.ui_next.views.session_index import (
    MemorySessionIndex,
    ReturnPlace,
    SessionNavigator,
)


def test_saved_navigation_steps_in_session_order_and_wraps() -> None:
    index = MemorySessionIndex((("app", 10), ("app", 20), ("app", 30)), (10, 30))
    navigator = SessionNavigator(index)
    locations = [
        navigator.show(10),
        navigator.next(),
        navigator.next(),
        navigator.previous(),
    ]
    assert all(location is not None for location in locations)
    assert [location.line_key for location in locations if location is not None] == [
        10,
        30,
        10,
        30,
    ]


def test_back_restores_the_same_words_row_and_offset() -> None:
    navigator = SessionNavigator(MemorySessionIndex((("app", 10),), (10,)))
    place = ReturnPlace("sentence-7", 19)
    navigator.show(10, place)
    assert navigator.back() == place
    assert navigator.back() is None


def test_find_only_returns_saved_lines() -> None:
    navigator = SessionNavigator(
        MemorySessionIndex((("app", 10), ("app", 20), ("app", 30)), (10, 30))
    )
    text = {10: "Made up alpha", 20: "Made up beta", 30: "Alpha again"}
    assert [item.line_key for item in navigator.find("alpha", text.__getitem__)] == [
        10,
        30,
    ]
