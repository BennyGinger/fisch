"""Portable table identity rules shared by publication and integrity checks."""

from pathlib import Path
from collections.abc import Sequence
from fisch.environment import naming
from fisch.environment.constant import ARTI_IMG_RAW, ArtifactType
from fisch.run_data.layout import ACQUISITION_METADATA_DIR_NAME
from fisch.run_data.model import ExperimentState

MEMBERSHIP_KEY = naming.PARQUET_MEMBERSHIP


def analysis_membership(states: Sequence[ExperimentState], artifact_kind: ArtifactType) -> list[str]:
    """
    Identify supplied measurement contributors by portable names and revisions.

    Callers select active contributors through input_selection before this call.

    Series without this measurement do not contribute. The raw revision is only
    an identity fallback for an existing older measurement without a stamp.
    """
    from fisch.run_data.artifacts import read_metadata

    members: list[str] = []
    for state in states:
        source = state.artifact(artifact_kind)
        if source is None or not source.is_file():
            continue
        revision = read_metadata(source).artifact.created_at
        if not revision:
            raw = state.artifact(ARTI_IMG_RAW)
            revision = read_metadata(raw).artifact.created_at if raw is not None and raw.is_file() else None
        # Revision stamps distinguish identically named acquisitions in different
        # conditions and survive folder relocation. Older unstamped sources use
        # their existing run-relative identity until they are rebuilt.
        members.append(f'{state.portable_experiment_id}:{revision}' if revision else state.analysis_experiment_id)
    return sorted(members)


def condition_values(state: ExperimentState, run_dir: Path) -> tuple[str, ...]:
    """
    Return user-created folders between the run directory and source image.
    """
    try:
        parent = state.original_image.parent
        if parent != run_dir and (parent / ACQUISITION_METADATA_DIR_NAME).is_dir():
            parent = parent.parent
        relative_parent = parent.relative_to(run_dir)
    except ValueError as exc:
        raise ValueError(f"Original image {state.original_image} is outside run directory {run_dir}.") from exc
    return relative_parent.parts
