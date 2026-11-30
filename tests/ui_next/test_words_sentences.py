"""Words' Saved sentences (polyglotic-hq 459; the user, 2026-11-14:
"filtering for a given save word or plain text search, matching on both
original / translation texts"): the search over both sides, the
category and saved-word filters, Show more, Move to and Remove. Offscreen,
the sample dictionary, made-up sentences."""

from time import perf_counter

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QKeyEvent
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionComboBox
from tests.learning.fakes import Clock
from tests.local_zone import local_zone
from tests.ui_next.test_words import act, entry, page, settle, tools, windows_deleted

from polyglotic_desktop.core.learning.lookups import LookupContext
from polyglotic_desktop.core.learning.sentences import SentencePart
from polyglotic_desktop.ports.speaker import Voice
from polyglotic_desktop.ui.learning import LearningTools
from polyglotic_desktop.ui_next import style
from polyglotic_desktop.ui_next.saved_sentences import SHOWN, SentenceRow, found_said
from polyglotic_desktop.ui_next.selection_reading import SelectionReading
from polyglotic_desktop.ui_next.word_speech import WordSpeech
from polyglotic_desktop.ui_next.word_table import Column
from polyglotic_desktop.ui_next.words_page import WordsPage

__all__ = ["page", "tools", "windows_deleted"]  # the fixtures, shared


def save(
    tools: LearningTools,
    original: str,
    translation: str,
    category: str = "saved",
    language: str = "en",
) -> None:
    clock = tools.vocabulary._clock  # the made-up learner's: a second on each
    assert isinstance(clock, Clock)
    clock.advance(seconds=1)
    tools.vocabulary.save_sentence(
        (SentencePart(original, translation, (), "Discord"),),
        original,
        translation,
        category,
        language,
    )


def rows(page: WordsPage) -> list[SentenceRow]:
    card = page.first.sentences
    found = [card.list.itemAt(n).widget() for n in range(card.list.count())]  # type: ignore[union-attr]
    return [r for r in found if isinstance(r, SentenceRow) and not r.isHidden()]


def search(page: WordsPage, text: str) -> None:
    card = page.first.sentences
    card.search.setText(text)
    card._searching.stop()
    card.refresh()
    settle()


def originals(page: WordsPage) -> list[str]:
    return [r.original.text() for r in rows(page)]


class _Speaker:
    """The shared Reader/Speaker port: remembers requests; plays no sound."""

    def __init__(self) -> None:
        self.voice = Voice("zh", "Made-up Mandarin", "zh-CN")
        self.reads: list[tuple[tuple[str, ...], str]] = []
        self.words: list[tuple[str, str]] = []
        self.ended = None
        self.stops = 0

    def voices(self) -> tuple[Voice, ...]:
        return (self.voice,)

    def read(self, chunks, voice, rate, sounding, ended, spoken) -> None:
        if self.ended is not None:
            self.ended(False)
        self.reads.append((tuple(chunks), voice.language))
        self.ended = ended

    def say(self, text, voice, rate, sounding, ended) -> None:
        if self.ended is not None:
            self.ended(False)
        self.words.append((text, voice.language))
        self.ended = ended

    def stop(self) -> None:
        self.stops += 1
        self.ended = None


def _speech(page: WordsPage) -> tuple[_Speaker, SelectionReading, WordSpeech]:
    speaker = _Speaker()
    reading = SelectionReading(speaker)
    words = WordSpeech(speaker)
    page.use_say_it(reading)
    page.use_speech(words)
    return speaker, reading, words


def test_play_uses_say_its_spoken_form_section_language_and_state(
    page: WordsPage, tools: LearningTools
) -> None:
    save(tools, "嗯，1767年。", "Um, 1767.", language="zh")
    settle()
    speaker, reading, _ = _speech(page)
    row = rows(page)[0]
    row.play.click()
    assert speaker.reads == [(("一七六七年。",), "zh-CN")]
    assert reading.reads(row, row.side)
    assert (row.play.text(), row.play.accessibleName()) == (
        "Stop",
        "Stop saved sentence",
    )
    row.play.click()
    assert reading.reading is None and speaker.stops == 1
    assert (row.play.text(), row.play.accessibleName()) == (
        "Play",
        "Play saved sentence aloud",
    )


def test_sentence_play_is_exclusive_and_escape_anywhere_stops(
    page: WordsPage, tools: LearningTools
) -> None:
    save(tools, "第一句", "First")
    save(tools, "第二句", "Second")
    settle()
    speaker, reading, _ = _speech(page)
    second, first = rows(page)
    first.play.click()
    second.play.click()
    assert reading.reads(second, second.side) and first.play.text() == "Play"
    page.first.search.setFocus()
    page.keyPressEvent(
        QKeyEvent(
            QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
        )
    )
    assert reading.reading is None and speaker.stops >= 1


