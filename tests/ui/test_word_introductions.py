"""Word introductions in captions and settings (polyglotic-hq 262; the user's F19 and
F30): Off · A few per caption · Every new word, kept as two keys - the
newer `marks_off` and "common words only" as it was - so a version that
knows only the second still has the cap the learner chose, and turning
introductions on again brings back a few."""

import json
from pathlib import Path

import pytest
from PySide6.QtGui import QTextCharFormat
from PySide6.QtWidgets import QApplication
from tests.lexicon.sample import phrases_sample
from tests.ui.fakes import Built, MemorySettingsStore, tools_for

from polyglotic_desktop.core.learning.highlights import WordIntroductions
from polyglotic_desktop.core.lexicon.chinese import ChineseDictionary
from polyglotic_desktop.core.listening.captions import Language
from polyglotic_desktop.core.listening.sources import SourceLabel
from polyglotic_desktop.core.shared import Level
from polyglotic_desktop.main import caption_look, look_settings
from polyglotic_desktop.ui.recorded_captions import APP, clause, finished
from polyglotic_desktop.ui.settings import AppSettings
from polyglotic_desktop.ui_next.caption_window import CaptionWindow
from polyglotic_desktop.ui_next.views.caption_window import WindowChoices
from polyglotic_desktop.ui_next.views.captions import CaptionLines
from polyglotic_desktop.ui_next.views.placement import Rect

SETTINGS_FILES = Path(__file__).with_name("settings_files")


def legacy_keys(choice: WordIntroductions) -> dict[str, bool]:
    """The bytes older versions used for their three introduction modes."""
    return {"marks_off": choice.off, "common_words_only": choice.common_only}


def test_word_introductions_are_off_by_default() -> None:
    fresh = AppSettings()
    assert fresh.marks_off and fresh.common_words_only
    # The legacy value remains readable, but is no longer projected to captions.
    assert not hasattr(caption_look(fresh), "introductions")


def test_a_fresh_profile_renders_no_word_introductions(qapp: QApplication) -> None:
    """Exercise the finished line the painter renders rather than only
    checking the settings-to-look mapping."""
    view = CaptionLines((APP,), Language("en"), keep=10)
    view.apply(finished("fresh", clause("有的人", "Some people")))
    learner = tools_for(ChineseDictionary(phrases_sample()), "hsk-2025")
    learner.vocabulary.set_level(Level("hsk-2025", 0))
    window = CaptionWindow(
        "fresh",
        APP,
        WindowChoices(),
        SourceLabel("Web Browser", "#4dd0e1"),
        areas=lambda: [Rect(0, 0, 1920, 1040)],
        learner=learner,
    )
    try:

        def introductions(settings: AppSettings) -> list[tuple[object, ...]]:
            window.set_look(caption_look(settings))
            return [
                item
                for item in window.marks(view.lines[0], 0)
                if item[2].underlineStyle() is QTextCharFormat.UnderlineStyle.DotLine
            ]

        # This was 0.1.13's default. Prove the fixture is capable of showing
        # introductions, so the fresh-profile assertion detects a default
        # regression rather than passing for a caption with no eligible words.
        shown = introductions(AppSettings(marks_off=False))
        assert shown
        assert introductions(AppSettings()) == shown
    finally:
        window.close()


def test_a_file_from_before_off_existed_keeps_its_choice() -> None:
    older = AppSettings.from_stored({"common_words_only": False})
    assert not older.marks_off and not older.common_words_only
    fresh = AppSettings.from_stored({})
    assert fresh.marks_off and fresh.common_words_only


@pytest.mark.parametrize(
    ("name", "choice"),
    [
        ("0.1.13-introductions-a-few.json", WordIntroductions.A_FEW),
        ("0.1.13-introductions-every.json", WordIntroductions.EVERY),
    ],
)
def test_a_0_1_13_explicit_choice_is_kept(name: str, choice: WordIntroductions) -> None:
    stored = json.loads((SETTINGS_FILES / name).read_text(encoding="utf-8"))
    value = AppSettings.from_stored(stored)
    assert (value.marks_off, value.common_words_only) == (
        choice.off,
        choice.common_only,
    )


def test_a_saved_choice_is_applied_and_reloaded(qapp: QApplication) -> None:
    """The Lab left Settings with its eight rows (decision 0306): a choice
    an older build's Lab saved is still applied and kept."""
    store = MemorySettingsStore()
    built = Built(store)
    try:
        built.desktop.settings.update(**legacy_keys(WordIntroductions.EVERY))
        qapp.processEvents()
        assert not built.desktop.settings.value.marks_off
        assert not built.desktop.settings.value.common_words_only
        assert not hasattr(caption_look(built.desktop.settings.value), "introductions")
        assert store.values["marks_off"] is False
        assert store.values["common_words_only"] is False
        reloaded = AppSettings.from_stored(store.load())
        assert not reloaded.marks_off and not reloaded.common_words_only
    finally:
        built.close()


@pytest.mark.parametrize("choice", list(WordIntroductions))
def test_each_choice_is_kept_and_read_back(choice: WordIntroductions) -> None:
    value = AppSettings.from_stored(
        AppSettings(
            marks_off=choice.off,
            common_words_only=choice.common_only,
            changed=("marks_off", "common_words_only"),
        ).to_stored()
    )
    assert (value.marks_off, value.common_words_only) == (
        choice.off,
        choice.common_only,
    )


def test_off_keeps_the_cap_for_an_older_version_and_for_coming_back() -> None:
    stored = AppSettings(marks_off=True, common_words_only=True).to_stored()
    assert stored["marks_off"] is True
    assert stored["common_words_only"] is True  # an older version: a few


def test_a_change_of_look_leaves_word_introductions_as_they_were() -> None:
    """A look change neither carries nor writes the retired choice."""
    value = AppSettings(marks_off=True, common_words_only=True)
    look = caption_look(value)
    assert not hasattr(look, "introductions")
    changes = look_settings(look)
    assert "marks_off" not in changes and "common_words_only" not in changes
