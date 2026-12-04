"""The learning load's words, as the lookup card says them: a word's
stage and its meetings, the check's two answers, and "Add to my load".

Learning's card for the load went in 1872 (DECISIONS #301: the founder's
"lesser used features", signed 2026-12-03); the load itself
(`core.learning.load`) and these words on the lookup card stay.
"""

from PySide6.QtCore import QCoreApplication

from polyglotic_desktop.core.learning.load import Stage


def _tr(text: str) -> str:
    return QCoreApplication.translate("LearningLoad", text)


def stage_name(stage: Stage) -> str:
    """A stage in words: its colour is never the only thing that says it."""
    return {
        Stage.RED: _tr("Red"),
        Stage.ORANGE: _tr("Orange"),
        Stage.YELLOW: _tr("Yellow"),
        Stage.GREEN: _tr("Green"),
        Stage.READY: _tr("Ready to check"),
    }[stage]


def stage_text(stage: Stage, heard: int, step: int) -> str:
    """A word in the load: its stage, and its meetings of those it needs
    - on Learning's card and on the word's own (the lookup card)."""
    if stage is Stage.READY:
        return stage_name(Stage.READY)
    if heard >= step > 0:
        return _tr("{colour}: waiting for room in the next colour").format(
            colour=stage_name(stage)
        )
    return _tr("{colour}: heard {heard} of {needed}").format(
        colour=stage_name(stage), heard=heard, needed=step
    )


def check_texts() -> tuple[str, str]:
    """The check's two answers, as every place that asks words them."""
    return _tr("I know this"), _tr("Not yet")


def add_text() -> str:
    return _tr("Add to my load")