def test_a_saved_word_stops_the_sentence_and_tracks_play_state(
    page: WordsPage, tools: LearningTools
) -> None:
    save(tools, "我的电脑", "My computer")
    computer = entry(tools, "电脑")
    tools.vocabulary.save(
        computer, "电脑", "電腦", "diàn nǎo", "computer", "saved", LookupContext("")
    )
    settle()
    speaker, reading, _ = _speech(page)
    rows(page)[0].play.click()
    act(page, "saved", Column.PLAY, computer)
    assert reading.reading is None
    assert speaker.words == [("电脑", "zh-CN")]
    model = page.first.saved.words
    index = model.index(0, model.columns.index(Column.PLAY))
    assert (model.data(index), model.tip(index)) == ("Stop", "Stop")
    act(page, "saved", Column.PLAY, computer)
    assert (model.data(index), model.tip(index)) == ("Play", "Play aloud")


def test_leaving_the_page_stops_its_own_play_only(
    page: WordsPage, tools: LearningTools
) -> None:
    """Review lead 2 (1043): the page going stops a saved sentence it was
    reading, but not a Say it that a caption window or transcript started
    on the same reader."""
    save(tools, "第一句", "First")
    settle()
    _, reading, _ = _speech(page)
    row = rows(page)[0]
    elsewhere = object()  # a caption window's selection, say
    reading.toggle(elsewhere, row.side)
    page.hide()
    assert reading.reads(elsewhere, row.side)
    reading.stop()
    page.show()
    settle()
    row = rows(page)[0]
    row.play.click()
    page.hide()
    assert reading.reading is None


def test_none_yet_says_how_to_save_one(page: WordsPage) -> None:
    card = page.first.sentences
    assert card.isVisible() and card.empty.isVisible()
    assert not card.search.isVisible()


def test_saved_sentences_list_newest_first_and_a_search_finds_either_side(
    page: WordsPage, tools: LearningTools
) -> None:
    save(tools, "我的电脑又卡了", "My computer froze again")
    save(tools, "我们去吃饭吧", "Let's go and eat")
    save(tools, "电脑游戏很好玩", "Computer games are fun", "tricky")
    settle()
    assert originals(page) == ["电脑游戏很好玩", "我们去吃饭吧", "我的电脑又卡了"]
    card = page.first.sentences
    assert card.said.text() == "3 saved sentences"
    search(page, "电脑")  # what was said, character by character
    assert originals(page) == ["电脑游戏很好玩", "我的电脑又卡了"]
    assert card.said.text() == "2 of 3 saved sentences"
    search(page, "eat")  # the translation
    assert originals(page) == ["我们去吃饭吧"]
    search(page, "computer froze")  # most of the words
    assert originals(page)[0] == "我的电脑又卡了"


def test_a_category_and_a_saved_word_filter_it(
    page: WordsPage, tools: LearningTools
) -> None:
    save(tools, "我的电脑又卡了", "My computer froze again")
    save(tools, "我们去吃饭吧", "Let's go and eat", "tricky")
    computer = entry(tools, "电脑")
    tools.vocabulary.save(
        computer, "电脑", "電腦", "diàn nǎo", "computer", "saved", LookupContext("")
    )
    settle()
    card = page.first.sentences
    card.category.setCurrentIndex(card.category.findData("tricky"))
    assert originals(page) == ["我们去吃饭吧"]
    card.category.setCurrentIndex(0)
    card.word.setCurrentIndex(card.word.findData(computer))
    assert originals(page) == ["我的电脑又卡了"]


def test_newest_first_is_the_default(page: WordsPage, tools: LearningTools) -> None:
    save(tools, "第一句", "First")
    save(tools, "第二句", "Second")
    settle()
    assert page.first.sentences.sort.currentData() == "newest"
    assert originals(page) == ["第二句", "第一句"]


def test_oldest_first_sort(page: WordsPage, tools: LearningTools) -> None:
    save(tools, "第一句", "First")
    save(tools, "第二句", "Second")
    settle()
    card = page.first.sentences
    card.sort.setCurrentIndex(card.sort.findData("oldest"))
    assert originals(page) == ["第一句", "第二句"]


def test_a_few_then_show_more(page: WordsPage, tools: LearningTools) -> None:
    for n in range(SHOWN + 5):
        save(tools, f"第{n}句", f"Sentence {n}")
    settle()
    card = page.first.sentences
    assert len(rows(page)) == SHOWN and card.more.isVisible()
    card.more.click()
    settle()
    assert len(rows(page)) == SHOWN + 5 and not card.more.isVisible()


def test_remove_and_move_to(page: WordsPage, tools: LearningTools) -> None:
    save(tools, "我们去吃饭吧", "Let's go and eat")
    save(tools, "我的电脑又卡了", "My computer froze again")
    settle()
    first = rows(page)[0]
    first.remove.click()
    settle()
    assert originals(page) == ["我们去吃饭吧"]
    assert len(tools.vocabulary.sentences) == 1
    rows(page)[0].move_to.click()
    menu = page.first.sentences.menu
    assert menu is not None
    next(a for a in menu.actions() if a.text() == "Tricky").trigger()
    settle()
    assert tools.vocabulary.sentences[0].category_id == "tricky"
    assert "Tricky" in rows(page)[0].about.text()
    menu.close()


