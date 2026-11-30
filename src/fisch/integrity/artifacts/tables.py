"""Check the experiment membership recorded in combined analysis tables."""

from __future__ import annotations

from collections.abc import Sequence
import json
from pathlib import Path
from typing import TYPE_CHECKING

import pyarrow.parquet as pq

from fisch.environment.constant import MASTER_TABLES, StepName
from fisch.workflows.experiments import ExperimentState, active_states

if TYPE_CHECKING:
    from fisch.integrity.artifacts.models import ArtifactRecord


from fisch.environment import naming

from fisch.workflows.artifacts import MEMBERSHIP_KEY, analysis_membership
from .impact import overwrite_dependents


def master_analysis_steps(paths: Sequence[Path]) -> tuple[StepName, ...]:
    """
    Map combined analysis artifacts to their normal workflow producer steps.
    """
    names = {path.name for path in paths}
    return tuple(step for (_, name), step in zip(MASTER_TABLES, (StepName.EXTRACT, StepName.DISTANCE_PROFILE))
                 if name in names)


def masters_with_outdated_inputs(root: Path, records: Sequence[ArtifactRecord], *,
                                 overwritten: Sequence[str] = (),
                                 ) -> tuple[Path, ...]:
    """
    Propagate invalid or soon-to-be-replaced measurements to existing masters.
    """
    affected = [record for record in records if record.problem or record.step in overwritten]
    affected.extend(overwrite_dependents(records, overwritten))
    stale = {record.step for record in affected if record.path.is_file()}
    return tuple(root / name for (_, name), step in zip(MASTER_TABLES, (StepName.EXTRACT, StepName.DISTANCE_PROFILE))
                 if step in stale and (root / name).is_file())


def outdated_master_tables(root: Path, states: Sequence[ExperimentState]) -> tuple[Path, ...]:
    """
    Compare masters with available active measurement inputs, not all series.
    """
    active = active_states(states)
    outdated: list[Path] = []
    for kind, name in MASTER_TABLES:
        path = root / name
        if not path.is_file():
            if any((source := state.artifact(kind)) is not None and source.is_file() for state in active):
                outdated.append(path)
            continue
        try:
            master = pq.ParquetFile(path)
            fields = master.schema_arrow.metadata or {}
            recorded = fields.get(MEMBERSHIP_KEY, fields.get(naming.LEGACY_PARQUET_MEMBERSHIP))
            if recorded is not None:
                matches = json.loads(recorded) == analysis_membership(active, kind)
            else:
                # Without a stamp, preserve the legacy all-contributors behaviour.
                # Excluding an unmeasured series cannot change a master input.
                matches = not any(state.excluded and (source := state.artifact(kind)) is not None and source.is_file()
                                  for state in states)
            if not matches:
                outdated.append(path)
        except (OSError, ValueError, KeyError):
            outdated.append(path)
    return tuple(outdated)
