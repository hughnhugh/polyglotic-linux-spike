"""Transcript choice menus, made only when the learner opens one."""

from typing import Any

from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenu, QToolButton

from polyglotic_desktop.ui_next.languages import language_name, target_languages
from polyglotic_desktop.ui_next.views.caption_window import ORIGINAL_ONLY


def _tr(text: str) -> str:
    return QCoreApplication.translate("TranscriptWindow", text)


class DeferredTranscriptMenus:
    """Build expensive, normally unopened menus after the window maps."""

    buttons: dict[str, QToolButton]
    language_wanted: Any

    def _setup_deferred_menus(self, language: QToolButton) -> None:
        self._language_actions: dict[str, QAction] = {}
        language.clicked.connect(self._show_language_menu)

    @staticmethod
    def _actions(
        button: QToolButton, choices: list[tuple[Any, str]], chosen: Any
    ) -> dict[Any, QAction]:
        menu, actions = QMenu(button), {}
        group = QActionGroup(menu)
        for key, name in choices:
            action = menu.addAction(name)
            action.setCheckable(True)
            group.addAction(action)
            action.triggered.connect(lambda _=False, value=key: chosen(value))
            actions[key] = action
        button.setMenu(menu)
        return actions

    def _build_language_menu(self) -> None:
        if self._language_actions:
            return
        choices = [(ORIGINAL_ONLY, _tr("Original only (no translation)"))]
        choices += [
            (str(code), language_name(str(code))) for code in target_languages()
        ]
        self._language_actions = self._actions(
            self.buttons["language"], choices, self.language_wanted.emit
        )

    def _show_language_menu(self) -> None:
        self._build_language_menu()
        self.buttons["language"].showMenu()

    @property
    def language_actions(self) -> dict[str, QAction]:
        self._build_language_menu()
        return self._language_actions
