from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import replace
from scope_io.metadata.models import ImageMetadata
from fisch.environment import constant as cst
from fisch.workflows.definitions.inputs import resolve_inputs
from fisch.run_data.api import produced_metadata, input_references, ExperimentState, save_experiment_state
import logging
import numpy as np
from pathlib import Path
from scope_io.client import ScopeIO
from fisch.workflows.definitions.models import StepProfile


logger = logging.getLogger(__name__)


def save_step_result(reader: ScopeIO,
                     array: np.ndarray,
                     export_channels: list[str],
                     updated_state: ExperimentState,
                     step_profile: StepProfile,
                     ) -> ExperimentState:
    """
    Save an array artifact and persist the completed experiment state.
    """
    payload = revision_payload(reader, updated_state, step_profile, export_channels=export_channels)
    save_path = reader.save_array(array,
                                  output_path=updated_state.workdir / step_profile.output_name,
                                  metadata=payload,
                                  )

    return complete_step_result(updated_state, step_profile, save_path)


def complete_step_result(updated_state: ExperimentState,
                         step_profile: StepProfile,
                         artifact_path: Path,
                         ) -> ExperimentState:
    """
    Mark an artifact-producing step complete and persist its state.
    """
    new_state = updated_state.with_complete_step(step_name=step_profile.step_name,
                                                 artifact_kind=step_profile.output_artifact,
                                                 artifact_path=artifact_path,
                                                 )
    logger.debug("%s completed for %s", step_profile.step_name, new_state.experiment_id)
    logger.debug("Produced new ExperimentState: exp_id=%s completed_steps=%s",
                 new_state.experiment_id,
                 [str(step) for step in new_state.completed_steps],
                 )
    save_experiment_state(new_state)
    return new_state


def revision_payload(reader: ScopeIO,
                     state: ExperimentState,
                     profile: StepProfile,
                     *,
                     export_channels: str | Sequence[str],
                     ) -> ImageMetadata:
    """
    Build output revision metadata from its actual inputs and current step settings.
    """
    paths = list(resolve_inputs(state, profile).values())
    custom = deepcopy(dict(reader.reader.metadata.custom_metadata))
    # This new output has real input provenance; it is not itself an import.
    custom.pop('migration', None)
    steps = dict(custom.get("steps", {}))
    current = state.metadata_dump.get("steps", {}).get(profile.step_name)
    if current is not None:
        steps[profile.step_name] = current
    custom["steps"] = steps
    if profile.step_name in (cst.StepName.TRACK, cst.StepName.REPAIR_TRACK):
        custom["tracking_output_role"] = "raw" if profile.step_name == cst.StepName.TRACK else "repaired"
    history = list(custom.get("workflow_order", ()))
    if profile.step_name not in history:
        history.append(str(profile.step_name))
    custom["workflow_order"] = history
    custom["pipeline_meta"] = state.metadata_dump.get("pipeline_meta", {})
    payload = reader.build_payload(export_channels=export_channels,
                                   artifact_type=profile.output_artifact,
                                   created_by=profile.distribution,
                                   custom_metadata=produced_metadata(custom),
                                   )
    payload = replace(payload, custom_metadata=produced_metadata(custom))
    payload = payload.new_revision(input_references(paths, state.workdir))
    if profile.step_name in (cst.StepName.REGISTER_CHANNEL, cst.StepName.REGISTER_TIME):
        revisions = dict(custom.get("registration_revisions", {}))
        revisions[str(profile.step_name)] = payload.artifact.created_at
        payload = payload.with_custom_metadata({"registration_revisions": revisions})
    return payload
