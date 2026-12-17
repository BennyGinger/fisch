"""Finalized publications notify inspection consumers independently of stage progress."""

from pathlib import Path
from typing import Any

import pytest

from fisch.run_data.api import ExperimentState
from fisch.steps.api import DEFINITIONS, StepProfile
from fisch.workflows.runtime.progress import RunProgress
from fisch.workflows.runtime.progress.reporting import WorkflowReporter


def test_notification_follows_successful_publication(tmp_path: Path) -> None:
    """
    Notify every completed step, including steps sharing one progress stage.
    """
    events: list[tuple[Path, ...]] = []
    state = ExperimentState.init(tmp_path / 'sample_s1', tmp_path / 'sample.nd2', run_dir=tmp_path)
    progress = RunProgress(on_artifacts_changed=events.append)
    reporter = WorkflowReporter(progress, ['bg_sub', 'register_time'], [state])
    published = tmp_path / 'published.txt'

    def publish(settings: Any, source: ExperimentState, profile: StepProfile) -> list[ExperimentState]:
        """
        Publish output before the workflow announces completion.
        """
        assert not events
        published.write_text('done')
        return [source]

    reporter.run(publish, None, state, DEFINITIONS['bg_sub'].profile)
    assert published.read_text() == 'done'
    assert events == [(state.workdir, tmp_path)]
    reporter.completed('register_time', state, [state])
    assert len(events) == 2


def test_failed_publication_has_no_completion_notification(tmp_path: Path) -> None:
    """
    Leave failure reconciliation to the caller rather than claiming finalized output.
    """
    events: list[tuple[Path, ...]] = []
    state = ExperimentState.init(tmp_path / 'sample_s1', tmp_path / 'sample.nd2', run_dir=tmp_path)
    reporter = WorkflowReporter(RunProgress(on_artifacts_changed=events.append), ['bg_sub'], [state])

    def fail(settings: Any, source: ExperimentState, profile: StepProfile) -> list[ExperimentState]:
        """
        Simulate an interrupted publication before a completed state is returned.
        """
        raise ValueError('publication failed')

    with pytest.raises(ValueError, match='publication failed'):
        reporter.run(fail, None, state, DEFINITIONS['bg_sub'].profile)
    assert not events
