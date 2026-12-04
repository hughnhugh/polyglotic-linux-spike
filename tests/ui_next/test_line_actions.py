from polyglotic_desktop.ports.speaker import Voice
from polyglotic_desktop.ui_next.glyphs import Glyph
from polyglotic_desktop.ui_next.line_actions import (
    LineActionKey,
    LineSpeaker,
    SelectedLine,
    UndoUnsave,
    actions,
    by_key,
)


def test_the_five_actions_are_declared_once_with_state(qapp) -> None:
    declared = actions(saved=True, has_line=False)
    assert [item.key for item in declared] == list(LineActionKey)
    assert by_key(declared, LineActionKey.SAVE).icon is Glyph.SAVE_FILLED
    show = by_key(declared, LineActionKey.SHOW_IN_TRANSCRIPT)
    assert not show.enabled and "current listening session" in show.reason


def test_an_old_saved_sentence_explains_that_transcripts_were_not_kept(qapp) -> None:
    declared = actions(saved=True, has_line=False, from_current_session=False)
    show = by_key(declared, LineActionKey.SHOW_IN_TRANSCRIPT)
    assert not show.enabled and show.reason == "Saved before transcripts were kept"


def test_selected_line_lets_keys_act_without_a_pointer() -> None:
    selected = SelectedLine()
    called: list[int] = []
    assert not selected.invoke(LineActionKey.COPY, {LineActionKey.COPY: called.append})
    selected.select(42)
    assert selected.invoke(LineActionKey.COPY, {LineActionKey.COPY: called.append})
    assert called == [42]


def test_unsave_can_be_undone_once() -> None:
    restored: list[bool] = []
    undo = UndoUnsave()
    undo.offer(lambda: restored.append(True))
    assert undo.available and undo.undo() and not undo.undo()
    assert restored == [True]


def test_listen_calls_the_speaker_port_immediately() -> None:
    class FakeSpeaker:
        def __init__(self) -> None:
            self.said: list[str] = []

        def say(self, text, voice, rate, sounding, ended) -> None:
            self.said.append(text)

        def voices(self) -> tuple[Voice, ...]:
            return ()

        def stop(self) -> None:
            pass

    speaker = FakeSpeaker()
    listening = LineSpeaker(speaker, lambda language: Voice("v", "Voice", language))
    assert listening.listen("Made-up orchard sentence.", "en")
    assert speaker.said == ["Made-up orchard sentence."]


def test_listen_plays_a_saved_lines_own_clip_first() -> None:
    """One Listen (1124) through clip-first playback (1128): a saved line
    with its own recorded clip plays that; anything else, the PC's voice."""

    class FakeSpeaker:
        def __init__(self) -> None:
            self.said: list[str] = []

        def say(self, text, voice, rate, sounding, ended) -> None:
            self.said.append(text)

        def voices(self) -> tuple[Voice, ...]:
            return ()

        def stop(self) -> None:
            pass

    speaker = FakeSpeaker()
    clips: list[tuple[str, str, str]] = []
    listening = LineSpeaker(speaker, lambda language: Voice("v", "Voice", language))

    def clip_first(key: str, text: str, language: str, ended) -> bool:
        if key != "with-clip":
            return False
        clips.append((key, text, language))
        return True

    listening.clip_first = clip_first
    assert listening.listen("Made-up orchard sentence.", "en", "with-clip")
    assert clips == [("with-clip", "Made-up orchard sentence.", "en")]
    assert speaker.said == []
    assert listening.listen("Made-up orchard sentence.", "en", "no-clip")
    assert listening.listen("Made-up orchard sentence.", "en")
    assert speaker.said == ["Made-up orchard sentence."] * 2
    assert len(clips) == 1


def test_listen_becomes_stop_is_exclusive_and_resets_when_playback_ends() -> None:
    class FakeSpeaker:
        def __init__(self) -> None:
            self.ended = None
            self.stops = 0

        def say(self, text, voice, rate, sounding, ended) -> None:
            self.ended = ended

        def voices(self) -> tuple[Voice, ...]:
            return ()

        def stop(self) -> None:
            self.stops += 1

    speaker = FakeSpeaker()
    listening = LineSpeaker(speaker, lambda language: Voice("v", "Voice", language))
    changes: list[bool] = []
    listening.changed.connect(lambda: changes.append(True))

    assert listening.listen("First sentence.", "en", "first")
    assert listening.playing("First sentence.", "en", "first")
    assert not listening.listen("First sentence.", "en", "first")
    assert not listening.playing("First sentence.", "en", "first")

    assert listening.listen("First sentence.", "en", "first")
    assert listening.listen("Second sentence.", "en", "second")
    assert not listening.playing("First sentence.", "en", "first")
    assert listening.playing("Second sentence.", "en", "second")
    assert speaker.ended is not None
    speaker.ended(True)
    assert not listening.playing("Second sentence.", "en", "second")
    assert len(changes) >= 5 and speaker.stops >= 4
