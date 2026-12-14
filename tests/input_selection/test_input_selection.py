"""Ignore filtering across discovery, integrity, conversion and reset."""

from pathlib import Path

import numpy as np
import pytest
from tifffile import imwrite

from fisch.environment import constant as cst
from fisch.gui.settings import SettingsAdapter
from fisch.input_selection import collect_supported_files, set_ignored
from fisch.integrity.inputs import inspect_raw_inputs
from fisch.integrity.artifacts import inspect_run
from fisch.pipeline import start_pipeline
from fisch.run_data.api import ExperimentState, discover_saved_states, save_experiment_state
from fisch.file_management.reset import reset_run


def _image(path: Path, channels: int) -> None:
    """
    Write a tiny acquisition whose channel count can be checked without decoding pixels.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    imwrite(path, np.ones((channels, 8, 8), dtype=np.uint16), imagej=True, metadata={'axes': 'CYX'})


def test_ignored_input_does_not_block_discovery_or_explicit_inspection(tmp_path: Path) -> None:
    """
    Filter presentation images before all metadata and destination checks.
    """
    raw = tmp_path / 'raw.tif'
    figure = tmp_path / 'figures/image.tif'
    _image(raw, 2)
    _image(figure, 1)
    broken = tmp_path / 'figures/broken.tif'
    broken.touch()
    assert inspect_raw_inputs(tmp_path).problems
    set_ignored(tmp_path, [figure.parent], True)
    assert collect_supported_files(tmp_path) == [raw]
    report = inspect_raw_inputs(tmp_path, [raw, figure, broken])
    assert not report.problems
    assert report.channel_counts == {raw: 2}
    set_ignored(tmp_path, [figure.parent], False)
    assert inspect_raw_inputs(tmp_path).problems


def test_ignore_cannot_hide_converted_sources_or_artifact_conflicts(tmp_path: Path) -> None:
    """
    Keep converted experiments under ignored parents subject to their own integrity rules.
    """
    acquisition = tmp_path / 'acquisition'
    raw = acquisition / 'raw.tif'
    _image(raw, 2)
    series = acquisition / 'raw_s1'
    series.mkdir()
    image = series / cst.ARRAY_RAW
    image.write_bytes(b'broken converted image')
    state = ExperimentState.init(series, raw).with_complete_step(
        step_name=cst.StepName.CONVERT, artifact_kind=cst.ARTI_IMG_RAW, artifact_path=image)
    save_experiment_state(state)
    set_ignored(tmp_path, [acquisition], True)
    assert collect_supported_files(tmp_path) == [raw]
    assert len(discover_saved_states(tmp_path)) == 1
    assert inspect_run(tmp_path, {'convert': {'enabled': True}}).conflicts


@pytest.mark.parametrize('execution', ['batch', 'conveyor'])
def test_conversion_leaves_ignored_presentation_inputs_untouched(tmp_path: Path, execution: str) -> None:
    """
    Use the same input selection during both CLI execution modes.
    """
    root = tmp_path / 'run'
    raw = root / 'raw.tif'
    figure = root / 'figures/image.tif'
    _image(raw, 2)
    _image(figure, 1)
    before = figure.read_bytes()
    set_ignored(root, [figure.parent], True)
    adapter = SettingsAdapter()
    adapter.run_dir = str(root)
    adapter.user_name = 'Test'
    adapter.set_runtime_value('execution', execution)
    for step in cst.WORKFLOW_ORDER:
        adapter.set_step_enabled(step, step == cst.StepName.CONVERT)
    start_pipeline(adapter.save(tmp_path / 'settings.toml'), convert_only=True, terminal_progress=False)
    states = discover_saved_states(root)
    assert len(states) == 1 and states[0].original_image.name == raw.name
    assert figure.read_bytes() == before
    assert not (figure.parent / '.acquisition').exists()


def test_reset_preserves_ignored_presentation_files_with_reserved_names(tmp_path: Path) -> None:
    """
    Do not delete presentation assets resembling pipeline outputs during reset.
    """
    folder = tmp_path / 'figures'
    folder.mkdir()
    presentation = folder / cst.ARRAY_RAW
    presentation.write_bytes(b'presentation, not an output')
    set_ignored(tmp_path, [folder], True)
    reset_run(tmp_path)
    assert presentation.read_bytes() == b'presentation, not an output'
