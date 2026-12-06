"""Learning load's viewing mode in a caption window (polyglotic-hq 324,
then 489): with the Lab's switch on, every word of a finished caption in
a language being learned is in a colour by how well the learner knows it
- red to green, or orange to blue - readable on every preset and in
order of lightness; new-word dots, deck dashes and saved words' colours
aren't drawn, word links are; and off, nothing changes. Made-up
captions, the sample dictionary with made-up ranks."""

from dataclasses import replace

import pytest
from PySide6.QtWidgets import QApplication
from tests.lexicon.sample import chinese_sample
from tests.ui.fakes import tools_for
from tests.ui.test_caption_marks import colours, dashed, dotted, saved_in
from tests.ui_next.colour_palettes import PRESETS

from polyglotic_desktop.core.learning.vocabulary import Changed
from polyglotic_desktop.core.lexicon.chinese import ChineseDictionary
from polyglotic_desktop.core.listening.captions import Language
from polyglotic_desktop.core.listening.display import DisplayOptions, WordLinks
from polyglotic_desktop.core.shared import EntryId, WordStatus
from polyglotic_desktop.ui.learning import LearningTools
from polyglotic_desktop.ui.recorded_captions import APP, clause, finished, live
from polyglotic_desktop.ui.settings import AppSettings
from polyglotic_desktop.ui_next.caption_layout import LINK_MARK
from polyglotic_desktop.ui_next.caption_marks import CaptionMarks, Panel
from polyglotic_desktop.ui_next.views.captions import CaptionLines, Line
from polyglotic_desktop.ui_next.views.contrast import contrast, luminance
from polyglotic_desktop.ui_next.views.known_colours import Palette, known_colour
from polyglotic_desktop.ui_next.views.lab import CaptionLab

EN = Language("en")
RANKS = {"人": 5, "这个": 20, "电脑": 1200, "游戏": 1300, "研究": 1400, "足球": 1500}
LINE = "这个人研究电脑游戏足球"
#       0 1 2 3 4 5 6 7 8 9 10: 这个 人 研究 电脑 游戏 足球
SPANS = {"这个": (0, 2), "人": (2, 3), "研究": (3, 5), "电脑": (5, 7)}
SPANS |= {"游戏": (7, 9), "足球": (9, 11)}


def learner() -> LearningTools:
    """A learner of 1,000 words: 电脑, 游戏 and 研究 just past them, 足球
    further, 这个 and 人 known."""
    tools = tools_for(
        ChineseDictionary(chinese_sample(frequency_ranks=RANKS)), "hsk-2025"
    )
    tools.vocabulary.set_known_words(1000)
    return tools


def entry(tools: LearningTools, word: str) -> EntryId:
    return tools.lookup(word)[0].entry_id


def hear(tools: LearningTools, text: str, caption_id: str = "") -> None:
    hear.count = getattr(hear, "count", 0) + 1  # type: ignore[attr-defined]
    tools.vocabulary.caption_finished(
        caption_id or f"heard-{hear.count}",  # type: ignore[attr-defined]
        tools.words_in(text),
        by_you=False,
    )


def shown(text: str = LINE) -> Line:
    view = CaptionLines((APP,), EN, keep=10)
    view.apply(finished("a", clause(text, "This person studies computer games.")))
    return view.lines[0]


def on(key: str = "classic", palette: Palette = Palette.RED_GREEN) -> Panel:
    preset = next(p for p in PRESETS if p.key == key)
    return Panel(
        preset.background,
        preset.original,
        preset.translation,
        load=True,
        palette=palette,
    )


def chance_of(tools: LearningTools, word: str) -> float:
    found = tools.vocabulary.knowledge.known(tools.words_in(word)[0].entry)
    assert found.chance is not None
    return found.chance


def test_the_sample_line_splits_as_the_tests_say(qapp: QApplication) -> None:
    tools = learner()
    assert {
        LINE[w.start : w.end]: (w.start, w.end) for w in tools.words_in(LINE)
    } == SPANS


