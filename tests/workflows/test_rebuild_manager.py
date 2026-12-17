"""One rebuild manager consumes independent consistency and availability findings."""

from pathlib import Path
from typing import Any

import pytest
from scope_io import ScopeIO
from scope_io.writers.metadata_update import rewrite_metadata

from fisch.environment import constant as cst
from fisch.gui.settings import SettingsAdapter
from fisch.integrity.api import inspect_run
from fisch.integrity.artifacts import ArtifactReport
from fisch.integrity.inputs.availability import AvailabilityReport
from fisch.rebuild import api as rebuilding
from fisch.settings.loader import resolve_step_params
from fisch.settings.registration import resolve_registration_plan
from fisch.settings.models import BGSubSettings, ExtractSettings, RegisterTimeSettings
from fisch.tasks.analysis.extraction.extract import extract
from fisch.tasks.common.artifact_results import save_step_result
from fisch.tasks.common.preparation import load_input_reader
from fisch.run_data.api import input_references
from fisch.steps.api import DEFINITIONS
from fisch.workflows.planning.api import configured_profile
from fisch.run_data.api import ExperimentState, load_experiment_state, save_experiment_state
from workflows.test_repair_track import _legacy_repaired


def _settings(root: Path) -> SettingsAdapter:
    """
    Configure the original raw-tracking and optional repair producers explicitly.
    """
    adapter = SettingsAdapter()
    adapter.run_dir = str(root)
    adapter.user_name = 'Test'
    adapter.set_field_value(cst.StepName.CONVERT, 'channel_labels', ['GFP'])
    adapter.set_segment_channels([{'channel': 'GFP'}])
    adapter.set_field_value(cst.StepName.TRACK, 'channel_to_track', ['GFP'])
    adapter.set_field_value(cst.StepName.TRACK, 'trackastra', {})
    adapter.set_step_enabled(cst.StepName.TRACK, True)
    adapter.set_step_enabled(cst.StepName.REPAIR_TRACK, True)
    adapter.save_to_run_dir()
    return adapter


def _registered_history(root: Path) -> tuple[ExperimentState, SettingsAdapter]:
    """
    Construct a valid background/registration/final-mask/measurement lineage.
    """
    state = _legacy_repaired(root)
    adapter = _settings(root)
    adapter.set_step_enabled(cst.StepName.BG_SUB, True)
    adapter.set_field_value(cst.StepName.BG_SUB, 'sigma', 1.0)
    adapter.set_step_enabled(cst.StepName.REGISTER_TIME, True)
    adapter.set_field_value(cst.StepName.REGISTER_TIME, 'reference_channel', 'GFP')
    for step in (cst.StepName.BG_SUB, cst.StepName.REGISTER_TIME):
        profile = configured_profile(DEFINITIONS[step].profile, adapter.as_mapping())
        settings = DEFINITIONS[step].model_validate(resolve_step_params(step, adapter.as_mapping()[step]))
        assert isinstance(settings, (BGSubSettings, RegisterTimeSettings))
        reader = load_input_reader(state, profile)
        params = settings.to_payload_dict()
        if isinstance(settings, RegisterTimeSettings):
            registration = resolve_registration_plan(settings.context, settings.algorithm, settings.method)
            params.update(algorithm=registration.algorithm, method=registration.method)
        state = state.with_metadata(step_name=step, created_by=profile.distribution,
                                    exported_channel='all', channels_params=params)
        state = save_step_result(reader, reader.get_array().array, reader.channel_labels, state, profile)
    final = state.artifact(cst.ARTI_TRACK_REPAIRED)
    image = state.artifact(cst.ARTI_IMG_TIME)
    assert final is not None and image is not None
    reader = ScopeIO.from_path(final)
    rewrite_metadata(final, reader.reader.metadata.new_revision(input_references([image], final.parent)))
    adapter.set_step_enabled(cst.StepName.EXTRACT, True)
    profile = configured_profile(DEFINITIONS[cst.StepName.EXTRACT].profile, adapter.as_mapping())
    state = extract(ExtractSettings(frame_workers=1), state, profile)[0]
    adapter.save_to_run_dir()
    return state, adapter


