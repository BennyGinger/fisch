"""Combined tables obey the same overwrite, bypass and retention choices as other results."""

from dataclasses import replace
from collections.abc import Mapping
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest
from scope_io import ScopeIO

from fisch.environment import constant as cst
from fisch.gui.settings import SettingsAdapter
from fisch.pipeline import start_pipeline
from fisch.settings.loader import resolve_step_params
from fisch.settings.models import SettingsModel
from fisch.tasks.analysis.aggregate import save_master_analysis_table
from fisch.tasks.common.artifact_results import complete_step_result, save_step_result
from fisch.tasks.common.table_results import save_parquet
from fisch.tasks.common.preparation import load_input_reader
from fisch.run_data.api import read_metadata
from fisch.tasks.common.artifact_results import revision_payload
from fisch.integrity.artifacts import inspect_run, outdated_master_tables
from fisch.run_data.api import MEMBERSHIP_KEY
from fisch.workflows.definitions.inputs import configured_profile
from fisch.workflows.definitions.models import StepProfile
from fisch.workflows.definitions.registry import REGISTRY
from fisch.run_data.api import ExperimentState, discover_saved_states, save_experiment_state
from fisch.input_selection import set_excluded
from test_experiment_exclusion import _series


def _measurements(label: str) -> pd.DataFrame:
    """
    Provide a minimal valid quantification result for real master aggregation.
    """
    return pd.DataFrame({'object_name': ['segmentation'], 'object_channel': [label],
                         'label': [1], 'frame': [1], 'intensity_mean': [10.0]})


def _run_with_table(root: Path, *, stale: bool = True) -> tuple[SettingsAdapter, ExperimentState, Path]:
    """
    Create real outputs with optionally outdated quantification input provenance.
    """
    state = _series(root)[0]
    source = state.artifact(cst.ARTI_IMG_RAW)
    assert source is not None
    reader = ScopeIO.from_path(source)
    label = reader.channel_labels[0]
    adapter = SettingsAdapter()
    adapter.run_dir = str(root)
    adapter.user_name = 'Test'
    adapter.set_runtime_value('execution', 'batch')
    for step in cst.WORKFLOW_ORDER:
        adapter.set_step_enabled(step, step in (cst.StepName.BG_SUB, cst.StepName.SEGMENT, cst.StepName.EXTRACT))
    adapter.set_field_value(cst.StepName.CONVERT, 'channel_labels', [label])
    adapter.set_segment_channels([{'channel': label}])
    adapter.set_field_value(cst.StepName.SEGMENT, 'execution', 'thread')
    config = adapter.as_mapping()
    profile = configured_profile(REGISTRY[cst.StepName.BG_SUB].profile, config)
    settings = REGISTRY[cst.StepName.BG_SUB].model_validate(resolve_step_params(cst.StepName.BG_SUB, config[cst.StepName.BG_SUB]))
    state = state.with_metadata(step_name=cst.StepName.BG_SUB, created_by=profile.distribution,
                                exported_channel='all', channels_params=settings.to_payload_dict())
    state = save_step_result(reader, reader.get_array().array.astype(np.float32), reader.channel_labels, state, profile)
    image = state.artifact(cst.ARTI_IMG_BGSUB)
    assert image is not None
    reader = ScopeIO.from_path(image)
    profile = configured_profile(REGISTRY[cst.StepName.SEGMENT].profile, config)
    state = save_step_result(reader, np.ones_like(reader.get_array().array, dtype=np.uint16), reader.channel_labels, state, profile)
    mask = state.artifact(cst.ARTI_SEG)
    assert mask is not None
    payload = reader.metadata.with_artifact(artifact_type=cst.ARTI_QUANTI).new_revision([
        {'artifact_path': image.name, 'created_at': 'older image revision' if stale else read_metadata(image).artifact.created_at},
        {'artifact_path': mask.name, 'created_at': read_metadata(mask).artifact.created_at}])
    table = save_parquet(_measurements(label), state.workdir / cst.QUANTI_NAME, payload)
    state = state.with_complete_step(step_name=cst.StepName.EXTRACT, artifact_kind=cst.ARTI_QUANTI, artifact_path=table)
    save_experiment_state(state)
    master = save_master_analysis_table([state], root, artifact_kind=cst.ARTI_QUANTI, output_name=cst.MASTER_QUANTI_NAME)
    assert master is not None
    return adapter, state, master