def test_every_word_is_in_the_colour_of_how_well_it_is_known(
    qapp: QApplication,
) -> None:
    tools = learner()
    marks = CaptionMarks(tools)
    panel = on()
    marks.set_look(WordLinks.OFF, panel)
    found = {(s, e): colour for s, e, colour, _ in colours(marks(shown(), 0))}
    assert set(found) == set(SPANS.values())  # every word, known ones too
    for word, span in SPANS.items():
        expected = known_colour(
            chance_of(tools, word), Palette.RED_GREEN, panel.background
        )
        assert found[span] == expected, word
    # the commonest the lightest, the rarest the darkest: 人 (5th) to 足球
    order = ["人", "这个", "电脑", "游戏", "研究", "足球"]
    shades = [luminance(found[SPANS[w]]) for w in order]
    assert shades == sorted(shades, reverse=True)
    assert found[SPANS["人"]] != found[SPANS["足球"]]


def test_a_word_heard_today_keeps_its_colour_until_tomorrow(
    qapp: QApplication,
) -> None:
    """Every word of a caption was just heard: today's hearing counts from
    tomorrow (decision 0226), so the rarest stays red while it is read."""
    tools = learner()
    rarest = entry(tools, "足球")
    marks = CaptionMarks(tools)
    marks.set_look(WordLinks.OFF, on())
    before = chance_of(tools, "足球")
    hear(tools, "足球")
    assert tools.vocabulary.exposures(rarest).days_heard == 1
    assert chance_of(tools, "足球") == before
    found = {(s, e): c for s, e, c, _ in colours(marks(shown(), 0))}
    assert found[SPANS["足球"]] == known_colour(
        before, Palette.RED_GREEN, on().background
    )


def test_a_word_set_known_turns_green_at_once(qapp: QApplication) -> None:
    tools = learner()
    marks = CaptionMarks(tools)
    marks.set_look(WordLinks.OFF, on())
    line = shown()
    marks(line, 0)
    tools.vocabulary.set_status(entry(tools, "足球"), WordStatus.KNOWN)
    assert marks.learning_changed(Changed.STATUSES.value)  # the window repaints
    found = {(s, e): c for s, e, c, _ in colours(marks(line, 0))}
    assert found[SPANS["足球"]] == known_colour(
        0.98, Palette.RED_GREEN, on().background
    )


def test_the_mode_replaces_dots_dashes_and_saved_words_and_keeps_word_links(
    qapp: QApplication,
) -> None:
    tools = learner()
    tools.vocabulary.set_status(entry(tools, "足球"), WordStatus.LEARNING)
    saved_in(tools, "电脑")
    view = CaptionLines(
        (APP,), EN, keep=10, options=DisplayOptions(word_links=WordLinks.COLOURS)
    )
    view.apply(finished("a", clause(LINE, "Computer games", (("电脑", "Computer"),))))
    line = view.lines[0]
    marks = CaptionMarks(tools)
    off = replace(on(), load=False)
    marks.set_look(WordLinks.COLOURS, off)
    before = [m for row in range(len(line.rows)) for m in marks(line, row)]
    assert dotted(marks(line, 0)) and dashed(marks(line, 0))  # as it always was
    assert any(f.hasProperty(LINK_MARK) for _, _, f in before)  # links underlined

    marks.set_look(WordLinks.COLOURS, on())
    assert not dotted(marks(line, 0)) and not dashed(marks(line, 0))
    coloured = colours(marks(line, 0))
    assert {(s, e) for s, e, *_ in coloured} == set(SPANS.values())
    assert all(tint is None for *_, tint in coloured)  # no saved word's tint
    # word links as ever (340): 电脑 in its colour, and its link's bar
    linked = [
        [(s, e) for s, e, f in marks(line, row) if f.hasProperty(LINK_MARK)]
        for row in range(len(line.rows))
    ]
    assert linked == [[SPANS["电脑"]], [(0, len("Computer"))]]


