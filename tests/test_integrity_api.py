"""Public integrity boundaries, report composition and read-only operation."""

from dataclasses import replace
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

from fisch.environment import constant as cst
from fisch.integrity import api
from fisch.integrity.artifacts import ArtifactReport
from fisch.integrity.completion import RunDecision
from fisch.integrity.inputs import InputReport
from fisch.integrity.report import StepArtifactReport, UnavailableInspection
from fisch.integrity.structure import StructureReport
from fisch.run_data.api import save_experiment_state
from fisch.rebuild.api import (inspect_preflight, preview_rebuild)
from test_experiment_exclusion import _series


def test_run_reuses_findings_and_focused_step_matches_without_writes(tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch,
                                                                   ) -> None:
    """
    Build nested results from one scan and reproduce them through focused inspection.
    """
    state = _series(tmp_path)[0]
    config: dict[str, Any] = {"convert": {"enabled": True}}
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    scans = 0
    original = api.artifact_checks.inspect_run

    def inspect(*args: Any, **kwargs: Any) -> ArtifactReport:
        """
        Count dependency scans while retaining the real artifact checks.
        """
        nonlocal scans
        scans += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(api.artifact_checks, "inspect_run", inspect)
    report = api.inspect_run(tmp_path, config)
    assert scans == 1
    assert isinstance(report.structure, StructureReport)
    assert isinstance(report.inputs, InputReport)
    assert isinstance(report.artifacts, ArtifactReport)
    assert report.space is None
    nested = report.steps[state.experiment_id]["convert"]
    assert nested.completion is not None and not isinstance(nested.completion, UnavailableInspection)
    assert nested.completion.is_complete
    assert isinstance(nested.artifacts, StepArtifactReport)
    assert all(any(record is original for original in report.artifacts.records) for record in nested.artifacts.records)

    focused = api.inspect_step(state, "convert", config)
    assert scans == 2
    assert focused == nested
    assert before == {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}


def test_completion_does_not_claim_artifact_validity(tmp_path: Path) -> None:
    """
    Preserve completion of an existing output even when its provenance is unreadable.
    """
    state = _series(tmp_path)[0]
    output = state.artifact(cst.ARTI_IMG_RAW)
    assert output is not None
    output.write_bytes(b"invalid TIFF")
    report = api.inspect_run(tmp_path, {"convert": {"enabled": True}}, checks=("artifacts", "completion"))
    step = report.steps[state.experiment_id]["convert"]
    assert isinstance(step.artifacts, StepArtifactReport) and step.artifacts.conflicts
    assert step.completion is not None and not isinstance(step.completion, UnavailableInspection)
    assert step.completion.is_complete
    pending = api.inspect_step(state, "convert", {"convert": {"params": {"overwrite": True}}})
    assert isinstance(pending.artifacts, StepArtifactReport) and pending.artifacts.conflicts
    assert pending.completion is not None and not isinstance(pending.completion, UnavailableInspection)
    assert pending.completion.pending_items == [0]


def test_missing_output_is_pending_with_both_checks_present(tmp_path: Path) -> None:
    """
    Include artifact findings and Completion even when the step output is missing.
    """
    state = _series(tmp_path)[0]
    output = state.artifact(cst.ARTI_IMG_RAW)
    assert output is not None
    output.unlink()
    step = api.inspect_step(state, "convert", {"convert": {"enabled": True}})
    assert isinstance(step.artifacts, StepArtifactReport)
    assert step.completion is not None and not isinstance(step.completion, UnavailableInspection)
    assert not step.completion.is_complete


def test_structure_prerequisite_is_distinct_from_omitted_inspection(tmp_path: Path) -> None:
    """
    Retain unsupported structure and the reason artifact inspection cannot proceed.
    """
    (tmp_path / "experiment_state.json").write_text("{}")
    report = api.inspect_run(tmp_path, {}, checks=("structure", "artifacts"))
    assert isinstance(report.structure, StructureReport)
    assert report.structure.compatibility.outdated
    assert report.structure.locations is None and report.structure.location_error
    assert isinstance(report.artifacts, UnavailableInspection)
    assert report.inputs is None and report.space is None


