"""Back up and relocate legacy repaired masks without rewriting their history."""

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from fisch.channel_labels.lock import run_write_guard
from fisch.environment import constant as cst
from fisch.run_data.layout import experiment_state_path
from fisch.file_management.snapshots import retain_rebuild_backups, rebuild_backup_size
from fisch.file_management.guards import require_free_space
from fisch.file_management.transactions import FileUpdate
from fisch.legacy.api import legacy_final_without_raw
from fisch.run_data.api import ExperimentState, save_experiment_state, read_metadata


def relocate_legacy_tracking(root: Path, states: Sequence[ExperimentState]) -> None:
    """
    Retain a restorable snapshot, then move verified finals and save their roles.
    """
    selected = [state for state in states if not state.excluded and not state.compacted and legacy_final_without_raw(state)
                and (path := state.artifact(cst.ARTI_TRACK_REPAIRED)) is not None
                and path.name in cst.RAW_TRACKING_NAMES]
    if not selected:
        return
    with run_write_guard(root, reentrant=True):
        for state in selected:
            if (state.workdir / cst.MASK_TRACK_REPAIRED).exists():
                raise ValueError(f'Both historical and repaired outputs exist in {state.workdir}; review before rebuilding.')
        require_free_space(root, rebuild_backup_size(selected), action='back up historical tracking')
        retain_rebuild_backups(root, selected)
        with FileUpdate(root) as transaction:
            for state in selected:
                source = state.artifact(cst.ARTI_TRACK_REPAIRED)
                assert source is not None
                historical = read_metadata(source).dump()
                target = state.workdir / cst.MASK_TRACK_REPAIRED
                transaction.move(source, target)
                transaction.protect(experiment_state_path(state.workdir))
                artifacts = {**state.artifacts, cst.ARTI_TRACK_REPAIRED: Path(target.name)}
                save_experiment_state(replace(state, artifacts=artifacts))
                if read_metadata(target).dump() != historical:
                    raise ValueError(f'Historical metadata changed while relocating {target}.')
