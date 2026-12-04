"""The card-stack and zones family's executable display rules.

The breaks deliberately replace the deciding operation or threshold for one
call.  They prove that each pin observes the product choice, rather than merely
repeating the prose in ``rules.toml``.
"""

from unittest.mock import patch

from tools.scene_replay.rulebook import breaks, pins

from polyglotic_desktop.core.listening.sources import SourceId
from polyglotic_desktop.ui.recorded_captions import APP
from polyglotic_desktop.ui_next.views.cards import (
    Deck,
    depth_alpha,
    depth_ink,
    depth_scale,
)
from polyglotic_desktop.ui_next.views.zones import (
    LIVE_LINES_CONVERSATION,
    LIVE_LINES_MONOLOGUE,
    Zones,
    handed_off,
)


def deck() -> Deck:
    return Deck(
        100.0,
        lambda text, _translated: float(len(text) * 10),
        lambda text: [(0, len(text))],
    )


@pins("cards.a-card-closes-before-the-next")
def test_a_new_card_closes_the_old_card() -> None:
    found = deck()
    found._new_card(APP)
    found._new_card(APP)
    assert len(found.cards) == 2
    assert found.cards[0].closed and not found.cards[1].closed


@breaks("cards.a-card-closes-before-the-next")
def test_leaving_the_old_card_open_is_seen() -> None:
    found = deck()
    found._new_card(APP)
    real = Deck._new_card

    def leave_open(self: Deck, source: SourceId) -> int:
        was = self.cards[-1]
        at = real(self, source)
        was.closed = False
        return at

    with patch.object(Deck, "_new_card", leave_open):
        found._new_card(APP)
    assert not found.cards[0].closed


@pins("cards.older-cards-recede")
def test_older_cards_shrink_and_fade_but_the_front_stays_full() -> None:
    assert (depth_scale(0), depth_ink(0), depth_alpha(0, 3)) == (1.0, 1.0, 1.0)
    assert depth_scale(2) < depth_scale(1) < 1.0
    assert depth_ink(2) < depth_ink(1) < 1.0
    assert depth_alpha(3, 3) == 0.0


@breaks("cards.older-cards-recede")
def test_a_stack_that_keeps_every_card_full_is_seen() -> None:
    with patch("polyglotic_desktop.ui_next.views.cards._between", return_value=1.0):
        assert depth_scale(2) == depth_ink(2) == 1.0


@pins("cards.zones-hand-off-whole-captions")
def test_only_finished_captions_wholly_above_the_live_zone_settle() -> None:
    captions = [(1, 0, False), (2, 2, False), (3, 3, True)]
    assert handed_off(captions, lines=5, live_lines=3) == [1]


@breaks("cards.zones-hand-off-whole-captions")
def test_handing_off_a_caption_still_in_the_zone_is_seen() -> None:
    captions = [(1, 0, False), (2, 2, False)]
    broken = handed_off(captions, lines=5, live_lines=2)
    assert broken == [1, 2]


@pins("cards.conversation-zone-is-shorter")
def test_two_recent_speakers_make_the_live_zone_one_line_shorter() -> None:
    zones = Zones()
    zones.heard(("app", False), 10.0)
    assert zones.live_lines(12.0) == LIVE_LINES_MONOLOGUE
    zones.heard(("mic", True), 20.0)
    assert zones.live_lines(21.0) == LIVE_LINES_CONVERSATION


@breaks("cards.conversation-zone-is-shorter")
def test_a_conversation_with_the_monologue_height_is_seen() -> None:
    with patch.object(Zones, "live_lines", return_value=LIVE_LINES_MONOLOGUE):
        assert Zones().live_lines(21.0) != LIVE_LINES_CONVERSATION


@pins("cards.a-pause-empties-the-live-zone")
def test_a_pause_settles_every_caption_and_ends_the_paragraph() -> None:
    zones = Zones()
    assert zones.pause({1, 2, 3})
    assert zones.settled == {1, 2, 3} and zones.ended == {3}


@breaks("cards.a-pause-empties-the-live-zone")
def test_a_pause_that_leaves_the_last_caption_live_is_seen() -> None:
    zones = Zones()
    zones.settle({1, 2})
    assert zones.settled != {1, 2, 3}