def test_failed_requested_check_retains_reason(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Keep an expected read failure distinct from a check that was not requested.
    """
    def unreadable(*args: Any, **kwargs: Any) -> InputReport:
        """
        Simulate an inaccessible source directory.
        """
        raise OSError("source directory is unavailable")

    monkeypatch.setattr(api, "inspect_inputs", unreadable)
    report = api.inspect_run(tmp_path, {}, checks=("inputs",))
    assert isinstance(report.inputs, UnavailableInspection)
    assert "source directory" in report.inputs.reason
    assert report.artifacts is None and not report.steps


def test_space_budget_and_missing_budget_are_explicit(tmp_path: Path) -> None:
    """
    Distinguish an absent operation budget from an actual storage inspection.
    """
    missing = api.inspect_run(tmp_path, {}, checks=("space",))
    assert isinstance(missing.space, UnavailableInspection)
    checked = api.inspect_run(tmp_path, {}, checks=(), required_bytes=1)
    assert checked.space is not None and not isinstance(checked.space, UnavailableInspection)
    assert checked.space.required_bytes == 1 + 16 * 1024**2


def test_workflow_guard_preserves_original_inspection_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Report an expected failure while preserving its exception type for execution callers.
    """
    def unreadable(*args: Any, **kwargs: Any) -> ArtifactReport:
        """
        Simulate a filesystem permission error during artifact inspection.
        """
        raise PermissionError("artifact metadata is inaccessible")

    monkeypatch.setattr(api.artifact_checks, "inspect_run", unreadable)
    report = api.inspect_run(tmp_path, {}, checks=("artifacts",))
    assert isinstance(report.artifacts, UnavailableInspection)
    with pytest.raises(PermissionError, match="artifact metadata is inaccessible"):
        inspect_preflight(tmp_path, {})


def test_excluded_series_are_absent_from_nested_reports(tmp_path: Path) -> None:
    """
    Preserve active-series filtering when assembling run-wide completion results.
    """
    state = _series(tmp_path)[0]
    save_experiment_state(replace(state, excluded=True))
    report = api.inspect_run(tmp_path, {"convert": {"enabled": True}}, checks=("completion",))
    assert not report.steps


def test_only_workflow_planning_adds_rebuild_preview(tmp_path: Path) -> None:
    """
    Keep integrity informative while preserving hypothetical output previews.
    """
    _series(tmp_path)
    config: dict[str, Any] = {"convert": {"enabled": True, "params": {"overwrite": True}}}
    report = api.inspect_run(tmp_path, config, checks=("artifacts",))
    assert isinstance(report.artifacts, ArtifactReport)
    assert not hasattr(report.artifacts, "rebuild_outputs")
    preview = preview_rebuild(report.artifacts, config)
    assert preview.rebuild_outputs
    assert preview == inspect_preflight(tmp_path, config)


def test_inspection_imports_do_not_load_numerical_tasks() -> None:
    """
    Check the public API's dependency boundary in a fresh interpreter.
    """
    result = subprocess.run([sys.executable, "-c",
                             "import sys; import fisch.integrity.api; "
                             "assert not any(name.startswith('fisch.tasks.') and name not in "
                             "('fisch.tasks.api', 'fisch.tasks.inputs') for name in sys.modules); "
                             "assert 'fisch.workflows.runtime.steps.registry' not in sys.modules"],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("pre_run", [False, True])
@pytest.mark.parametrize("output_present", [False, True])
def test_inspection_mode_controls_overwrite_for_run_and_step_completion(tmp_path: Path,
                                                                       pre_run: bool,
                                                                       output_present: bool,
                                                                       ) -> None:
    """
    Keep saved completion in the static view and force overwritten work pending pre-run.
    """
    state = _series(tmp_path)[0]
    output = state.artifact(cst.ARTI_IMG_RAW)
    assert output is not None
    if not output_present:
        output.unlink()
    config = {"convert": {"enabled": True, "params": {"overwrite": True}}}
    before = deepcopy(config)
    run = api.inspect_run(tmp_path, config, checks=("completion",), pre_run=pre_run)
    focused = api.inspect_step(state, "convert", config, pre_run=pre_run)
    assert isinstance(focused.artifacts, StepArtifactReport)
    completion = run.steps[state.experiment_id]["convert"].completion
    assert isinstance(completion, RunDecision)
    assert completion == focused.completion
    assert completion.is_complete == (output_present and not pre_run)
    if pre_run:
        assert api.inspect_run(tmp_path, config, checks=("completion",)) == run
        assert api.inspect_step(state, "convert", config) == focused
    assert config == before


@pytest.mark.parametrize("pre_run", [False, True])
def test_static_channel_completion_ignores_overwrite(tmp_path: Path, pre_run: bool) -> None:
    """
    Preserve channel-level progress in static inspection and reset it for an overwrite pre-run.
    """
    state = _series(tmp_path)[0].with_metadata(step_name=cst.StepName.SEGMENT,
                                              created_by="cellpose-kit",
                                              exported_channel=[1], channels_params={},
                                              )
    config = {"segment": {"enabled": True, "params": {"overwrite": True}}}
    report = api.inspect_step(state, "segment", config, requested_items=(1, 2),
                              pre_run=pre_run,
                              )
    assert isinstance(report.artifacts, StepArtifactReport)
    assert isinstance(report.completion, RunDecision)
    assert report.completion.completed_items == ([] if pre_run else [1])
    assert report.completion.pending_items == ([1, 2] if pre_run else [2])


def test_focused_step_retains_artifact_failure_and_completion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Retain an unavailable artifact check alongside successful Completion inspection.
    """
    state = _series(tmp_path)[0]

    def unreadable(*args: Any, **kwargs: Any) -> ArtifactReport:
        """
        Simulate inaccessible artifact metadata.
        """
        raise PermissionError("artifact metadata is inaccessible")

    monkeypatch.setattr(api.artifact_checks, "inspect_run", unreadable)
    report = api.inspect_step(state, "convert", {"convert": {"enabled": True}})
    assert isinstance(report.artifacts, UnavailableInspection)
    assert report.artifacts.reason == "artifact metadata is inaccessible"
    assert isinstance(report.completion, RunDecision) and report.completion.is_complete


def test_availability_omission_and_failed_inspection_remain_distinct(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Keep unavailable reconstruction findings distinct from an omitted check.
    """
    omitted = api.inspect_run(tmp_path, {}, checks=())
    assert omitted.availability is None

    def unreadable(*args: Any, **kwargs: Any) -> None:
        """
        Simulate an inaccessible intermediate while inspecting availability.
        """
        raise OSError('tracking intermediate is unavailable')

    monkeypatch.setattr(api, 'inspect_availability', unreadable)
    checked = api.inspect_run(tmp_path, {}, checks=('availability',))
    assert isinstance(checked.availability, UnavailableInspection)
    assert 'tracking intermediate' in checked.availability.reason
    assert checked.artifacts is None