def test_remove_keeps_scroll_and_moves_the_next_sentence_into_its_place(
    page: WordsPage, tools: LearningTools
) -> None:
    for n in range(80):
        save(tools, f"第{n}句", f"Sentence {n}")
    page.first.sentences.shown = 80
    page.first.sentences.refresh()
    page.resize(760, 480)
    page.show()
    settle()
    bar = page.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    settle()
    before_scroll = bar.value()
    before = rows(page)
    under_pointer = next(
        row
        for row in before
        if 100 <= row.mapTo(page.viewport(), row.rect().topLeft()).y() < 180
    )
    at = before.index(under_pointer)
    removed_y = under_pointer.mapTo(page.viewport(), under_pointer.rect().topLeft()).y()
    next_row = before[at + 1]
    next_text = next_row.original.text()
    under_pointer.remove.click()
    assert under_pointer.isHidden()
    assert page.first.sentences.list.indexOf(next_row) == at
    settle()
    replacement = next(row for row in rows(page) if row.original.text() == next_text)
    replacement_y = replacement.mapTo(page.viewport(), replacement.rect().topLeft()).y()
    assert bar.value() == before_scroll
    assert replacement_y == removed_y


def test_removing_one_of_a_thousand_sentences_is_answered_within_30_ms(
    page: WordsPage, tools: LearningTools
) -> None:
    for n in range(1_000):
        save(tools, f"第{n}句", f"Sentence {n}")
    settle()
    started = perf_counter()
    rows(page)[10].remove.click()
    elapsed_ms = (perf_counter() - started) * 1_000
    assert elapsed_ms < 30, f"removal took {elapsed_ms:.1f} ms"


def test_what_the_count_says(qapp: QApplication) -> None:
    assert found_said(0, 1, False) == "1 saved sentence"
    assert found_said(1, 12, True) == "1 of 12 saved sentences"


@pytest.mark.parametrize(
    ("zone", "shown"),
    [("UTC0", "2026-11-04 09:00"), ("AET-11", "2026-11-04 20:00"), ("EST+5", "2026-11-04 04:00")],
    ids=["utc", "ahead", "behind"],
)  # fmt: skip
def test_a_sentence_shows_its_category_speaker_and_local_time(
    page: WordsPage, tools: LearningTools, zone: str, shown: str
) -> None:
    """Saved at 09:00 UTC (the made-up learner's clock), it says when in this
    PC's local time: 20:00 in Melbourne, 04:00 in New York. In zones the test
    sets, not the machine's: CI's Linux and GitHub's run in UTC, the train's
    Windows checks in Melbourne's (polyglotic-hq 1108)."""
    with local_zone(zone):
        save(tools, "好吃吗", "Is it good?")
        settle()
        about = rows(page)[0].about.text()
    assert about.startswith("Saved · Discord · ")
    assert about.endswith(shown)


def test_section_links_show_counts(page: WordsPage, tools: LearningTools) -> None:
    """Each section's link has its count, but Your level's: a level isn't a
    count, and "Your level (0)" read as none beside "HSK 3" (1098)."""
    save(tools, "一句", "A sentence")
    settle()
    vocabulary = tools.vocabulary
    expected: dict[str, int | None] = {
        "level": None,
        "heard": page.first.heard.words_met,
        "repeated": len(vocabulary.keep_hearing(50)),
        "words": len(vocabulary.met_words()),
        "saved": len(vocabulary.saved_words),
        "sentences": len(vocabulary.sentences),
        "export": len(vocabulary.saved_words),
    }
    assert len(page.first._section_buttons) == len(expected)
    for button, target, title in page.first._section_buttons:
        name = button.objectName().removeprefix("words.section_link.")
        count = expected[name]
        assert button.text() == (title if count is None else f"{title} ({count})")
        button.click()
        settle()
        top = target.mapTo(page.viewport(), target.rect().topLeft()).y()
        bottom = target.mapTo(page.viewport(), target.rect().bottomLeft()).y()
        assert top < page.viewport().height() and bottom > 0, name


def test_a_filter_box_has_room_for_its_widest_choice_as_drawn(
    page: WordsPage,
) -> None:
    """472: Qt sizes a box to its choices' ink but draws them by their
    advance - in Korean ("모든 저장한 단어", Malgun Gothic) 2 px wider, past
    the box's text room. The filters have room for what they draw."""
    card = page.first.sentences
    card.setStyleSheet(style.stylesheet(style.current()))  # the app's, as in the lab
    font = QFont(card.word.font())
    font.setFamilies(["Segoe UI", "Malgun Gothic"])
    font.setPixelSize(13)
    for box in (card.word, card.category):
        box.setFont(font)
        box.addItem("모든 저장한 단어")
        box.resize(box.sizeHint())
        option = QStyleOptionComboBox()
        box.initStyleOption(option)
        room = box.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox,
            option,
            QStyle.SubControl.SC_ComboBoxEditField,
            box,
        )
        widest = max(
            box.fontMetrics().horizontalAdvance(box.itemText(i))
            for i in range(box.count())
        )
        assert room.width() >= widest, box.objectName()
