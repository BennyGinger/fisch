"""Incremental inspections retain the authoritative full-check findings."""

from pathlib import Path
from typing import Any

import pytest
from scope_io.writers.metadata_update import rewrite_metadata

from fisch.integrity import api
from fisch.run_data.api import read_metadata
from test_integrity_api import _series


def test_unchanged_session_reuses_completed_findings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Reconcile unchanged physical facts without invoking the scientific checkers.
    """
    _series(tmp_path)
    session = api.InspectionSession(tmp_path)
    config: dict[str, Any] = {'convert': {'enabled': True}}
    original = session.refresh(config)

    def unexpected(*args: Any, **kwargs: Any) -> None:
        """
        Fail if unchanged reconciliation launches another inspection.
        """
        pytest.fail('Unchanged session repeated integrity checks.')

    monkeypatch.setattr(api, 'inspect_run', unexpected)
    assert session.refresh(config) is original


def test_changed_artifact_matches_fresh_findings(tmp_path: Path) -> None:
    """
    Recheck changed revisions while preserving the same full report semantics.
    """
    state = _series(tmp_path)[0]
    session = api.InspectionSession(tmp_path)
    config: dict[str, Any] = {'convert': {'enabled': True}}
    session.refresh(config)
    image = state.artifact('image_raw')
    assert image is not None
    rewrite_metadata(image, read_metadata(image).new_revision())
    refreshed = session.refresh(config, paths=(image,))
    assert refreshed.report == api.inspect_run(tmp_path, config, pre_run=False)


def test_settings_and_missing_output_match_full_inspection(tmp_path: Path) -> None:
    """
    Reevaluate settings and deleted output prerequisites using the existing rules.
    """
    state = _series(tmp_path)[0]
    session = api.InspectionSession(tmp_path)
    config: dict[str, Any] = {'convert': {'enabled': True}}
    session.refresh(config)
    config['convert']['params'] = {'channel_labels': ['changed']}
    assert session.refresh(config).report == api.inspect_run(tmp_path, config, pre_run=False)
    image = state.artifact('image_raw')
    assert image is not None
    image.unlink()
    assert session.refresh(config, paths=(image,)).report == api.inspect_run(tmp_path, config, pre_run=False)


def test_changed_experiment_reuses_other_artifact_findings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Reinspect one series without reparsing another series or changing record order.
    """
    first, second = tmp_path / 'first', tmp_path / 'second'
    first.mkdir()
    second.mkdir()
    states = [*_series(first), *_series(second)]
    config: dict[str, Any] = {'convert': {'enabled': True}}
    session = api.InspectionSession(tmp_path)
    baseline = session.refresh(config)
    assert isinstance(baseline.report.artifacts, api.artifact_checks.ArtifactReport)
    image = states[0].artifact('image_raw')
    assert image is not None
    rewrite_metadata(image, read_metadata(image).new_revision())
    import fisch.integrity.artifacts.inventory as inventory
    original = inventory._record
    visited: list[Path] = []

    def record(path: Path, step: str | None, problem: str = '') -> api.artifact_checks.ArtifactRecord:
        """
        Count fresh record interpretation while preserving real validation.
        """
        visited.append(path)
        return original(path, step, problem)

    monkeypatch.setattr(inventory, '_record', record)
    refreshed = session.refresh(config, paths=(image,))
    assert image in visited
    assert all(path.parent == image.parent for path in visited)
    assert refreshed.report == api.inspect_run(tmp_path, config, pre_run=False)


def test_reincluded_experiment_is_checked_against_fresh_state(tmp_path: Path) -> None:
    """
    Reinspect formerly excluded results even when absent from the cached report.
    """
    from dataclasses import replace
    from fisch.run_data.api import save_experiment_state
    states = _series(tmp_path)
    state = states[0]
    image = state.artifact('image_raw')
    assert image is not None
    metadata = read_metadata(image)
    rewrite_metadata(image, metadata.new_revision([{'artifact_path': 'missing.tif', 'created_at': metadata.artifact.created_at}]))
    save_experiment_state(replace(state, excluded=True))
    config: dict[str, Any] = {'convert': {'enabled': True}}
    session = api.InspectionSession(tmp_path)
    session.refresh(config)
    save_experiment_state(replace(state, excluded=False))
    state_files = [path for path in session.snapshot.inventory.files if path.name == 'experiment_state.json'] if session.snapshot else []
    refreshed = session.refresh(config, paths=state_files)
    assert refreshed.report == api.inspect_run(tmp_path, config, pre_run=False)
    assert isinstance(refreshed.report.artifacts, api.artifact_checks.ArtifactReport)
    assert refreshed.report.artifacts.conflicts


