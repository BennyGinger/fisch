"""Independent stationary-cell repair of genuine tracked masks."""

import numpy as np

from fisch.settings.models import RepairTrackSettings
from fisch.environment import constant as cst
from fisch.legacy.api import tracking_output_role
from fisch.tasks.common.artifact_results import save_step_result
from fisch.tasks.common.channel_results import append_channel_result, merge_channel_results
from fisch.tasks.common.preparation import load_input_reader, resolve_step_run
from fisch.tasks.tracking.static_masks import process_static_masks
from fisch.workflows.definitions.models import StepProfile
from fisch.run_data.api import ExperimentState


def repair_track(settings: RepairTrackSettings, state: ExperimentState, profile: StepProfile) -> list[ExperimentState]:
    """
    Repair raw tracking into a separate artifact without loading a tracking model.
    """
    if resolve_step_run(state, profile, settings.overwrite).is_complete:
        return [state]
    reader = load_input_reader(state, profile)
    metadata = reader.reader.metadata
    if metadata.artifact.artifact_type != cst.ARTI_TRACK or tracking_output_role(metadata.custom_metadata) != 'raw':
        raise ValueError('Repair tracks requires verified unrepaired tracking masks. Rebuild Tracking first.')
    indices = reader.labels_to_indices(reader.channel_labels)
    pending = resolve_step_run(state, profile, settings.overwrite, indices).pending_items
    results = None
    for index in pending:
        label = reader.indices_to_labels([index])[0]
        source = reader.get_channel(label)
        if source.axes != 'TYX':
            raise ValueError(f'Repair tracks requires 2D time-series masks (TYX), got {source.axes}.')
        repaired = process_static_masks(source.array,
                                         shape_similarity=settings.shape_similarity,
                                         minimum_appearances=settings.minimum_appearances,
                                         extrapolate_start=settings.extrapolate_start,
                                         extrapolate_end=settings.extrapolate_end)
        results = append_channel_result(results, np.asarray(repaired), source.axes, index, reader.axes)
    merged = merge_channel_results(reader, results, state.artifact(profile.output_artifact), settings.overwrite)
    updated = state.with_metadata(step_name=profile.step_name, created_by=profile.distribution,
                                  exported_channel=pending, channels_params=settings.model_dump())
    return [save_step_result(reader, merged.array, reader.indices_to_labels(merged.channel_indices), updated, profile)]
