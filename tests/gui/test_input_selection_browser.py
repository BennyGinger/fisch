"""One browser action for raw ignore rules and portable experiment exclusion."""

from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication
from tifffile import imwrite

from fisch.environment import constant as cst
from fisch.gui.main_window.window import FischMainWindow
from fisch.gui.settings import SettingsAdapter
from fisch.input_selection import load_ignored_paths
from fisch.settings.models import ConvertSettings
from fisch.tasks.convert import convert
from fisch.workflows.runtime.steps.registry import REGISTRY
from fisch.run_data.api import ExperimentState, discover_saved_states


def _image(path: Path, channels: int, frames: int = 1) -> None:
    """
    Create tiny metadata-bearing TIFF inputs for GUI preflight.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    shape = (channels, 8, 8) if frames == 1 else (frames, channels, 8, 8)
    axes = 'CYX' if frames == 1 else 'TCYX'
    imwrite(path, np.ones(shape, dtype=np.uint16), imagej=True, metadata={'axes': axes})


@pytest.fixture
def selection_window(tmp_path: Path) -> FischMainWindow:
    """
    Open a mixed-channel run blocked by presentation images.
    """
    app = QApplication.instance() or QApplication([])
    _image(tmp_path / 'raw.tif', 2, frames=5)
    _image(tmp_path / 'figures/image.tif', 1)
    adapter = SettingsAdapter()
    adapter.run_dir = str(tmp_path)
    window = FischMainWindow(adapter)
    app.processEvents()
    return window


def _select(window: FischMainWindow, paths: list[Path]) -> None:
    """
    Select real filesystem rows, including individual files.
    """
    browser = window.run_browser
    browser.tree.clearSelection()
    for path in paths:
        index = browser.model.index(str(path))
        assert index.isValid()
        browser.tree.selectionModel().select(index, QItemSelectionModel.SelectionFlag.Select
                                             | QItemSelectionModel.SelectionFlag.Rows)


def test_ignore_folder_clears_block_and_can_be_restored(selection_window: FischMainWindow, tmp_path: Path) -> None:
    """
    Reinspect after an ignore decision and retain reversible excluded-style decoration.
    """
    window = selection_window
    try:
        assert window._raw_input_error()
        assert 'Mixed (1, 2)' in window.file_channels_label.text()
        assert '≥ 1' in window.file_frames_label.text()
        figures = tmp_path / 'figures'
        _select(window, [figures])
        window.run_browser.exclusion_button.click()
        assert load_ignored_paths(tmp_path) == (figures,)
        assert not window._raw_input_error()
        assert window.file_channels_label.text() == '<u>Channels:</u> 2'
        assert window.file_frames_label.text() == '<u>Frames:</u> 5'
        assert window.run_browser.exclusion_button.text() == 'Re-include'
        index = window.run_browser.model.index(str(figures))
        assert window.run_browser.model.data(index, Qt.ItemDataRole.ForegroundRole) == QColor('#999999')
        window.run_browser.set_processing(True)
        assert not window.run_browser.exclusion_button.isEnabled()
        window.run_browser.set_processing(False)
        window.run_browser.exclusion_button.click()
        assert load_ignored_paths(tmp_path) == ()
        assert window._raw_input_error()
        assert 'Mixed (1, 2)' in window.file_channels_label.text()
        assert '≥ 1' in window.file_frames_label.text()
    finally:
        window.close()


def test_ignore_individual_file_leaves_sibling_discoverable(selection_window: FischMainWindow, tmp_path: Path) -> None:
    """
    Target a selected presentation file without adding its whole parent folder.
    """
    window = selection_window
    try:
        image = tmp_path / 'figures/image.tif'
        _select(window, [image])
        window.run_browser.exclusion_button.click()
        assert load_ignored_paths(tmp_path) == (image,)
        assert not window._raw_input_error()
        assert window.run_browser.selected_paths() == [image]
    finally:
        window.close()


def test_exclude_others_preserves_selected_inputs(selection_window: FischMainWindow, tmp_path: Path) -> None:
    """
    Ignore the complement without hiding the selection or its ancestors.
    """
    window = selection_window
    try:
        _select(window, [tmp_path / 'raw.tif'])
        window.run_browser.exclude_others_button.click()
        assert load_ignored_paths(tmp_path) == (tmp_path / 'figures/image.tif',)
        assert not window._raw_input_error()
        assert window.run_browser.exclude_others_button.text() == 'Re-include others'
        _select(window, [tmp_path / 'figures'])
        assert window.run_browser.exclusion_button.text() == 'Re-include'
        _select(window, [tmp_path / 'raw.tif'])
        window.run_browser.exclude_others_button.click()
        assert not load_ignored_paths(tmp_path)
        assert window._raw_input_error()
    finally:
        window.close()


def test_mixed_parent_uses_flags_for_converted_and_rules_for_fresh(tmp_path: Path) -> None:
    """
    Apply both mechanisms while ensuring converted originals never enter the ignore list.
    """
    app = QApplication.instance() or QApplication([])
    raw = tmp_path / 'raw.tif'
    _image(raw, 2)
    converted = convert(ConvertSettings(), ExperimentState.init(tmp_path, raw, run_dir=tmp_path),
                        REGISTRY[cst.StepName.CONVERT].profile)
    figure = tmp_path / 'figures/image.tif'
    _image(figure, 1)
    adapter = SettingsAdapter()
    adapter.run_dir = str(tmp_path)
    window = FischMainWindow(adapter)
    app.processEvents()
    try:
        _select(window, [tmp_path])
        window.run_browser.exclusion_button.click()
        assert all(state.excluded for state in discover_saved_states(tmp_path))
        assert load_ignored_paths(tmp_path) == (figure,)
        _select(window, [converted[0].original_image])
        assert window.run_browser.exclusion_button.text() == 'Re-include'
        window.run_browser.exclusion_button.click()
        assert not any(state.excluded for state in discover_saved_states(tmp_path))
        assert load_ignored_paths(tmp_path) == (figure,)
    finally:
        window.close()


def test_converted_exclusion_updates_run_channel_and_frame_status(tmp_path: Path) -> None:
    """
    Omit excluded converted labels and dimensions even while their folder stays selected.
    """
    app = QApplication.instance() or QApplication([])
    converted: list[ExperimentState] = []
    for name, channels, frames, labels in [('active', 2, 5, ['Green', 'Red']), ('other', 1, 1, ['Blue'])]:
        raw = tmp_path / f'{name}.tif'
        _image(raw, channels, frames)
        converted.extend(convert(ConvertSettings(channel_labels=labels),
                                 ExperimentState.init(tmp_path, raw, run_dir=tmp_path),
                                 REGISTRY[cst.StepName.CONVERT].profile))
    adapter = SettingsAdapter()
    adapter.run_dir = str(tmp_path)
    window = FischMainWindow(adapter)
    app.processEvents()
    try:
        assert 'Mixed (1, 2)' in window.file_channels_label.text()
        assert '≥ 1' in window.file_frames_label.text()
        _select(window, [converted[1].workdir])
        window.run_browser.exclusion_button.click()
        assert window.file_channels_label.text() == '<u>Channels:</u> Green, Red'
        assert window.file_frames_label.text() == '<u>Frames:</u> 5'
        assert window.adapter.saved_image_channels == ['Green', 'Red']
        # Browser selection remains on the excluded experiment, but run status
        # and main-GUI channel controls continue to describe the active inputs.
        window._selection_status_changed(converted[1].workdir)
        assert 'Blue' not in window.file_channels_label.text()
        window.run_browser.exclusion_button.click()
        assert 'Mixed (1, 2)' in window.file_channels_label.text()
        assert '≥ 1' in window.file_frames_label.text()
    finally:
        window.close()
