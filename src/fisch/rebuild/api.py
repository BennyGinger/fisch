"""Public reconstruction planning, pre-run choices and reviewed coordination."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from fisch.run_data.api import ExperimentState
from fisch.integrity.report import RunIntegrityReport

from fisch.file_management.api import require_current_run
from . import planning
from .models import RebuildPlan
from .planning import (execution_config, full_rebuild_scope, full_rebuild_folders,
                       geometry_reviews, replacement_states)
from .manager import (prepare_run, execute_plan, rebuild_analysis_tables, finish_upgrade, upgrade_execution_config)
from .decisions import apply_decision, include_master_analysis
from .preview import inspect_preflight, preview_rebuild
from .review import PreflightReport, PreflightRequired


def plan_full_rebuild(root: Path) -> RebuildPlan | None:
    """
    Review explicit complete reconstruction while retaining earlier results.
    """
    require_current_run(root, allow_pending_rebuild=True)
    return planning.plan_full_rebuild(root)


def plan_rebuild(root: Path, *, inspection: RunIntegrityReport | None = None,
                 config: Mapping[str, Any] | None = None,
                 ) -> RebuildPlan | None:
    """
    Review the combined work required to restore the requested run's coherence.
    """
    if inspection is None:
        require_current_run(root, allow_pending_rebuild=True)
    elif planning.artifact_findings(inspection).legacy:
        raise ValueError('Migrate incompatible results before rebuilding.')
    return planning.plan_rebuild(root, inspection=inspection, config=config)


def plan_downstream_update(root: Path) -> RebuildPlan | None:
    """
    Review changed revisions and their dependent numerical results.
    """
    require_current_run(root)
    return planning.plan_downstream_update(root)


def plan_tracking_intermediates(root: Path) -> RebuildPlan | None:
    """
    Retain compatibility for callers requesting only missing raw tracking.
    """
    require_current_run(root)
    return planning.plan_tracking_intermediates(root)


def inspect_rebuild(root: Path, config: Mapping[str, Any] | None = None, *,
                    states: Sequence[ExperimentState] | None = None,
                    ) -> RunIntegrityReport:
    """
    Return consistency and reconstruction findings for a rebuild review.
    """
    from fisch.settings.loader import run_config
    return planning.inspect_rebuild(root, run_config(root) if config is None else config, states=states)


# Reviewed execution uses the established coordinator.
apply_pre_run_decision = apply_decision
apply = execute_plan


__all__ = ['RebuildPlan', 'prepare_run', 'inspect_rebuild', 'plan_rebuild', 'apply', 'apply_pre_run_decision',
           'execution_config', 'PreflightReport', 'PreflightRequired', 'inspect_preflight', 'preview_rebuild',
           'plan_full_rebuild', 'plan_downstream_update', 'plan_tracking_intermediates',
           'execute_plan', 'full_rebuild_scope', 'full_rebuild_folders',
           'geometry_reviews', 'rebuild_analysis_tables', 'finish_upgrade', 'upgrade_execution_config',
           'replacement_states', 'apply_decision', 'include_master_analysis']
