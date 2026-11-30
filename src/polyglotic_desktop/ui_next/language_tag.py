"""Compact, accessible language tag shared by line surfaces."""

from PySide6.QtWidgets import QLabel, QWidget

from polyglotic_desktop.ui_next.languages import language_name


class LanguageTag(QLabel):
    def __init__(
        self, language: str, parent: QWidget | None = None, *, variety: str = ""
    ) -> None:
        super().__init__(parent)
        self.setObjectName("language_tag")
        self.setProperty("kind", "language-tag")
        self.set_language(language, variety=variety)

    def set_language(self, language: str, *, variety: str = "") -> None:
        name = language_name(language) if language else ""
        shown = f"{name} · {variety}" if name and variety else name or variety
        self.setText(shown)
        self.setAccessibleName(shown)
        self.setProperty("language", language)
        self.setProperty("variety", variety)
