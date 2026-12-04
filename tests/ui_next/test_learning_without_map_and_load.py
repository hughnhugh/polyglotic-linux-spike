"""Learning without the known map and the learning load's card (1872;
polyglotic-hq DECISIONS #301, the founder 2026-12-03: "everything we remove
is reversible anyway", Claude's sign-off 2026-12-04): the page has neither
card; the load itself, its words on the lookup card and every settings key
they used stay, and the vocabulary's chances are what they were.

The helpers here are shared by the tests of what was removed, each adapted
to prove its subject gone and its key kept."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from importlib.util import find_spec
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QWidget
from tests.learning.fakes import Clock, MemoryLearningStore
from tests.lexicon.sample import chinese_sample
from tests.ui.fakes import Built, MemorySettingsStore
from tests.ui.test_main_wiring import ChangingAppList
from tests.ui_next.test_lookup_load import CONTEXT, RANKS, drawn, hear, learner
from tests.ui_next.test_lookup_view import Learner

from polyglotic_desktop.adapters.json_settings import JsonSettingsStore
from polyglotic_desktop.adapters.sqlite_history import history_path
from polyglotic_desktop.core.learning.load import Counting, LoadRules
from polyglotic_desktop.core.learning.vocabulary import Vocabulary
from polyglotic_desktop.core.lexicon.chinese import ChineseDictionary
from polyglotic_desktop.core.shared import EntryFacts, EntryId, WordStatus
from polyglotic_desktop.main import new_interface
from polyglotic_desktop.ui.app import DesktopApp
from polyglotic_desktop.ui_next.lookup_card import LookupCard

RETIRED_CARDS = {"KnownMapCard", "LoadCard", "StageBar", "LoadRows", "MapPicture"}
"""The classes Learning's two cards were made of, by name."""

LOAD_KEYS: dict[str, object] = {
    "learning": "zh",
    "caption_lab": {"load": True},
    "learning_load": {"zh": {"size": 510, "step": 5, "counting": "day"}},
}
"""A learner with the load on and rules of their own: the keys the card
showed and changed, which stay live for the load itself."""


def gone(module: str) -> bool:
    """Whether `module` is no longer in the app."""
    return find_spec(module) is None


@contextmanager
def learning_shown(
    qapp: QApplication, values: dict[str, object] | None = None
) -> Iterator[Built]:
    """The real Hub over `values` (the load on by default), on Learning."""
    built = Built(MemorySettingsStore(dict(LOAD_KEYS if values is None else values)))
    try:
        built.hub.window.go_to("learning")
        built.hub.window.show()
        qapp.processEvents()
        yield built
    finally:
        built.close()


def visible_classes(page: QWidget) -> set[str]:
    """The class names of every widget showing on `page`."""
    return {
        type(child).__name__
        for child in page.findChildren(QWidget)
        if child.isVisibleTo(page)
    }


def assert_load_keys_kept(qapp: QApplication) -> None:
    """Learning opened over the load's keys, and another setting changed:
    the keys are on disk as they were, and the load still follows them."""
    store = MemorySettingsStore(dict(LOAD_KEYS))
    built = Built(store, tools=True)
    try:
        built.hub.window.go_to("learning")
        built.hub.window.show()
        qapp.processEvents()
        built.desktop.settings.update(interface_text_size=110)
        assert store.saves >= 1
        for key in ("caption_lab", "learning_load"):
            assert store.values[key] == LOAD_KEYS[key], key
        assert built.desktop.settings.value.load_rules_for("zh") == LoadRules(
            510, 5, Counting.DAY
        )
        assert not RETIRED_CARDS & visible_classes(built.hub.learning)
    finally:
        built.close()


def test_learning_page_has_no_known_map_and_no_load_card(qapp: QApplication) -> None:
    """The real Learning page, with the load's mode on: neither card."""
    with learning_shown(qapp) as built:
        shown = visible_classes(built.hub.learning)
        assert "LanguageCardView" in shown or "Card" in shown  # the page itself
        assert not RETIRED_CARDS & shown
    assert_load_keys_kept(qapp)


def test_lookup_still_stages_and_checks_words(qapp: QApplication) -> None:
    """The load's words on a word's own card stay (`load_card.stage_text`,
    `check_texts`, `add_text`): drawn by the lookup card."""
    tools = learner()
    hear(tools, "电脑 " * 4)
    shown = LookupCard(tools)
    try:
        shown.model.show("电脑", CONTEXT, pinned=True)
        assert "Orange: heard 1 of 3" in drawn(shown)
        hear(tools, "电脑 " * 8)
        assert {"Ready to check", "I know this", "Not yet"} <= set(drawn(shown))
        shown.model.show("足球", CONTEXT, pinned=True)
        assert "Add to my load" in drawn(shown)
    finally:
        shown.close()


