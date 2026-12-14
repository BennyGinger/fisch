"""Plan and apply reviewed file operations with shared recovery safeguards."""

from __future__ import annotations

from pathlib import Path
from fisch.run_data.api import ExperimentState
from .models import PortablePlan, CompactionPlan, CompactionSelection, ResetPlan
from .relocation import (plan_portable_update, scoped_states, apply_portable_update,
                         _check_update_space as check_update_space)
from .compaction import (can_compact, plan_compaction, compact_run, apply_compaction,
                         _check_compaction_space as check_compaction_space)
from .history import Snapshot, snapshots, restore_history, delete_history
from .run_history import RUN_CONTENTS
from .reset import plan_reset, reset_run, apply_reset
from .snapshots import rebuild_backup_size, retain_rebuild_backups, preserve_replaced_results
from .rebuild import (finalize_rebuild,
                      protect_files,
                      publish_settings,
                      mark_upgrade_pending,
                      accept_reviewed_geometry,
                      )
from .guards import require_current_run, require_current_source, require_free_space, require_writable
from .acquisitions import group_acquisition
from .geometry import refresh_branch, refresh_branches
from fisch.integrity.structure import inspect_locations


def plan_update(root: Path) -> PortablePlan | None:
    """
    Use the same relocation/table executor for already migrated experiments.
    """
    require_current_run(root)
    if not inspect_locations(root).needs_update:
        return None
    return plan_portable_update(root)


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



__all__ = ["group_acquisition", "refresh_branch", "refresh_branches", "require_writable",
           "plan_update", "plan_portable_update", "scoped_states",
           "can_compact", "plan_compaction", "compact_run", "plan_reset", "reset_run",
           "PortablePlan", "CompactionPlan", "CompactionSelection", "ResetPlan", "Snapshot",
           "migrate", "update", "apply_portable_update", "apply_compaction", "apply_reset",
           "snapshots", "restore_history", "delete_history", "RUN_CONTENTS",
           "rebuild_backup_size", "retain_rebuild_backups", "preserve_replaced_results",
           "finalize_rebuild", "protect_files", "publish_settings", "mark_upgrade_pending",
           "accept_reviewed_geometry", "check_update_space",
           "check_compaction_space", "require_current_run", "require_current_source", "require_free_space"]
