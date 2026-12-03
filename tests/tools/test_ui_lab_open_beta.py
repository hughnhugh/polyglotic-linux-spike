"""The open-beta UI lab states' deterministic setup."""

from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QTimer
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget
from tools.ui_lab import first_run, lab, open_beta

from polyglotic_desktop.ui.open_beta import EmailSignIn


def _close(state_lab: lab.Lab, widget: QWidget) -> None:
    widget.close()
    for close in reversed(state_lab.closing):
        close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    state_lab.pump()


@pytest.mark.parametrize("mainland", [False, True])
def test_sign_in_build_always_focuses_email(tmp_path: Path, mainland: bool) -> None:
    """Both photographed states establish their focus on every build."""
    for _ in range(10):
        state_lab = lab.Lab(lab.application(), tmp_path)
        dialog = open_beta.sign_in(state_lab, mainland=mainland)
        try:
            assert isinstance(dialog, EmailSignIn)
            assert QApplication.focusWidget() is dialog.email
        finally:
            _close(state_lab, dialog)


def test_sign_in_focus_does_not_depend_on_window_activation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An offscreen or runner desktop may decline activation requests."""
    monkeypatch.setattr(EmailSignIn, "activateWindow", lambda _dialog: None)
    state_lab = lab.Lab(lab.application(), tmp_path)
    dialog = open_beta.sign_in(state_lab, mainland=False)
    try:
        assert isinstance(dialog, EmailSignIn)
        assert QApplication.focusWidget() is dialog.email
    finally:
        _close(state_lab, dialog)


def test_sign_in_focus_is_set_after_queued_activation_focus(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A queued activation side effect cannot steal the captured focus."""
    original_activate = EmailSignIn.activateWindow
    sibling: list[QLineEdit] = []

    def activate_with_queued_focus(dialog: EmailSignIn) -> None:
        original_activate(dialog)
        competing_field = QLineEdit(dialog)
        competing_field.show()
        sibling.append(competing_field)
        QTimer.singleShot(0, competing_field.setFocus)

    monkeypatch.setattr(EmailSignIn, "activateWindow", activate_with_queued_focus)
    state_lab = lab.Lab(lab.application(), tmp_path)
    dialog = open_beta.sign_in(state_lab, mainland=False)
    try:
        state_lab.pump()
        assert sibling
        assert QApplication.focusWidget() is dialog.email
    finally:
        _close(state_lab, dialog)


def test_sign_in_focus_is_recovered_after_a_sibling_steals_it(tmp_path: Path) -> None:
    state_lab = lab.Lab(lab.application(), tmp_path)
    dialog = open_beta.sign_in(state_lab, mainland=False)
    sibling = QLineEdit(dialog)
    sibling.show()
    sibling.setFocus()
    state_lab.pump()
    assert QApplication.focusWidget() is sibling

    first_run._focus(state_lab, dialog, dialog.email)

    try:
        assert QApplication.focusWidget() is dialog.email
    finally:
        _close(state_lab, dialog)


def test_sign_in_focus_failure_is_a_named_lab_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_lab = lab.Lab(lab.application(), tmp_path)
    dialog = open_beta.sign_in(state_lab, mainland=False)
    thief = QLineEdit(dialog)
    thief.show()
    thief.setFocus()
    state_lab.pump()
    monkeypatch.setattr(QLineEdit, "setFocus", lambda *_args: None)
    monkeypatch.setattr(first_run, "FOCUS_WAIT_MS", 0)

    try:
        with pytest.raises(
            first_run.LabFocusFinding,
            match="email_sign_in.email focus did not land before the lab capture",
        ):
            first_run._focus(state_lab, dialog, dialog.email)
    finally:
        _close(state_lab, dialog)