CHANCES_A_WEEK_AGO = [
    ("PARTIAL", 0.6166),
    ("MASTERED", 0.982),
    ("PARTIAL", 0.4041),
    ("PARTIAL", 0.3638),  # set known only since: then as it was
    ("MASTERED", 0.982),
    ("PARTIAL", 0.2966),
]
"""(band, chance to 4 places) of 人, 这个, 电脑, 游戏, 研究, 足球 a week ago,
recorded on release/0.2.0 fd0dc301's code, before 1872's removal."""


def test_vocabulary_chances_unchanged() -> None:
    """The rules the map used for "a week ago" stay for the vocabulary
    (`known_map.statuses_then` on): a fixed learner's chances then, as
    they were before the map went."""
    clock = Clock()
    dictionary = ChineseDictionary(chinese_sample(frequency_ranks=RANKS))

    def facts(entry_id: EntryId, scheme: str) -> EntryFacts | None:
        entry = dictionary.entry(entry_id)
        return entry.facts(scheme) if entry else None

    vocabulary = Vocabulary(
        MemoryLearningStore(), facts, "hsk-2025", clock, placed=dictionary.words_past
    )
    vocabulary.set_known_words(1000)
    tools = Learner(vocabulary, dictionary)
    hear(tools, "电脑 " * 4)
    vocabulary.set_status(tools.lookup("研究")[0].entry_id, WordStatus.KNOWN)
    week_ago = clock()
    clock.advance(days=8)
    vocabulary.set_status(tools.lookup("游戏")[0].entry_id, WordStatus.KNOWN)
    hear(tools, "足球 " * 3)
    words = [
        tools.lookup(w)[0].facts(vocabulary.scheme)
        for w in ("人", "这个", "电脑", "游戏", "研究", "足球")
    ]
    then = vocabulary.chances_as_of(week_ago + timedelta(hours=1)).each(words)
    found = [None if c is None else (c.band.name, round(c.chance, 4)) for c in then]
    assert found == CHANCES_A_WEEK_AGO


OLD_FILE = Path("tools/settings_corpus/files/04_v0_1_5_learning_transcripts.json")
"""A made-up v0.1.5 settings file with Learning's keys (RULES #26, #30)."""

RETIRED_KEYS: dict[str, object] = {
    "learning_load": {
        "zh": {"counting": "day", "limit": 9, "size": 480, "step": 6},
        "ja": {"counting": "session", "size": 120, "step": 2},
    },
    "language_choices": {
        "ja": {"links": "past_known", "links_from": 1500, "window": "unlimited"},
        "zh": {"links": "off", "window": 2000},
    },
    "history_game_notice_seen": True,
}
"""The keys 1872 stops reading or showing, at valid non-default values:
the binding migration rule keeps every one on disk as it was. (Not zh's
"past_known" without a place: polyglotic-hq 555 clears that once from a
file this old, by design, before 1872 as after.)"""


@pytest.fixture
def local_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`history_path()` on every OS, pointed into the test's folder: History's
    database never touches the machine's own."""
    for name in ("LOCALAPPDATA", "XDG_DATA_HOME", "HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    path = history_path()
    assert tmp_path in path.parents
    return path


def test_old_file_with_every_learning_key_loads_and_keeps_them(
    qapp: QApplication, tmp_path: Path, local_data: Path
) -> None:
    """An old file, with the retired keys set and History on, opened in the
    real app (`main.new_interface`) on the real JSON store: Learning and
    History each really shown, another setting changed, and every key is
    byte-for-byte what it was on disk."""
    root = Path(__file__).resolve().parents[2]
    old = json.loads((root / OLD_FILE).read_text(encoding="utf-8"))
    old.update(RETIRED_KEYS)
    old["history_enabled"] = True  # History really present among the pages
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(old, indent=2), encoding="utf-8")
    store = JsonSettingsStore(path)
    desktop = DesktopApp(store, None, ChangingAppList())
    built = new_interface(desktop, store, None, per_app=True)
    try:
        window = built.hub.window
        for page in ("learning", "history"):
            window.go_to(page)
            window.show()
            qapp.processEvents()
            assert window.current == page
            assert window.stack.currentWidget() is window.pages[page]
        desktop.settings.update(interface_text_size=120)
        store.flush()
    finally:
        built.close()
        desktop.close()
        store.close()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["interface_text_size"] == 120  # the file was written
    for key, value in RETIRED_KEYS.items():
        assert json.dumps(saved[key], sort_keys=True) == json.dumps(
            value, sort_keys=True
        ), key
    for key in old.keys() - {"interface_text_size"}:
        assert key in saved, key