def test_unchanged_raw_metadata_is_not_reopened(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Reuse acquisition dimensions across unrelated result updates.
    """
    from fisch.integrity.inputs import inspect_raw_inputs
    states = _series(tmp_path)
    sources = [states[0].original_image]
    first = inspect_raw_inputs(tmp_path, sources, states=states)

    def unexpected(path: Path) -> None:
        """
        Fail if the unchanged acquisition header is parsed again.
        """
        pytest.fail('Unchanged raw metadata was reopened.')

    monkeypatch.setattr('fisch.integrity.inputs.raw.ScopeIO.from_path', unexpected)
    assert inspect_raw_inputs(tmp_path, sources, states=states) == first


def test_upstream_revision_rechecks_unchanged_downstream_results(tmp_path: Path) -> None:
    """
    Invalidate dependent masks and measurements despite unchanged output bytes.
    """
    from workflows.test_rebuild_manager import _registered_history
    state, adapter = _registered_history(tmp_path)
    config = adapter.as_mapping()
    session = api.InspectionSession(tmp_path)
    session.refresh(config)
    image = state.artifact('image_raw')
    quantification = state.artifact('quantification')
    assert image is not None and quantification is not None
    before = quantification.read_bytes()
    rewrite_metadata(image, read_metadata(image).new_revision())
    refreshed = session.refresh(config, paths=(image,))
    assert quantification.read_bytes() == before
    assert refreshed.report == api.inspect_run(tmp_path, config, pre_run=False)
    assert isinstance(refreshed.report.artifacts, api.artifact_checks.ArtifactReport)
    assert any(record.path == quantification for record in refreshed.report.artifacts.conflicts)


def test_reconciliation_detects_change_without_completion_notification(tmp_path: Path) -> None:
    """
    Discover an output revision left by a failed run even without a change hint.
    """
    state = _series(tmp_path)[0]
    image = state.artifact('image_raw')
    assert image is not None
    session = api.InspectionSession(tmp_path)
    config: dict[str, Any] = {'convert': {'enabled': True}}
    original = session.refresh(config)
    rewrite_metadata(image, read_metadata(image).new_revision())
    refreshed = session.refresh(config)
    assert refreshed is not original
    assert refreshed.report == api.inspect_run(tmp_path, config, pre_run=False)


def test_shared_preflight_builds_inventory_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Share one physical scan across CLI structure, input and artifact checks.
    """
    _series(tmp_path)
    original = api.build_inventory
    calls: list[Path] = []

    def build(root: Path) -> api.RunInventory:
        """
        Count physical scans while preserving the authoritative inventory.
        """
        calls.append(root)
        return original(root)

    monkeypatch.setattr(api, 'build_inventory', build)
    report = api.inspect_run(tmp_path, {'convert': {'enabled': True}})
    assert calls == [tmp_path]
    assert isinstance(report.inventory, api.RunInventory)
    assert isinstance(report.artifacts, api.artifact_checks.ArtifactReport)


@pytest.mark.parametrize('checks', [('space',), ()])
def test_nonfilesystem_checks_do_not_scan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, checks: tuple[api.IntegrityDomain, ...]) -> None:
    """
    Keep space-only and omitted inspections independent from directory discovery.
    """
    def unexpected(root: Path) -> None:
        """
        Reject unnecessary inventory work for a space-only request.
        """
        pytest.fail('A filesystem scan was not requested.')

    monkeypatch.setattr(api, 'build_inventory', unexpected)
    report = api.inspect_run(tmp_path, {}, checks=checks)
    assert report.inventory is None


def test_scan_error_is_explicit_in_requested_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Preserve unreadable inventory reasons rather than claiming clean inspection.
    """
    def unreadable(root: Path) -> None:
        """
        Simulate an inaccessible directory during shared discovery.
        """
        raise PermissionError('run folder unavailable')

    monkeypatch.setattr(api, 'build_inventory', unreadable)
    report = api.inspect_run(tmp_path, {})
    assert isinstance(report.inventory, api.UnavailableInspection)
    assert report.structure is report.inventory and report.inputs is report.inventory
    assert report.artifacts is report.inventory and report.availability is report.inventory
    assert 'run folder unavailable' in report.inventory.reason
    omitted = api.inspect_run(tmp_path, {}, checks=('completion',))
    assert isinstance(omitted.inventory, api.UnavailableInspection)
    assert omitted.structure is None and omitted.inputs is None and omitted.artifacts is None


def test_unrelated_changes_update_inventory_without_scientific_inspection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Refresh sizes for logs and presentations while reusing all scientific findings.
    """
    _series(tmp_path)
    config: dict[str, Any] = {'convert': {'enabled': True}}
    session = api.InspectionSession(tmp_path)
    baseline = session.refresh(config)
    log = tmp_path / '.pipeline/logs/run.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text('progress')
    note = tmp_path / 'presentation.txt'
    note.write_text('figure notes')

    def unexpected(*args: Any, **kwargs: Any) -> None:
        """
        Reject scientific checker composition for unrelated files.
        """
        pytest.fail('Unrelated files triggered integrity.')

    monkeypatch.setattr(api, 'inspect_run', unexpected)
    refreshed = session.refresh(config)
    assert refreshed.inventory.total_bytes > baseline.inventory.total_bytes
    assert refreshed.report.artifacts is baseline.report.artifacts
    assert refreshed.report.structure is baseline.report.structure
    assert refreshed.report.inputs is baseline.report.inputs
    assert session.refresh(config, paths=(tmp_path,)).report.artifacts is baseline.report.artifacts


def test_unavailable_initial_inspection_is_retried_without_file_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Do not cache a transient incomplete inspection as a reusable successful baseline.
    """
    from dataclasses import replace
    _series(tmp_path)
    config: dict[str, Any] = {'convert': {'enabled': True}}
    original = api.inspect_run
    calls = 0

    def temporary_failure(*args: Any, **kwargs: Any) -> api.RunIntegrityReport:
        """
        Fail a requested domain once while preserving the original file fingerprints.
        """
        nonlocal calls
        calls += 1
        report = original(*args, **kwargs)
        return replace(report, inputs=api.UnavailableInspection('temporary read failure')) if calls == 1 else report

    monkeypatch.setattr(api, 'inspect_run', temporary_failure)
    session = api.InspectionSession(tmp_path)
    first = session.refresh(config)
    assert isinstance(first.report.inputs, api.UnavailableInspection)
    assert session.snapshot is None
    recovered = session.refresh(config)
    assert calls == 2
    assert not isinstance(recovered.report.inputs, api.UnavailableInspection)
    assert session.snapshot is recovered