def test_missing_intermediate_does_not_invalidate_final_and_report_is_reused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Restore editability using existing inspection findings without a second checker pass.
    """
    state = _legacy_repaired(tmp_path)
    adapter = _settings(tmp_path)
    before = {path: path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()}
    inspection = inspect_run(tmp_path, adapter.as_mapping(), checks=('artifacts', 'availability'), pre_run=False)
    assert isinstance(inspection.artifacts, ArtifactReport) and not inspection.artifacts.conflicts
    assert isinstance(inspection.availability, AvailabilityReport)
    assert not inspection.availability.step_problems
    assert inspection.availability.missing_intermediates[0].workdir == state.workdir

    def no_scan(*args: Any, **kwargs: Any) -> None:
        """
        Fail if planning repeats the supplied integrity inspection.
        """
        pytest.fail('A supplied integrity report must be reused.')

    monkeypatch.setattr('fisch.rebuild.planning.inspect_integrity', no_scan)
    plan = rebuilding.plan_rebuild(tmp_path, inspection=inspection, config=adapter.as_mapping())
    assert plan is not None and plan.scope[state.workdir] == ('segment', 'track')
    assert plan.legacy_series == (state.workdir,)
    assert not plan.master_tables
    assert before == {path: path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()}


def test_one_plan_combines_stale_images_missing_tracks_and_measurements(tmp_path: Path) -> None:
    """
    Combine both dimensions, retaining dependency order and producing every output once.
    """
    state, adapter = _registered_history(tmp_path)
    adapter.set_field_value(cst.StepName.BG_SUB, 'sigma', 2.0)
    adapter.save_to_run_dir()
    plan = rebuilding.plan_rebuild(tmp_path)
    assert plan is not None
    assert plan.scope[state.workdir] == ('bg_sub', 'register_time', 'segment', 'track', 'repair_track', 'extract')
    assert plan.master_tables == (tmp_path / cst.MASTER_QUANTI_NAME,)
    assert plan.legacy_series == (state.workdir,)
    assert len(plan.scope[state.workdir]) == len(set(plan.scope[state.workdir]))


def test_raw_reconstruction_preserves_final_measurements_and_historical_refs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Resolve old references by revision after the former filename contains new raw tracks.
    """
    from test_file_management import mock_rebuild_processing
    from fisch.pipeline import start_pipeline
    state, adapter = _registered_history(tmp_path)
    final = state.artifact(cst.ARTI_TRACK_REPAIRED)
    quant = state.artifact(cst.ARTI_QUANTI)
    assert final is not None and quant is not None
    original = final.read_bytes(), quant.read_bytes()
    plan = rebuilding.plan_rebuild(tmp_path)
    assert plan is not None
    assert cst.StepName.REPAIR_TRACK not in plan.scope[state.workdir]
    assert cst.StepName.EXTRACT not in plan.scope[state.workdir]
    mock_rebuild_processing(monkeypatch, adapter)
    adapter.set_segment_channels([{'channel': 'GFP'}])
    adapter.save_to_run_dir()
    # Settings were intentionally saved after preparing the fake numerical runner.
    plan = rebuilding.plan_rebuild(tmp_path)
    assert plan is not None
    rebuilding.apply(plan, lambda selected: start_pipeline(adapter.save_to_run_dir(), maintenance=selected, terminal_progress=False))
    current = load_experiment_state(state.workdir)
    repaired = current.artifact(cst.ARTI_TRACK_REPAIRED)
    assert repaired is not None
    assert (repaired.read_bytes(), quant.read_bytes()) == original
    assert current.artifact(cst.ARTI_TRACK) is not None
    report = rebuilding.inspect_rebuild(tmp_path)
    assert isinstance(report.artifacts, ArtifactReport) and not report.artifacts.conflicts, report.artifacts


def test_prerun_overwrite_reviews_legacy_preparation_and_runs_normal_engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Offer reconstruction during a normal run and prepare historical roles under its writer lock.
    """
    from test_file_management import mock_rebuild_processing
    from fisch.channel_labels.lock import run_write_guard
    from fisch.pipeline import start_pipeline
    state = _legacy_repaired(tmp_path)
    adapter = _settings(tmp_path)
    mock_rebuild_processing(monkeypatch, adapter)
    adapter.set_segment_channels([{'channel': 'GFP'}])
    adapter.set_field_value(cst.StepName.TRACK, 'overwrite', True)
    settings = adapter.save_to_run_dir()
    reviews: list[ArtifactReport] = []

    def rebuild(report: ArtifactReport) -> str:
        """
        Accept exactly one pre-run review before legacy preparation occurs.
        """
        assert state.artifact(cst.ARTI_TRACK) is None
        assert (state.workdir / cst.MASK_TRACK).is_file()
        reviews.append(report)
        return 'rebuild'

    with run_write_guard(tmp_path):
        start_pipeline(settings, terminal_progress=False, artifact_decision=rebuild)
    assert len(reviews) == 1
    current = load_experiment_state(state.workdir)
    assert current.artifact(cst.ARTI_TRACK) == state.workdir / cst.MASK_TRACK
    assert current.artifact(cst.ARTI_TRACK_REPAIRED) == state.workdir / cst.MASK_TRACK_REPAIRED


def test_nested_writer_guard_still_rejects_another_thread(tmp_path: Path) -> None:
    """
    Allow rebuild's nested file action without allowing a competing writer.
    """
    from concurrent.futures import ThreadPoolExecutor
    from fisch.channel_labels.lock import run_write_guard

    def write() -> None:
        """
        Attempt an independent write context from another thread.
        """
        with run_write_guard(tmp_path):
            pytest.fail('A competing writer acquired the active run lock.')

    with run_write_guard(tmp_path), run_write_guard(tmp_path, reentrant=True), ThreadPoolExecutor(1) as pool:
        with pytest.raises(RuntimeError, match='already active'):
            pool.submit(write).result(timeout=5)
