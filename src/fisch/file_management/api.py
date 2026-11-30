"""Execute reviewed file changes and expose their contracts and safety operations."""

from __future__ import annotations

from pathlib import Path
from fisch.workflows.experiments import ExperimentState
from .models import PortablePlan, CompactionPlan, CompactionSelection, ResetPlan
from .relocation import apply_portable_update, _check_update_space as check_update_space
from .compaction import apply_compaction, _check_compaction_space as check_compaction_space
from .history import Snapshot, snapshots, restore_history, delete_history
from .run_history import RUN_CONTENTS
from .reset import apply_reset
from .snapshots import rebuild_backup_size, retain_rebuild_backups, preserve_replaced_results
from .rebuild import (finalize_rebuild,
                      protect_files,
                      publish_settings,
                      mark_upgrade_pending,
                      accept_reviewed_geometry,
                      )
from .migration import prepare_state as prepare_migration_state
from .guards import require_current_run, require_current_source, require_free_space


def migrate(plan: PortablePlan) -> tuple[ExperimentState, ...]:
    """
    Migrate existing results. This function never launches processing.
    """
    if not plan.migrate:
        raise ValueError('Expected a migration plan.')
    return apply_portable_update(plan)


def update(plan: PortablePlan) -> tuple[ExperimentState, ...]:
    """
    Return the current update.
    """
    if plan.migrate or plan.rebuild:
        raise ValueError('Use the migration or processing action for this plan.')
    return apply_portable_update(plan)



__all__ = ["PortablePlan", "CompactionPlan", "CompactionSelection", "ResetPlan", "Snapshot",
           "migrate", "update", "apply_portable_update", "apply_compaction", "apply_reset",
           "snapshots", "restore_history", "delete_history", "RUN_CONTENTS",
           "rebuild_backup_size", "retain_rebuild_backups", "preserve_replaced_results",
           "finalize_rebuild", "protect_files", "publish_settings", "mark_upgrade_pending",
           "accept_reviewed_geometry", "prepare_migration_state", "check_update_space",
           "check_compaction_space", "require_current_run", "require_current_source", "require_free_space"]
