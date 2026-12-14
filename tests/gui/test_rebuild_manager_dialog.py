"""Review a combined rebuild without changing the experiment."""

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPoint, QRect, QTimer
from PySide6.QtGui import QScreen
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QScrollArea

from fisch.gui.file_management import manager
from workflows.test_rebuild_manager import _settings
from workflows.test_repair_track import _legacy_repaired


@pytest.mark.usefixtures('inline_inspection_dialogs')
def test_generic_rebuild_review_and_visible_controls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Show missing raw tracking through one review and keep its controls visible.
    """
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    _legacy_repaired(tmp_path)
    _settings(tmp_path)
    before = {path: path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()}
    monkeypatch.setattr(QScreen, 'availableGeometry', lambda self: QRect(0, 0, 1920, 1080))
    reviews: list[str] = []
    errors: list[Exception] = []

    def decline(title: str, description: str, *args: Any, **kwargs: Any) -> bool:
        """
        Capture the concrete reviewed work without authorizing any changes.
        """
        reviews.append(description)
        return False

    def inspect_dialog() -> None:
        """
        Exercise the single rebuild button and check its actual screen bounds.
        """
        dialog = app.activeModalWidget()
        if not isinstance(dialog, QDialog) or dialog.windowTitle() != 'Manage experiment files':
            QTimer.singleShot(10, inspect_dialog)
            return
        try:
            assert dialog.width() >= 1100
            buttons = dialog.findChildren(QPushButton)
            rebuild = [button for button in buttons if button.text() == 'Rebuild…']
            assert len(rebuild) == 1 and rebuild[0].isEnabled()
            assert not any('raw tracks' in button.text() or 'tracking roles' in button.text() for button in buttons)
            scroll = dialog.findChild(QScrollArea, 'file_management_content')
            assert scroll is not None
            button = rebuild[0]
            assert button.width() >= button.sizeHint().width()
            bounds = QRect(button.mapTo(scroll.viewport(), QPoint(0, 0)), button.size())
            assert scroll.viewport().rect().contains(bounds)
            button.click()
            assert reviews and 'track' in reviews[0].lower()
        except Exception as error:
            errors.append(error)
        finally:
            dialog.reject()

    monkeypatch.setattr(manager, 'confirm_files', decline)
    QTimer.singleShot(0, inspect_dialog)
    assert not manager.manage_files(tmp_path)
    if errors:
        raise errors[0]
    assert before == {path: path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()}
