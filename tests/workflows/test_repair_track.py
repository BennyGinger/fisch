"""Independent tracking repair preserves raw inputs and scientific output semantics."""

import importlib
from pathlib import Path

import numpy as np
import pytest
from scope_io import ScopeIO
from tifffile import imwrite

from fisch.environment import constant as cst
from fisch.settings.models import ConvertSettings, RepairTrackSettings
from fisch.tasks.convert import convert
from fisch.tasks.tracking.repair import repair_track
from fisch.tasks.tracking.static_masks import process_static_masks
from fisch.steps.api import DEFINITIONS
from fisch.workflows.planning.api import configured_profile
from fisch.tasks.api import resolve_inputs
from fisch.workflows.planning.api import quantification_mask_kind
from fisch.run_data.api import ExperimentState, save_experiment_state


def _raw_tracks(root: Path) -> ExperimentState:
    """
    Create tiny genuine unrepaired tracking with an explicit role marker.
    """
    path = root / 'input.tif'
    imwrite(path, np.ones((5, 16, 16), dtype=np.uint16), imagej=True, metadata={'axes': 'TYX'})
    state = convert(ConvertSettings(channel_labels=['GFP']), ExperimentState.init(root, path),
                    DEFINITIONS[cst.StepName.CONVERT].profile)[0]
    image = state.artifact(cst.ARTI_IMG)
    assert image is not None
    reader = ScopeIO.from_path(image)
    masks = np.zeros((5, 16, 16), dtype=np.uint16)
    masks[1:4, 4:8, 4:8] = 7
    payload = reader.build_payload(export_channels=['GFP'], artifact_type=cst.ARTI_TRACK,
                                   custom_metadata={'tracking_output_role': 'raw', 'pipeline_meta': {'version': '5.3.0'}})
    payload = payload.new_revision([{'artifact_path': image.name, 'created_at': reader.reader.metadata.artifact.created_at}])
    saved = reader.save_array(masks, output_path=state.workdir / cst.MASK_TRACK, metadata=payload)
    return save_experiment_state(state.with_complete_step(step_name=cst.StepName.TRACK, artifact_kind=cst.ARTI_TRACK, artifact_path=saved))


def test_repair_is_numerically_identical_and_keeps_raw_history(tmp_path: Path) -> None:
    """
    Publish a distinct revision while leaving the source mask pixels and metadata intact.
    """
    state = _raw_tracks(tmp_path)
    raw = state.artifact(cst.ARTI_TRACK)
    assert raw is not None
    before = raw.read_bytes()
    settings = RepairTrackSettings(minimum_appearances=1)
    expected = process_static_masks(ScopeIO.from_path(raw).get_array().array, minimum_appearances=1)
    profile = DEFINITIONS[cst.StepName.REPAIR_TRACK].profile
    repaired = repair_track(settings, state, profile)[0]
    target = repaired.artifact(cst.ARTI_TRACK_REPAIRED)
    assert target is not None and target.name == 'proc_track_repaired.tif'
    np.testing.assert_array_equal(ScopeIO.from_path(target).get_array().array, expected)
    assert raw.read_bytes() == before
    metadata = ScopeIO.from_path(target).reader.metadata
    assert metadata.custom_metadata['tracking_output_role'] == 'repaired'
    references = metadata.artifact.derived_from
    assert isinstance(references, list)
    assert references[0]['artifact_path'] == raw.name
    assert 'repair_track' in metadata.custom_metadata['steps']
    assert repair_track(settings, repaired, profile) == [repaired]


