"""
Record ordinary workflow execution using the same stages as the GUI.
"""

from collections.abc import Callable, Iterable, Sequence
from typing import Any

from fisch.run_data.api import ExperimentState
from fisch.steps.api import StepProfile
from fisch.workflows.runtime.progress.models import StageStatus, WorkflowStage
from fisch.workflows.runtime.progress.run import RunProgress


STEP_STAGES = {"convert": WorkflowStage.CONVERT,
            "register_time": WorkflowStage.PREPROCESS,
            "register_channel": WorkflowStage.PREPROCESS,
            "bg_sub": WorkflowStage.PREPROCESS,
            "segment": WorkflowStage.PROCESS,
            "track": WorkflowStage.PROCESS,
            "repair_track": WorkflowStage.PROCESS,
            "edit_track": WorkflowStage.PROCESS,
            "extract": WorkflowStage.ANALYSIS,
            "distance_profile": WorkflowStage.ANALYSIS,}


class WorkflowReporter:
    """
    Translate workflow step execution into experiment progress updates.
    """
    def __init__(self, progress: RunProgress, steps: Iterable[str], states: Iterable[ExperimentState]) -> None:
        """
        Initialize reporting for the requested steps and input states.
        """
        self.progress = progress
        self.last_steps = {STEP_STAGES[step]: step for step in steps}
        for state in states:
            progress.add(self.key(state), self.last_steps)

    @staticmethod
    def key(state: ExperimentState) -> str:
        """
        Return the stable progress identifier for a raw or converted state.
        """
        if state.artifact("image") is None:
            return state.original_image.as_posix()
        return state.experiment_id

    def started(self, step: str, state: ExperimentState) -> None:
        """
        Mark the stage containing a step as active for an experiment.
        """
        self.progress.update(self.key(state), STEP_STAGES[step], StageStatus.ACTIVE)

    def completed(self, step: str, state: ExperimentState, outputs: Sequence[ExperimentState]) -> None:
        """
        Record step completion and replace an input with its output branches.
        """
        key = self.key(state)
        stage = STEP_STAGES[step]
        if not outputs:
            self.progress.update(key, stage, StageStatus.SKIPPED,
                                 detail="Step produced no output experiments.")
            self.progress.skip_pending(key, detail="No output from the preceding step.")
            return
        if self.last_steps[stage] == step:
            self.progress.update(key, stage, StageStatus.COMPLETED)
        self.progress.replace_experiment(key, [self.key(output) for output in outputs])
        # Acquisition hints include portable state sidecars outside the series folder.
        self.progress.artifacts_changed(path for output in outputs
                                        for path in (output.workdir, output.original_image.parent))

    def failed(self, step: str, state: ExperimentState, error: Exception) -> None:
        """
        Record a failure and skip the experiment's remaining stages.
        """
        key = self.key(state)
        self.progress.update(key, STEP_STAGES[step], StageStatus.FAILED, error=str(error))
        self.progress.skip_pending(key, detail=f"Not run because {step} failed.")

    def run(self, runner: Callable[..., list[ExperimentState]], settings: Any, state: ExperimentState, profile: StepProfile) -> list[ExperimentState]:
        """
        Finish recording before the future resolves, including on failure.
        """
        self.started(profile.step_name, state)
        try:
            outputs = runner(settings, state, profile)
        except Exception as error:
            self.failed(profile.step_name, state, error)
            raise
        self.completed(profile.step_name, state, outputs)
        return outputs
