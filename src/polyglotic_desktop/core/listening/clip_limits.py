"""Limits on locally held and saved audio."""

from polyglotic_desktop.core.shared.tunables import tunable

RECENT_SECONDS = 120  # the learner's "last two minutes" choice
MARGIN = tunable(
    "audio_clips.sentence_margin",
    0.2,
    "seconds",
    (0, 1),
    source="Keep the consonants just outside a finished caption's speech boundaries",
)
BLOCK_SECONDS = tunable(
    "audio_clips.block_seconds",
    4,
    "seconds",
    (1, 10),
    source="Commit whole-session FLAC in short, independently playable blocks",
)
BACKLOG_BYTES = tunable(
    "audio_clips.backlog_bytes",
    1024**2,
    "bytes",
    (256 * 1024, 4 * 1024**2),
    source="Stop the local tap if disk work falls behind, without blocking caption capture",
)

STORE_MIB = tunable(
    "audio_clips.store_mib",
    256,
    "MiB",
    (8, 2048),
    source="Local recording allowance, including the database index; keep earlier saves when full",
)

HISTORY_MIB = tunable(
    "audio_clips.history_mib",
    32,
    "MiB",
    (4, 128),
    source="Bound compressed unsaved caption audio per active source",
)
