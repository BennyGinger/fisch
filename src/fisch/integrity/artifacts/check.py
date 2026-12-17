"""Inspect recorded artifact inputs and propagate conflicts in workflow order."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from typing import Any

from fisch.environment import constant as cst
from fisch.integrity.artifacts.models import ArtifactRecord, ArtifactReport
from fisch.integrity.inputs import RawInputReport, inspect_raw_inputs
from fisch.integrity.artifacts.tables import masters_with_outdated_inputs, outdated_master_tables
from fisch.integrity.artifacts.impact import downstream_steps, overwrite_steps, rebuild_sources
from fisch.run_data.api import RunInventory, ExperimentState, discover_saved_states
from fisch.input_selection import active_states, collect_supported_files, active_raw_files
from .inventory import _collect_records, _missing_input_records
from .conflicts import _propagate_conflicts


def inspect_run(root: Path, config: Mapping[str, Any], *,
                pre_run: bool = True,
                states: Sequence[ExperimentState] | None = None,
                raw_report: RawInputReport | None = None,
                inventory: RunInventory | None = None,
                previous: ArtifactReport | None = None,
                affected_folders: set[Path] | None = None,
                ) -> ArtifactReport:
    """
    Inspect saved artifacts and describe conflicts and possible rebuilds.

    Both modes are read-only. Set pre_run=False to inspect saved results without
    overwrite impact or reprocessing requirements for compacted intermediates.
    The default pre-run view includes overwrite impact and missing master outputs
    when measurement inputs exist. Both modes compare configured settings.
    Master integrity follows existing measurement artifacts, including during conversion.
    """
    cst.validate_workflow_order()
    states = list(discover_saved_states(root) if states is None else states)
    conversion = config.get('convert', {})
    if conversion.get('enabled') and not conversion.get('params', {}).get('channel_labels'):
        raw = (raw_report if raw_report is not None else
               inspect_raw_inputs(root, active_raw_files(collect_supported_files(root, states=states, inventory=inventory), states), states=states))
        config = deepcopy(dict(config))
        config['convert'].setdefault('params', {})['source_channel_colors'] = raw.expected_channel_colors
    states_by_directory: dict[Path, ExperimentState] = {}
    for state in states:
        states_by_directory.setdefault(state.workdir, state)

    states = active_states(states)
    outdated = outdated_master_tables(root, list(states_by_directory.values()))
    if not pre_run:
        outdated = tuple(path for path in outdated if path.is_file())

    records = _collect_records(root, states, states_by_directory, pre_run=pre_run, inventory=inventory,
                               previous=previous, affected_folders=affected_folders)
    records.extend(_missing_input_records(states, config, pre_run=pre_run))
    records = _propagate_conflicts(records, states_by_directory, config, pre_run=pre_run, affected_folders=affected_folders)
    report = _build_report(records, states, config, pre_run=pre_run)
    affected_masters = masters_with_outdated_inputs(root, records, overwritten=report.overwritten)
    outdated = tuple(dict.fromkeys((*outdated, *affected_masters)))
    return replace(report, outdated_masters=outdated)


def _build_report(records: Sequence[ArtifactRecord],
                  states: Sequence[ExperimentState],
                  config: Mapping[str, Any],
                  *,
                  pre_run: bool,
                  ) -> ArtifactReport:
    """
    Describe requested overwrites, affected downstream work and output paths.
    """
    existing_steps = {record.step for record in records}
    disabled = tuple(str(step) for step in cst.WORKFLOW_ORDER if not config.get(step, {}).get("enabled"))
    overwritten = tuple(step for step in overwrite_steps(config) if step in existing_steps) if pre_run else ()
    reviewed = [record for record in records if record.legacy or record.step not in disabled]
    sources, from_original = rebuild_sources(reviewed, states, overwritten)
    affected = tuple(step for step in downstream_steps(sources) if from_original or step not in disabled)
    return ArtifactReport(tuple(records), overwritten, affected, tuple(states), disabled_steps=disabled)
