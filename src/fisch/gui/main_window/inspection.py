"""Read-only results prepared before populating run controls."""

from collections.abc import Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field, replace
from typing import Any
from pathlib import Path

from fisch.environment import constant as cst
from fisch.integrity.api import InspectionSession, InspectionSnapshot
from fisch.integrity.report import UnavailableInspection
from fisch.integrity.structure import StructureReport
from fisch.integrity.inputs import InputReport, needs_conversion
from fisch.integrity.inputs.availability import AvailabilityReport, availability_problems
from fisch.run_data.api import inspect_header
from fisch.input_selection import collect_supported_files, load_ignored_paths
from fisch.channel_labels import imported_channel_names
from fisch.workflows.planning.scope import scope_compacted_processing
from fisch.integrity.structure import LocationReport
from fisch.integrity.inputs import RawInputReport
from fisch.integrity.structure import RunCompatibility
from fisch.integrity.artifacts import ArtifactReport


@dataclass(frozen=True)
class RunInspection:
    """Carry inspected metadata to the GUI without repeating channel reads."""

    status: RunCompatibility | None = None
    artifacts: ArtifactReport | None = None
    locations: LocationReport = field(default_factory=LocationReport)
    size: int = 0
    raw: RawInputReport | None = None
    channels: dict[Path, tuple[str, ...]] = field(default_factory=dict)
    imported_names: dict[int, tuple[str, ...]] = field(default_factory=dict)
    raw_files: tuple[Path, ...] = ()
    ignored_paths: tuple[Path, ...] = ()
    availability: dict[str, str] = field(default_factory=dict)
    activation: dict[str, str] = field(default_factory=dict)
    mask_channels: tuple[str, ...] = ()
    missing_intermediate: bool = False
    snapshot: InspectionSnapshot | None = None
    config: dict[str, Any] = field(default_factory=dict)


def inspect_run_inventory(session: InspectionSession,
                           config: Mapping[str, Any],
                           *,
                           previous: RunInspection | None = None,
                           paths: Iterable[Path] | None = None,
                           ) -> RunInspection:
    """
    Prepare GUI facts through the owning cached integrity and selection APIs.
    """
    snapshot = session.refresh(config, paths=paths)
    if previous is not None and previous.snapshot is snapshot:
        return previous
    report = snapshot.report
    if previous is not None and previous.snapshot is not None and previous.config == config:
        old = previous.snapshot.report
        if all(getattr(old, name) is getattr(report, name)
               for name in ('structure', 'inputs', 'artifacts', 'availability', 'steps')):
            return replace(previous, snapshot=snapshot, size=snapshot.inventory.total_bytes)
    if not isinstance(report.structure, StructureReport):
        reason = report.structure.reason if isinstance(report.structure, UnavailableInspection) else 'Run structure was not inspected.'
        raise ValueError(reason)
    status = report.structure.compatibility
    if not isinstance(report.inputs, InputReport):
        reason = report.inputs.reason if isinstance(report.inputs, UnavailableInspection) else 'Run inputs were not inspected.'
        raise ValueError(reason)
    raw = report.inputs.raw
    if isinstance(report.artifacts, UnavailableInspection) and not status.outdated:
        raise ValueError(report.artifacts.reason)
    artifacts = report.artifacts if isinstance(report.artifacts, ArtifactReport) else None
    locations = report.structure.locations or LocationReport()
    channels: dict[Path, tuple[str, ...]] = {}
    masks: set[str] = set()
    for path in status.files:
        if path.name not in (*cst.IMAGE_NAMES, *cst.MASK_NAMES):
            continue
        try:
            labels = inspect_header(path)[1]
        except (OSError, ValueError):
            continue
        channels[path] = labels
    for state in status.states:
        if not state.excluded:
            for kind in (cst.ARTI_SEG, cst.ARTI_TRACK, cst.ARTI_TRACK_REPAIRED):
                path = state.artifact(kind)
                if path is not None:
                    masks.update(channels.get(path, ()))
    states = scope_compacted_processing(status.states)
    problems = availability_problems(states, config)
    activation: dict[str, str] = {}
    for step in (cst.StepName.TRACK, cst.StepName.REPAIR_TRACK):
        if not config.get(step, {}).get('enabled'):
            candidate = deepcopy(dict(config))
            candidate.setdefault(step, {})['enabled'] = True
            activation[step] = availability_problems(states, candidate).get(step, '')
    raw_files = collect_supported_files(session.root, states=status.states, include_ignored=True,
                                       inventory=snapshot.inventory)
    names = imported_channel_names(status.states) if needs_conversion(raw, status.states) else {}
    return RunInspection(status=status, artifacts=artifacts, locations=locations,
                         size=snapshot.inventory.total_bytes, raw=raw, channels=channels,
                         imported_names=names, raw_files=tuple(raw_files),
                         ignored_paths=load_ignored_paths(session.root),
                         availability=problems, activation=activation,
                         mask_channels=tuple(sorted(masks)),
                         missing_intermediate=isinstance(report.availability, AvailabilityReport)
                                              and bool(report.availability.missing_intermediates),
                         snapshot=snapshot, config=deepcopy(dict(config)))