def _mock_processing(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """
    Publish genuine revisions without running a segmentation model or numerical extraction.
    """
    processed: list[str] = []

    def process(settings: SettingsModel, state: ExperimentState, profile: StepProfile) -> list[ExperimentState]:
        """
        Reuse completed steps or write a new result with real input provenance.
        """
        existing = state.artifact(profile.output_artifact)
        if existing is not None and existing.is_file() and not settings.overwrite:
            return [state]
        processed.append(str(profile.step_name))
        reader = load_input_reader(state, profile)
        if profile.step_name == cst.StepName.EXTRACT:
            payload = revision_payload(reader, state, profile, export_channels=reader.channel_labels)
            output = save_parquet(_measurements(reader.channel_labels[0]), state.workdir / profile.output_name, payload)
            return [complete_step_result(state, profile, output)]
        array = reader.get_array().array
        pixels = np.ones_like(array, dtype=np.uint16) if profile.step_name == cst.StepName.SEGMENT else array.astype(np.float32) + 1
        return [save_step_result(reader, pixels, reader.channel_labels, state, profile)]

    for step in (cst.StepName.BG_SUB, cst.StepName.SEGMENT, cst.StepName.EXTRACT):
        monkeypatch.setitem(REGISTRY, step, replace(REGISTRY[step], item_runner=process))
    return processed


@pytest.mark.parametrize('engine', ['batch', 'conveyor'])
@pytest.mark.parametrize('decision', ['selected', 'rebuild', 'continue', 'bypass'])
def test_tables_follow_normal_artifact_choices(tmp_path: Path,
                                              monkeypatch: pytest.MonkeyPatch,
                                              engine: str,
                                              decision: str,
                                              ) -> None:
    """
    Retain stale tables byte-for-byte unless rebuilding their included analysis is selected.
    """
    adapter, state, master = _run_with_table(tmp_path)
    adapter.set_runtime_value('execution', engine)
    adapter.set_field_value(cst.StepName.BG_SUB, 'overwrite', decision != 'continue')
    if decision == 'bypass':
        adapter.set_step_enabled(cst.StepName.SEGMENT, False)
        adapter.set_step_enabled(cst.StepName.EXTRACT, False)
    calls = _mock_processing(monkeypatch)
    files = [state.workdir / name for name in (cst.MASK_SEG, cst.QUANTI_NAME)] + [master]
    before = {path: path.read_bytes() for path in files}
    reviewed: list[Any] = []

    def choose(report: Any) -> str:
        """
        Choose the same action exposed by the review dialog for ordinary artifacts.
        """
        reviewed.append(report)
        assert report.outdated_masters == (master,)
        return decision

    start_pipeline(adapter.save_to_run_dir(), artifact_decision=choose, terminal_progress=False)
    assert bool(reviewed) == (decision != 'bypass')
    assert calls == ([] if decision == 'continue' else ['bg_sub', 'segment', 'extract'] if decision == 'rebuild' else ['bg_sub'])
    if decision == 'rebuild':
        assert master.read_bytes() != before[master]
    else:
        assert all(path.read_bytes() == previous for path, previous in before.items())
    report = inspect_run(tmp_path, adapter.as_mapping(), pre_run=False)
    assert bool(report.outdated_masters) == (decision != 'rebuild')
    if decision == 'bypass':
        assert not report.needs_decision
        assert any('extract' in warning for warning in report.warnings)


@pytest.mark.parametrize('decision', ['continue', 'selected', 'rebuild'])
def test_changed_membership_can_be_retained_or_rebuilt(tmp_path: Path, decision: str) -> None:
    """
    Let the user retain an outdated combined table even when all its experiments are excluded.
    """
    adapter, state, master = _run_with_table(tmp_path)
    before = master.read_bytes()
    set_excluded(tmp_path, [state.workdir], True)
    start_pipeline(adapter.save_to_run_dir(), artifact_decision=lambda report: decision, terminal_progress=False)
    if decision != 'rebuild':
        assert master.read_bytes() == before
        assert inspect_run(tmp_path, adapter.as_mapping()).outdated_masters == (master,)
    else:
        assert not master.exists()


def test_overwriting_final_analysis_does_not_prompt_for_its_own_master(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Refresh a selected analysis and its combined output without an extra downstream decision.
    """
    adapter, _, master = _run_with_table(tmp_path)
    table = pq.read_table(master)
    metadata = {**(table.schema.metadata or {}), MEMBERSHIP_KEY: b'[]'}
    pq.write_table(table.replace_schema_metadata(metadata), master)
    adapter.set_field_value(cst.StepName.EXTRACT, 'overwrite', True)
    processed = _mock_processing(monkeypatch)
    report = inspect_run(tmp_path, adapter.as_mapping())
    assert report.outdated_masters == (master,)
    assert not report.needs_decision
    start_pipeline(adapter.save_to_run_dir(),
                   artifact_decision=lambda report: pytest.fail('A selected final analysis can refresh its own master.'),
                   terminal_progress=False)
    assert processed == ['extract']
    assert not inspect_run(tmp_path, adapter.as_mapping(), pre_run=False).outdated_masters


def test_unmeasured_conversion_is_pending_work_without_master_inputs(tmp_path: Path) -> None:
    """
    Keep future measurements under Completion without requiring a master input.
    """
    from fisch.integrity import api
    from fisch.integrity.artifacts import ArtifactReport
    from fisch.integrity.completion import RunDecision

    state = _series(tmp_path)[0]
    config = {"convert": {"enabled": True, "params": {"overwrite": True}},
              "segment": {"enabled": True}, "extract": {"enabled": True}}
    report = api.inspect_run(tmp_path, config, checks=("artifacts", "completion"))
    assert isinstance(report.artifacts, ArtifactReport)
    assert not report.artifacts.outdated_masters
    assert not report.artifacts.conflicts
    pending = report.steps[state.experiment_id]["extract"].completion
    assert isinstance(pending, RunDecision) and not pending.is_complete


@pytest.mark.parametrize("stamped", [False, True])
@pytest.mark.parametrize("excluded", [False, True])
def test_unmeasured_series_does_not_change_master_membership(tmp_path: Path,
                                                           stamped: bool,
                                                           excluded: bool,
                                                           ) -> None:
    """
    Ignore active or excluded raw-only series, including masters without membership metadata.
    """
    adapter, measured, master = _run_with_table(tmp_path, stale=False)
    new_root = tmp_path / "new"
    new_root.mkdir()
    unmeasured = _series(new_root)[0]
    if excluded:
        set_excluded(tmp_path, [unmeasured.workdir], True)
    if not stamped:
        table = pq.read_table(master)
        metadata = dict(table.schema.metadata or {})
        metadata.pop(MEMBERSHIP_KEY)
        pq.write_table(table.replace_schema_metadata(metadata), master)
    before = master.read_bytes()
    report = inspect_run(tmp_path, adapter.as_mapping())
    assert not report.outdated_masters and not report.conflicts
    assert master.read_bytes() == before

    save_master_analysis_table(discover_saved_states(tmp_path), tmp_path,
                               artifact_kind=cst.ARTI_QUANTI, output_name=cst.MASTER_QUANTI_NAME,
                               )
    recorded = json.loads((pq.read_schema(master).metadata or {})[MEMBERSHIP_KEY])
    measurement = measured.artifact(cst.ARTI_QUANTI)
    assert measurement is not None
    assert recorded == [f"{measured.portable_experiment_id}:{read_metadata(measurement).artifact.created_at}"]
    assert not outdated_master_tables(tmp_path, discover_saved_states(tmp_path))


@pytest.mark.parametrize("change", ["added", "revised", "removed"])
def test_master_tracks_available_measurement_revisions(tmp_path: Path, change: str) -> None:
    """
    Invalidate a master when its actual measurement inputs appear, change or disappear.
    """
    _, state, master = _run_with_table(tmp_path, stale=False)
    measurement = state.artifact(cst.ARTI_QUANTI)
    assert measurement is not None
    before = master.read_bytes()
    if change == "added":
        new_root = tmp_path / "new"
        new_root.mkdir()
        added = _series(new_root)[0]
        raw = added.artifact(cst.ARTI_IMG_RAW)
        assert raw is not None
        metadata = read_metadata(raw)
        payload = metadata.with_artifact(artifact_type=cst.ARTI_QUANTI).new_revision([
            {"artifact_path": raw.name, "created_at": metadata.artifact.created_at}])
        path = save_parquet(_measurements("C1"), added.workdir / cst.QUANTI_NAME, payload)
        save_experiment_state(added.with_complete_step(step_name=cst.StepName.EXTRACT,
                                                       artifact_kind=cst.ARTI_QUANTI, artifact_path=path,
                                                       ))
    elif change == "revised":
        metadata = read_metadata(measurement)
        references = metadata.artifact.derived_from
        assert isinstance(references, list)
        save_parquet(pd.read_parquet(measurement), measurement, metadata.new_revision(references))
    else:
        measurement.unlink()
    assert outdated_master_tables(tmp_path, discover_saved_states(tmp_path)) == (master,)
    assert master.read_bytes() == before


@pytest.mark.parametrize("overwritten", [cst.StepName.BG_SUB, cst.StepName.EXTRACT])
def test_pre_run_measurement_impact_marks_master_without_missing_series_prerequisites(tmp_path: Path,
                                                                                    overwritten: cst.StepName,
                                                                                    ) -> None:
    """
    Predict master invalidation through existing measurements without requiring future ones.
    """
    adapter, _, master = _run_with_table(tmp_path, stale=False)
    new_root = tmp_path / "new"
    new_root.mkdir()
    unmeasured = _series(new_root)[0]
    adapter.set_field_value(overwritten, "overwrite", True)
    config = adapter.as_mapping()
    before = master.read_bytes()
    assert not inspect_run(tmp_path, config, pre_run=False).outdated_masters
    report = inspect_run(tmp_path, config)
    assert report.outdated_masters == (master,)
    assert not report.conflicts
    assert not any(record.step == cst.StepName.EXTRACT and record.path.parent == unmeasured.workdir
                   for record in report.records)
    assert master.read_bytes() == before


def test_conversion_only_reports_existing_master_integrity_without_rebuilding(tmp_path: Path,
                                                                             monkeypatch: pytest.MonkeyPatch,
                                                                             ) -> None:
    """
    Inspect a stale master during conversion while preserving the requested operation scope.
    """
    import fisch.pipeline as pipeline
    from fisch.integrity.artifacts import ArtifactReport

    adapter, _, master = _run_with_table(tmp_path)
    before = master.read_bytes()
    reports: list[ArtifactReport] = []
    original = pipeline.inspect_run

    def inspect(root: Path, config: Mapping[str, Any], **kwargs: Any) -> ArtifactReport:
        """
        Observe the ordinary preflight used by a real conversion-only launch.
        """
        report = original(root, config, **kwargs)
        reports.append(report)
        return report

    monkeypatch.setattr(pipeline, "inspect_run", inspect)
    start_pipeline(adapter.save_to_run_dir(), convert_only=True, terminal_progress=False,
                   artifact_decision=lambda report: pytest.fail("Disabled analyses must not require a rebuild choice."),
                   )
    assert len(reports) == 1 and reports[0].outdated_masters == (master,)
    assert master.read_bytes() == before


def test_static_view_omits_missing_master_but_pre_run_reports_required_output(tmp_path: Path) -> None:
    """
    Report an absent combined output pre-run only when measurement inputs exist.
    """
    from fisch.integrity import api
    from fisch.integrity.artifacts import ArtifactReport

    adapter, _, master = _run_with_table(tmp_path, stale=False)
    master.unlink()
    config = adapter.as_mapping()
    static = api.inspect_run(tmp_path, config, checks=("artifacts",), pre_run=False)
    pending = api.inspect_run(tmp_path, config, checks=("artifacts",), pre_run=True)
    assert isinstance(static.artifacts, ArtifactReport)
    assert isinstance(pending.artifacts, ArtifactReport)
    assert not static.artifacts.conflicts and not pending.artifacts.conflicts
    assert not static.artifacts.outdated_masters
    assert pending.artifacts.outdated_masters == (master,)
    assert not master.exists()
