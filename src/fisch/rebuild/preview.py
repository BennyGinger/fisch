"""Compose read-only findings with an explicit workflow rebuild preview."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from fisch.environment import constant as cst
from fisch.integrity.api import inspect_run
from fisch.integrity.report import UnavailableInspection
from fisch.integrity.artifacts import ArtifactReport, overwrite_steps, rebuild_sources
from .review import PreflightReport
from fisch.integrity.inputs.availability import AvailabilityReport
from fisch.workflows.definitions import DEFINITIONS
from .decisions import apply_decision


def preview_rebuild(report: ArtifactReport, config: Mapping[str, Any], *, availability: AvailabilityReport | None = None) -> PreflightReport:
    """
    Add the existing hypothetical rebuild output list without changing artifacts.
    """
    missing = availability.missing_intermediates if availability is not None else ()
    reconstruct = bool(missing and any(config.get(step, {}).get('enabled') and config[step].get('params', {}).get('overwrite')
                                      for step in (cst.StepName.TRACK, cst.StepName.REPAIR_TRACK)))
    reviewed = [record for record in report.records if record.legacy or record.step not in report.disabled_steps]
    sources, _ = rebuild_sources(reviewed, report.states, report.overwritten)
    steps = sources | set(report.affected)
    outputs: list[tuple[str, Path]] = []
    from_original = any(record.legacy for record in reviewed) or any(state.compacted for state in report.states)
    for state in report.states:
        existing = {record.step for record in report.records if record.path.parent == state.workdir}
        if from_original:
            existing.update(state.completed_steps)
        for step in cst.WORKFLOW_ORDER:
            if step in steps and (step in existing or config.get(step, {}).get("enabled")):
                outputs.append((str(step), state.workdir / DEFINITIONS[step].profile.output_name))
    if replace(report, outdated_masters=()).needs_decision or reconstruct:
        try:
            planned = apply_decision(config, report, "rebuild")
        except ValueError:
            pass
        else:
            for state in report.states:
                for step in overwrite_steps(planned):
                    output = (str(step), state.workdir / DEFINITIONS[step].profile.output_name)
                    if output not in outputs:
                        outputs.append(output)
    return PreflightReport(records=report.records,
                           overwritten=report.overwritten,
                           affected=report.affected,
                           states=report.states,
                           disabled_steps=report.disabled_steps,
                           outdated_masters=report.outdated_masters,
                           rebuild_outputs=tuple(outputs),
                           missing_intermediates=missing,
                           reconstruction_required=reconstruct,
                           )


def inspect_preflight(root: Path, config: Mapping[str, Any], *,
                      pre_run: bool = True,
                      ) -> PreflightReport:
    """
    Inspect artifacts and compose the processing preview at the workflow boundary.

    pre_run=False requests static findings; this workflow function may still
    append a hypothetical repair preview for existing conflicts.
    """
    inspection = inspect_run(root, config, checks=("artifacts", "availability"),
                             pre_run=pre_run,
                             )
    report = inspection.artifacts
    if isinstance(report, UnavailableInspection):
        if report.cause is not None:
            raise report.cause
        raise ValueError(report.reason)
    if report is None:
        raise ValueError("Artifact inspection was not performed.")
    availability = inspection.availability
    return preview_rebuild(report, config, availability=availability if isinstance(availability, AvailabilityReport) else None)