def test_in_the_mode_a_linked_word_keeps_its_known_colour(qapp: QApplication) -> None:
    """On real captions (346, a learner of 1,000 words) a linked word was
    drawn in its link's colour, over the colour of how well it's known -
    the words past the line, the ones the mode is for. In the mode a link
    is its bar under the word; off, the look's choice as ever."""
    from polyglotic_desktop.ui_next.caption_layout import Ink
    from polyglotic_desktop.ui_next.caption_window import look_ink
    from polyglotic_desktop.ui_next.views.caption_window import CaptionLook

    look = CaptionLook()
    assert look.said_in_link_colours and look.translation_in_link_colours
    off = look_ink(Ink(), look)
    assert off.said_in_link_colours and off.translation_in_link_colours
    # the Lab's switch for the mode went in 0.2.0 (2405): an old file's
    # "load" leaves the look's choice as it is
    from polyglotic_desktop.main import caption_look

    old = caption_look(AppSettings.from_stored({"caption_lab": {"load": True}}))
    kept = look_ink(Ink(), old)
    assert kept.said_in_link_colours and kept.translation_in_link_colours


def test_ignored_words_keep_the_rows_colour(qapp: QApplication) -> None:
    tools = learner()
    tools.vocabulary.set_status(entry(tools, "游戏"), WordStatus.IGNORED)
    marks = CaptionMarks(tools)
    marks.set_look(WordLinks.OFF, on())
    spans = {(s, e) for s, e, *_ in colours(marks(shown(), 0))}
    assert SPANS["游戏"] not in spans
    assert len(spans) == len(SPANS) - 1


def test_a_live_caption_shows_no_colours(qapp: QApplication) -> None:
    tools = learner()
    view = CaptionLines((APP,), EN, keep=10)
    view.apply(live("b", clause(LINE)))
    marks = CaptionMarks(tools)
    marks.set_look(WordLinks.OFF, on())
    assert marks(view.lines[-1], 0) == []


@pytest.mark.parametrize("palette", list(Palette))
@pytest.mark.parametrize("preset", [p.key for p in PRESETS])
def test_the_colours_read_on_every_preset_in_order_of_lightness(
    qapp: QApplication, preset: str, palette: Palette
) -> None:
    """As text on the panel (4.5:1), and from the least known to the best
    known in one direction of lightness: away from the panel."""
    panel = on(preset, palette)
    shades = [known_colour(n / 20, palette, panel.background) for n in range(21)]
    assert all(contrast(c, panel.background) >= 4.5 for c in shades)
    light = [luminance(c) for c in shades]
    if luminance(panel.background) >= 0.4:  # Paper: darker as better known
        assert light == sorted(light, reverse=True)
    else:
        assert light == sorted(light)
    assert len(set(shades)) == len(shades)
    # and a translation row in a learned language is coloured as well
    tools = learner()
    zh = Language("zh")
    view = CaptionLines((APP,), zh, keep=10)
    view.apply(finished("a", clause("Computer games.", LINE, into=zh), language=EN))
    marks = CaptionMarks(tools)
    marks.set_look(WordLinks.OFF, panel)
    coloured = {(s, e) for s, e, *_ in colours(marks(view.lines[0], 1))}
    assert coloured == set(SPANS.values())


# -- the Lab's switch went (2405) ------------------------------------------------


def test_the_labs_mode_went_and_an_old_files_keys_stay() -> None:
    """The Lab's switch and colours for the mode went in 0.2.0 (2405): an
    old file's keys are kept on disk and change nothing."""
    old = {"load": True, "load_colours": "orange_blue", "load_rare": "dimmed"}
    assert CaptionLab.from_stored(old) == CaptionLab()
    assert CaptionLab().stored_into(old) == old
    assert AppSettings.from_stored({"caption_lab": old}).caption_lab == old
