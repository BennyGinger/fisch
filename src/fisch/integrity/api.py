"""Coordinate read-only integrity checks without constructing execution plans."""

from collections.abc import Callable, Mapping, Sequence
from collections import defaultdict
from pathlib import Path
from typing import Any, Literal, TypeVar

from fisch.environment import constant as cst
from fisch.steps.api import DEFINITIONS
from fisch.run_data.api import ExperimentState, discover_saved_states, RunInventory, build_inventory
from fisch.input_selection import active_states
from . import artifacts as artifact_checks
from .completion import decide_run
from .inputs import InputReport, inspect_inputs
from .inputs.availability import inspect_availability
from .report import RunIntegrityReport, StepArtifactReport, StepIntegrityReport, UnavailableInspection
from .space import inspect_space
from .structure import StructureReport, inspect_structure

IntegrityDomain = Literal["structure", "inputs", "artifacts", "completion", "space", "availability"]
InspectionResult = TypeVar("InspectionResult")



def inspect_run(root: Path, 
                config: Mapping[str, Any], 
                *,
                checks: Sequence[IntegrityDomain] = ("structure", "inputs", "artifacts", "completion", "availability"),
                pre_run: bool = True, 
                required_bytes: int | None = None, 
                action: str = "run the requested processing",
                states: Sequence[ExperimentState] | None = None,
                inventory: RunInventory | None = None,
                previous_artifacts: artifact_checks.ArtifactReport | None = None,
                affected_folders: set[Path] | None = None,
                ) -> RunIntegrityReport:
    """
    Inspect requested domains and reuse their findings in nested series/step reports.

    With pre_run=False, inspect saved results and completion without applying
    overwrite requests. The default pre-run view also reports operation impact
    and readiness, and marks overwritten work pending. Both views are read-only
    and compare saved results with the configured processing settings.

    Omitted checks remain None. Expected I/O or validation failures retain their
    reason. Storage is checked when a budget is supplied; requesting it without
    a budget produces an unavailable result instead of a misleading success.
    """
    root = root.expanduser().resolve()
    inventory_result: RunInventory | UnavailableInspection | None = inventory
    failure: UnavailableInspection | None = None
    if any(check != 'space' for check in checks):
        if inventory is None:
            inventory_result = _inspect(lambda: build_inventory(root))
        if isinstance(inventory_result, UnavailableInspection):
            failure = inventory_result
        elif inventory_result is not None:
            inventory = inventory_result
        if states is None and failure is None:
            discovered = _inspect(lambda: discover_saved_states(root, inventory=inventory))
            if isinstance(discovered, UnavailableInspection):
                failure = discovered
                inventory_result = discovered
            else:
                states = discovered
    states = list(states) if states is not None else []
    structure = (failure or _inspect(lambda: inspect_structure(root, states=states, inventory=inventory))) if 'structure' in checks else None
    inputs = (failure or _inspect(lambda: inspect_inputs(root, config, states=states, inventory=inventory))) if 'inputs' in checks else None
    artifacts: artifact_checks.ArtifactReport | UnavailableInspection | None = None
    if "artifacts" in checks:
        if failure is not None:
            artifacts = failure
        elif isinstance(structure, UnavailableInspection):
            artifacts = UnavailableInspection("Artifact inspection is unavailable: " + structure.reason)
        elif isinstance(structure, StructureReport) and structure.compatibility.outdated:
            artifacts = UnavailableInspection("Artifact inspection requires a supported run structure.")
        else:
            raw = inputs.raw if isinstance(inputs, InputReport) else None
            artifacts = _inspect(lambda: artifact_checks.inspect_run(root, config,
                                                                      pre_run=pre_run,
                                                                      states=states, raw_report=raw, inventory=inventory,
                                                                      previous=previous_artifacts, affected_folders=affected_folders,
                                                                      ))
    space = None
    if required_bytes is not None:
        space = _inspect(lambda: inspect_space(root, required_bytes, action=action))
    elif "space" in checks:
        space = UnavailableInspection("A proposed operation's storage budget is required.")
    steps: dict[str, dict[str, StepIntegrityReport]] = {}
    grouped: dict[tuple[Path, str | None], list[artifact_checks.ArtifactRecord]] = defaultdict(list)
    selected_by_folder: dict[Path, set[str]] = defaultdict(set)
    if isinstance(artifacts, artifact_checks.ArtifactReport):
        for record in artifacts.records:
            grouped[(record.path.parent, record.step)].append(record)
            if record.step is not None:
                selected_by_folder[record.path.parent].add(record.step)
    if failure is None and ("completion" in checks or "artifacts" in checks):
        for state in active_states(states):
            selected: set[str] = {step for step in cst.WORKFLOW_ORDER
                                  if config.get(step, {}).get("enabled") or step in state.completed_steps}
            if isinstance(artifacts, artifact_checks.ArtifactReport):
                selected.update(selected_by_folder[state.workdir])
            steps[state.experiment_id] = {step: _step_report(state, 
                                                             step, 
                                                             config, 
                                                             artifacts,
                                                             records=grouped.get((state.workdir, step), []),
                                                             completion="completion" in checks, 
                                                             pre_run=pre_run)
                                            for step in cst.WORKFLOW_ORDER if step in selected}
    availability = ((failure or _inspect(lambda: inspect_availability(states, config))) if 'availability' in checks else None)
    return RunIntegrityReport(structure, inputs, artifacts, space, steps, availability, inventory_result)


