"""Composition of the update service used during normal application startup."""

from collections.abc import Callable
from typing import Protocol

from polyglotic_desktop.core.releases.updates import Updates
from polyglotic_desktop.ports.updates import Updater


class CheckingUpdates(Protocol):
    """The background update service needed at the startup boundary."""

    def check(self) -> None: ...


def start_updates[UpdatesService: CheckingUpdates](
    *,
    store_copy: bool,
    feed: str,
    channel: str,
    metered: Callable[[], bool],
    apply_on_quit: bool,
    make_updater: Callable[[str], Updater],
    run_in_background: Callable[[Updates], UpdatesService],
) -> UpdatesService:
    """Build the normal startup updater and begin its first check.

    The Store owns updates for its copy, so its core service deliberately has
    no updater backend. Other copies retain the platform's metered-connection
    and apply-on-quit choices.
    """
    backend = None if store_copy else make_updater(feed)
    updates = run_in_background(
        Updates(backend, channel, metered, apply_on_quit=apply_on_quit)
    )
    updates.check()
    return updates