def test_repair_failure_preserves_existing_result_and_raw(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Do not replace a completed result or source when numerical repair fails.
    """
    state = _raw_tracks(tmp_path)
    profile = DEFINITIONS[cst.StepName.REPAIR_TRACK].profile
    result = repair_track(RepairTrackSettings(minimum_appearances=1), state, profile)[0]
    target = result.artifact(cst.ARTI_TRACK_REPAIRED)
    raw = result.artifact(cst.ARTI_TRACK)
    assert target is not None and raw is not None
    before = {path: path.read_bytes() for path in (target, raw)}

    def fail(*args: object, **kwargs: object) -> np.ndarray:
        """
        Inject a numerical error before any publication.
        """
        raise ValueError('injected repair failure')

    monkeypatch.setattr(importlib.import_module('fisch.tasks.tracking.repair'), 'process_static_masks', fail)
    with pytest.raises(ValueError, match='injected repair failure'):
        repair_track(RepairTrackSettings(overwrite=True), result, profile)
    assert all(path.read_bytes() == contents for path, contents in before.items())


def test_repair_never_falls_back_to_segmentation(tmp_path: Path) -> None:
    """
    Require the raw tracking identity even if a segmentation file is available.
    """
    state = _raw_tracks(tmp_path)
    from dataclasses import replace
    artifacts = dict(state.artifacts)
    artifacts[cst.ARTI_SEG] = artifacts.pop(cst.ARTI_TRACK)
    missing = replace(state, artifacts=artifacts, completed_steps=(cst.StepName.CONVERT, cst.StepName.SEGMENT))
    with pytest.raises(ValueError, match='missing tracking'):
        repair_track(RepairTrackSettings(), missing, DEFINITIONS[cst.StepName.REPAIR_TRACK].profile)


def test_enabled_repair_controls_quantification_source(tmp_path: Path) -> None:
    """
    Select repaired masks only when included and never silently use raw when missing.
    """
    state = _raw_tracks(tmp_path)
    config = {'convert': {'enabled': True}, 'track': {'enabled': True}, 'repair_track': {'enabled': True}}
    assert quantification_mask_kind(config) == cst.ARTI_TRACK_REPAIRED
    profile = configured_profile(DEFINITIONS[cst.StepName.EXTRACT].profile, config)
    with pytest.raises(ValueError, match='tracking_repaired'):
        resolve_inputs(state, profile)
    repaired = repair_track(RepairTrackSettings(minimum_appearances=1), state, DEFINITIONS[cst.StepName.REPAIR_TRACK].profile)[0]
    assert resolve_inputs(repaired, profile)[cst.ARTI_TRACK_REPAIRED] == repaired.artifact(cst.ARTI_TRACK_REPAIRED)
    config['repair_track']['enabled'] = False
    profile = configured_profile(DEFINITIONS[cst.StepName.EXTRACT].profile, config)
    assert cst.ARTI_TRACK in resolve_inputs(repaired, profile)
    assert cst.ARTI_TRACK_REPAIRED not in resolve_inputs(repaired, profile)


def _legacy_repaired(root: Path) -> ExperimentState:
    """
    Create a historical combined output with recorded repair parameters.
    """
    from fisch.settings.models import TrackSettings
    from fisch.run_data.api import save_experiment_state, load_experiment_state
    state = _raw_tracks(root)
    raw = state.artifact(cst.ARTI_TRACK)
    assert raw is not None
    reader = ScopeIO.from_path(raw)
    old = reader.reader.metadata.dump()
    old['custom_metadata'].pop('tracking_output_role', None)
    old['custom_metadata']['steps']['track'] = {
        'params': {**TrackSettings(channel_to_track=['GFP']).to_payload_dict(),
                   'postprocess': {'enabled': True, **RepairTrackSettings().model_dump()}}}
    from scope_io.metadata.models import ImageMetadata
    reader.save_array(reader.get_array().array, output_path=raw, metadata=ImageMetadata.from_dict(old))
    save_experiment_state(state)
    return load_experiment_state(state.workdir, run_dir=root)


def test_legacy_repaired_final_is_read_only_interpreted_and_reusable(tmp_path: Path) -> None:
    """
    Expose the historical final without fabricating raw masks or a Repair event.
    """
    from fisch.integrity.inputs.availability import availability_problems
    state = _legacy_repaired(tmp_path)
    final = state.artifact(cst.ARTI_TRACK_REPAIRED)
    assert final is not None and final.name == cst.MASK_TRACK
    assert state.artifact(cst.ARTI_TRACK) is None
    before = final.read_bytes()
    assert 'repair_track' not in ScopeIO.from_path(final).reader.metadata.custom_metadata['steps']
    config = {'track': {'enabled': True, 'params': {'channel_to_track': ['GFP']}}, 'repair_track': {'enabled': True}}
    assert not availability_problems([state], config)
    config['repair_track']['params'] = {'overwrite': True}
    assert 'repair_track' in availability_problems([state], config)
    assert final.read_bytes() == before
    config['repair_track'].pop('params')
    from fisch.integrity.artifacts import inspect_run
    report = inspect_run(tmp_path, config, states=[state], pre_run=False)
    assert not report.conflicts, report.describe()


def test_legacy_role_update_preserves_history_and_has_backup(tmp_path: Path) -> None:
    """
    Rename the verified final transactionally, retaining its exact historical bytes.
    """
    from fisch.file_management.tracking_legacy import relocate_legacy_tracking
    from fisch.run_data.api import load_experiment_state
    state = _legacy_repaired(tmp_path)
    old = state.workdir / cst.MASK_TRACK
    before = old.read_bytes()
    relocate_legacy_tracking(tmp_path, [state])
    target = state.workdir / cst.MASK_TRACK_REPAIRED
    assert target.read_bytes() == before
    assert not old.exists()
    assert load_experiment_state(state.workdir).artifact(cst.ARTI_TRACK_REPAIRED) == target
    from fisch.run_data.layout import experiment_backup
    assert any(path.name == cst.MASK_TRACK for path in experiment_backup(state.workdir).rglob('*'))


def test_legacy_role_update_rolls_back_state_and_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Keep the final and durable state unchanged if publishing the new role fails.
    """
    import fisch.file_management.tracking_legacy as migration
    from fisch.run_data.layout import experiment_state_path
    state = _legacy_repaired(tmp_path)
    old = state.workdir / cst.MASK_TRACK
    state_path = experiment_state_path(state.workdir)
    before = old.read_bytes(), state_path.read_bytes()

    def fail(value: ExperimentState) -> ExperimentState:
        """
        Inject a durable-state publication failure.
        """
        raise OSError('injected state failure')

    monkeypatch.setattr(migration, 'save_experiment_state', fail)
    with pytest.raises(OSError, match='injected state failure'):
        migration.relocate_legacy_tracking(tmp_path, [state])
    assert (old.read_bytes(), state_path.read_bytes()) == before
    assert not (state.workdir / cst.MASK_TRACK_REPAIRED).exists()


def test_availability_requires_each_selected_tracking_channel(tmp_path: Path) -> None:
    """
    Reject an absent selected channel before model execution, including repair-only plans.
    """
    from dataclasses import replace
    from fisch.integrity.inputs.availability import availability_problems
    state = _raw_tracks(tmp_path)
    artifacts = dict(state.artifacts)
    artifacts[cst.ARTI_SEG] = artifacts[cst.ARTI_TRACK]
    state = replace(state, artifacts=artifacts, completed_steps=(cst.StepName.CONVERT,))
    config = {'track': {'enabled': True, 'params': {'channel_to_track': ['Missing']}}}
    assert 'lacks channels: Missing' in availability_problems([state], config)['track']
    config = {'repair_track': {'enabled': True}}
    assert not availability_problems([state], config)


def test_actual_repair_runs_in_spawned_worker(tmp_path: Path) -> None:
    """
    Exercise numerical repair, header handling and durable publication across spawn.
    """
    from fisch.workflows.runtime.resources import ScientificWorkers
    state = _raw_tracks(tmp_path)
    profile = DEFINITIONS[cst.StepName.REPAIR_TRACK].profile
    with ScientificWorkers(repair_workers=1) as workers:
        result = workers.run(repair_track, RepairTrackSettings(minimum_appearances=1), state, profile)[0]
    target = result.artifact(cst.ARTI_TRACK_REPAIRED)
    assert target is not None and target.is_file()
    assert state.artifact(cst.ARTI_TRACK) == result.artifact(cst.ARTI_TRACK)


def test_compacted_analysis_uses_retained_role_and_stays_compacted(tmp_path: Path) -> None:
    """
    Rerun real quantification on retained masks without restoring processing rights.
    """
    from fisch.file_management.compaction import apply_compaction
    from fisch.file_management.compaction import plan_compaction
    from fisch.run_data.api import load_experiment_state
    from fisch.gui.settings import SettingsAdapter
    from fisch.tasks.analysis.extraction.extract import extract
    from fisch.settings.models import ExtractSettings
    from fisch.integrity.artifacts import inspect_run
    from fisch.integrity.inputs.availability import availability_problems
    state = _raw_tracks(tmp_path)
    adapter = SettingsAdapter()
    adapter.run_dir = str(tmp_path)
    adapter.user_name = 'Test'
    adapter.set_field_value(cst.StepName.CONVERT, 'channel_labels', ['GFP'])
    adapter.set_field_value(cst.StepName.TRACK, 'channel_to_track', ['GFP'])
    adapter.set_step_enabled(cst.StepName.TRACK, True)
    adapter.save_to_run_dir()
    apply_compaction(plan_compaction(tmp_path))
    compacted = load_experiment_state(state.workdir, run_dir=tmp_path)
    assert compacted.compacted
    config = adapter.as_mapping()
    config['extract']['enabled'] = True
    config['extract']['params']['overwrite'] = True
    assert not availability_problems([compacted], config)
    assert not inspect_run(tmp_path, config, states=[compacted]).conflicts
    profile = configured_profile(DEFINITIONS[cst.StepName.EXTRACT].profile, config)
    result = extract(ExtractSettings(overwrite=True, frame_workers=1), compacted, profile)[0]
    assert result.compacted
    assert result.artifact(cst.ARTI_QUANTI) is not None
    assert load_experiment_state(state.workdir).compacted


def test_missing_raw_plan_adds_only_needed_producers(tmp_path: Path) -> None:
    """
    Offer raw reconstruction while preserving the verified repaired final and tables.
    """
    from fisch.gui.settings import SettingsAdapter
    from fisch.rebuild.api import (plan_tracking_intermediates, execution_config)
    state = _legacy_repaired(tmp_path)
    adapter = SettingsAdapter()
    adapter.run_dir = str(tmp_path)
    adapter.user_name = 'Test'
    adapter.set_field_value(cst.StepName.CONVERT, 'channel_labels', ['GFP'])
    adapter.set_segment_channels([{'channel': 'GFP'}])
    adapter.set_field_value(cst.StepName.TRACK, 'channel_to_track', ['GFP'])
    adapter.set_step_enabled(cst.StepName.TRACK, True)
    adapter.set_step_enabled(cst.StepName.REPAIR_TRACK, True)
    adapter.save_to_run_dir()
    plan = plan_tracking_intermediates(tmp_path)
    assert plan is not None
    assert plan.scope[state.workdir] == ('segment', 'track')
    config = execution_config(adapter.as_mapping(), plan)
    assert config['track']['enabled']
    assert not config['repair_track']['enabled']
    assert not config['extract']['enabled']
