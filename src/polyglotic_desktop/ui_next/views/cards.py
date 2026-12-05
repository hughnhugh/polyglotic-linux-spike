"""Instant's one motion, `Glide`: a critically damped spring (decision
0307; the founder, 2026-11-29) - and what is left of Steady's card stack
(polyglotic-hq 552, decision 0260), which went with every timing but
Instant in 0.2.0 (polyglotic-hq DECISIONS #325): the depth tunables 585's
reading rules still check, and the caption id prefix its cards had.
Plain Python, no Qt.
"""

import math

from polyglotic_desktop.core.shared.tunables import tunable

TO_SPARE = 1.15
"""How much wider than the server's unseen translation a line allows for:
the finished one is often longer."""
CARD = "card:"
"""The caption id prefix the card stack's cards had: none is made now."""


class Glide:
    """The view's one motion: how far below its place it is drawn (`px`),
    following a critically damped spring to rest. A push while it moves
    adds to how far it has to go and keeps its speed, so a burst of lines
    is one glide; from rest it starts gently; it never passes its place,
    so nothing comes back. Scrolling back, it is drawn above its place
    (`px` negative) and comes down to it the same way."""

    def __init__(self, omega: float = 8.0) -> None:
        self.omega = omega
        """A step is within 2 % of its place after about 5.8 / omega
        seconds (8: 0.7 s, most of the way in 0.4: slow and smooth)."""
        self.px = 0.0
        self.speed = 0.0
        self._w = omega
        self._at: float | None = None
        self._limit = GLIDE_FASTEST.value
        self._hurried = False

    def push(
        self,
        now: float,
        px: float,
        most: float | None = None,
        *,
        travel_share: float = 1.0,
        rounding_speed: float = 0.0,
    ) -> None:
        """The stack's place rose `px`: that much further to go - never
        more than `most` in all: a burst of cards isn't followed from
        below the window."""
        self.to(now)
        self.px += px
        if most is not None and abs(self.px) > most:
            self.px = math.copysign(most, self.px)
        # From rest, the spring's peak speed is distance * w / e. At the
        # speed limit, distance * w <= 2 * limit keeps it from accelerating
        # further. Interpolate between those bounds for the speed it kept.
        # A row closing an entry gap travels further than the stack.
        limit = (GLIDE_FASTEST.value - rounding_speed) / travel_share
        self.speed = max(-limit, min(limit, self.speed))
        self._limit = limit
        spare = max(0.0, limit - abs(self.speed))
        distance = max(1.0, abs(self.px))
        max_rate = (2.0 * limit + (math.e - 2.0) * spare) / distance
        self._w = min(self.omega, max_rate)

    def hurry(self, now: float, *, on: bool = True) -> None:
        """At the top speed, not the spring's slow ending, while a new row
        has waited its most for its place (1950). Off, the spring goes on
        from where it is, easing in without passing its place."""
        if on == self._hurried:
            return
        self.to(now)
        self._hurried = on and bool(self.px)
        if not on and self.px:
            ease = min(self._limit, self._w * abs(self.px))
            self.speed = -math.copysign(ease, self.px)

    def to(self, now: float) -> float:
        """The spring at `now`: how far below its place the stack is."""
        dt = 0.0 if self._at is None else max(0.0, now - self._at)
        self._at = now
        if dt and self._hurried:
            step = min(abs(self.px), self._limit * dt)
            self.px -= math.copysign(step, self.px)
            self.speed = -math.copysign(self._limit, self.px) if self.px else 0.0
            self._hurried = bool(self.px)
        elif dt and (self.px or self.speed):
            w = self._w
            decay = math.exp(-w * dt)
            a = self.speed + w * self.px
            was = self.px
            self.px, self.speed = (
                (self.px + a * dt) * decay,
                (self.speed - w * a * dt) * decay,
            )
            passed = was * self.px < 0.0
            if passed or (abs(self.px) < 0.25 and abs(self.speed) < 2.0):
                self.px = self.speed = 0.0
        return self.px

    def moving(self, now: float) -> bool:
        return self.to(now) != 0.0

    def stop(self) -> None:
        self.px = self.speed = 0.0
        self._hurried = False


GLIDE_FASTEST = tunable(
    "cards.glide_fastest",
    300.0,
    "pixels/s",
    (100.0, 600.0),
    source="552 card stack; 583 depth",
)
"""Px a second: the stack never glides faster, however far it has to go."""

DEPTH_SCALES = tunable(
    "cards.depth_scales",
    (1.0, 0.9, 0.8),
    "fraction",
    (0.8, 1.0),
    source="552 card stack; 583 depth",
)
"""Subtitles that recede (Video; polyglotic-hq 583, the user, 2026-11-21:
"instead of rolling up, I want it to go deeper into the screen, so
they're still readable"): the newest card's text size, then each older
card's, as a share of the window's - each laid out again at it, never a
picture scaled. Video draws as many cards as there are steps. 0.8 at the
back: 585's reading rules (provisional, 2026-11-21) count a card as
readable at 0.8 of its height or more, and 0.6 of its ink."""
DEPTH_INK = tunable(
    "cards.depth_ink",
    (1.0, 0.86, 0.74),
    "fraction",
    (0.6, 1.0),
    source="552 card stack; 583 depth",
)
"""How much of its colour each step keeps, the rest mixed towards what is
behind its letters (`caption_window.receded_ink`): never under 4.5:1."""