def inspect_step(state: ExperimentState, 
                 step: str, 
                 config: Mapping[str, Any], 
                 *,
                 requested_items: Sequence[int] | None = None,
                 pre_run: bool = True,
                 ) -> StepIntegrityReport:
    """
    Inspect artifact integrity and completion for one series/step.

    Static inspection (pre_run=False) ignores overwrite for completion; the
    default pre-run inspection includes its impact and pending work.

    Inspect the run's artifact dependencies before selecting the step's findings
    to preserve upstream invalidation rules. To reuse an existing run inspection,
    retrieve its nested step report instead of calling this function again.
    """
    root = state.run_dir or state.workdir
    states = {saved.workdir: saved for saved in discover_saved_states(root)}
    states[state.workdir] = state
    artifacts = _inspect(lambda: artifact_checks.inspect_run(root, config,
                                                             states=tuple(states.values()),
                                                             pre_run=pre_run,
                                                             ))
    return _step_report(state, step, config, artifacts,
                        completion=True, pre_run=pre_run,
                        requested_items=requested_items,
                        )


##################### Helper Functions for Inspection and Step Reporting
def _inspect(operation: Callable[[], InspectionResult]) -> InspectionResult | UnavailableInspection:
    """
    Retain expected inspection failures without hiding programming errors.
    """
    try:
        return operation()
    except (OSError, ValueError) as error:
        return UnavailableInspection(str(error), cause=error)


def _step_report(state: ExperimentState, 
                 step: str, 
                 config: Mapping[str, Any],
                 artifacts: artifact_checks.ArtifactReport | UnavailableInspection | None,
                 *, 
                 records: Sequence[artifact_checks.ArtifactRecord] | None = None,
                 completion: bool, 
                 pre_run: bool,
                 requested_items: Sequence[int] | None = None,
                 ) -> StepIntegrityReport:
    """
    Reference existing artifact findings and inspect completion for one step.
    """
    findings: StepArtifactReport | UnavailableInspection | None = None
    if isinstance(artifacts, artifact_checks.ArtifactReport):
        findings = StepArtifactReport(tuple(records) if records is not None else tuple(
            record for record in artifacts.records if record.path.parent == state.workdir and record.step == step))
    elif isinstance(artifacts, UnavailableInspection):
        findings = artifacts
    entry = config.get(step, {})
    overwrite = pre_run and entry.get("params", {}).get("overwrite", False)
    decision = (decide_run(state, DEFINITIONS[step].profile,
                           overwrite, requested_items)
                if completion else None)
    return StepIntegrityReport(findings, decision)


from .session import InspectionSession, InspectionSnapshot
