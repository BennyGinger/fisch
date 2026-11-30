"""Plan reviewed file actions and coordinate explicit numerical rebuilds."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from fisch.file_management.api import PortablePlan, require_current_run
from fisch.integrity.structure import inspect_locations, inspect_run_compatibility
from .relocation import plan_portable_update
from . import rebuild
from .rebuild import (ProcessingPlan,
                      execution_config,
                      upgrade_execution_config,
                      full_rebuild_scope,
                      full_rebuild_folders,
                      geometry_reviews,
                      rebuild_analysis_tables,
                      finish_upgrade,
                      replacement_states,
                      execute_plan,
                      )

from .compaction import can_compact, plan_compaction, compact_run
from .reset import plan_reset, reset_run


def plan_migration(root: Path) -> PortablePlan | None:
    """
    Return a reviewed metadata/layout migration, or None when already current.
    """
    status = inspect_run_compatibility(root)
    if not status.outdated:
        return None
    return plan_portable_update(root, upgrade=True, migrate=True)


def plan_update(root: Path) -> PortablePlan | None:
    """
    Use the same relocation/table executor for already migrated experiments.
    """
    require_current_run(root)
    if not inspect_locations(root).needs_update:
        return None
    return plan_portable_update(root)


def plan_downstream_update(root: Path) -> ProcessingPlan | None:
    """
    Plan downstream update.
    """
    require_current_run(root)
    return rebuild.plan_downstream_update(root)


def plan_full_rebuild(root: Path) -> ProcessingPlan | None:
    """
    Review a complete rebuild, retaining a backup before replacing results.
    """
    require_current_run(root, allow_pending_rebuild=True)
    return rebuild.plan_full_rebuild(root)


def plan_required_rebuild(root: Path) -> ProcessingPlan | None:
    """
    Plan only complete reconstruction or stale results that need rebuilding.
    """
    require_current_run(root, allow_pending_rebuild=True)
    return rebuild.plan_required_rebuild(root)


def update_downstream(plan: ProcessingPlan, run: Callable[[ProcessingPlan], None]) -> None:
    """
    Execute only an explicitly reviewed processing plan through GUI or CLI.
    """
    rebuild.execute_plan(plan, run)



__all__ = ["ProcessingPlan", "PortablePlan", "plan_migration", "plan_update",
           "plan_downstream_update", "plan_full_rebuild", "plan_required_rebuild", "update_downstream",
           "can_compact", "plan_compaction", "compact_run", "plan_reset", "reset_run", "plan_portable_update",
           "execution_config", "upgrade_execution_config", "full_rebuild_scope", "full_rebuild_folders",
           "geometry_reviews", "rebuild_analysis_tables", "finish_upgrade", "replacement_states", "execute_plan"]
