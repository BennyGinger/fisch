"""Plan exact compaction changes and coordinate review and optional rebuilding."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from fisch.workflows.artifacts.provenance import compatible, read_metadata
from fisch.environment import constant as cst
from fisch.environment.paths import experiment_cache, experiment_state_path
from .preview import inspect_preflight as inspect_run
from fisch.integrity.artifacts import ArtifactReport, downstream_steps
from .report import PreflightRequired
from fisch.workflows.experiments import active_states, discover_saved_states
from fisch.workflows.runtime.errors import PipelineCancelled
from fisch.file_management.api import (require_current_run,
                                       CompactionSelection,
                                       CompactionPlan,
                                       apply_compaction,
                                       check_compaction_space,
                                       snapshots,
                                       )
from fisch.settings.loader import run_config


def can_compact(root: Path) -> bool:
    """
    Offer compaction only for compatible experiments with un-compacted saved images.
    """
    return any(not state.compacted and (image := state.artifact(cst.ARTI_IMG)) is not None
               and image.is_file() and compatible(read_metadata(image))
               for state in active_states(discover_saved_states(root)))


def plan_compaction(root: Path, *, conflicts_accepted: bool = False) -> CompactionPlan:
    """
    Plan canonical outputs and exact intermediate removal without creating a backup.
    """
    root = root.expanduser().resolve()
    selections = []
    remove = set()
    watched = set()
    states = active_states(discover_saved_states(root))
    if not states:
        raise ValueError("No saved experiments were found. Convert and process the run first.")
    for state in states:
        if state.compacted:
            continue
        images = [state.workdir / name for name in cst.IMAGE_STAGE_NAMES]
        image = next((path for path in reversed(images) if path.is_file()), None)
        if state.migration_checkpoint is not None:
            accepted = state.artifact(cst.ARTI_IMG)
            if accepted is not None and accepted.is_file():
                image = accepted
        if image is None:
            raise ValueError(f"{state.workdir}: earlier-version results are read-only; rebuild before compacting.")
        mask_names = dict.fromkeys((cst.MASK_TRACK_EDITED_FILTERED, cst.MASK_TRACK_EDITED,
                                   *cst.TRACKING_NAMES, *cst.SEGMENTATION_NAMES))
        masks = [state.workdir / name for name in mask_names]
        active = state.artifact(cst.ARTI_TRACK)
        mask = active if active is not None and active.is_file() else next((path for path in masks if path.is_file()),
                                                                           None,
                                                                           )
        for path in (image, mask):
            if path is not None and not compatible(read_metadata(path)):
                raise ValueError(f"{path}: earlier-version or incomplete provenance; rebuild before compacting.")
        selections.append(CompactionSelection(state, image, mask))
        remove.update(path for path in (*images, *masks) if path.is_file()
                      and path.name not in (cst.ARRAY_NAME, cst.MASKS_COMPACTED))
        cache = experiment_cache(state.workdir)
        remove.update(state.workdir / name for name in cst.COMPARTMENT_MASK_NAMES
                      if (state.workdir / name).is_file())
        if cache.is_dir():
            remove.update(path for path in cache.rglob("*") if path.is_file())
        watched.add(experiment_state_path(state.workdir))
        watched.update(path for path in state.workdir.glob("*.tif") if path.is_file())
        watched.update(path for path in state.workdir.glob("*.parquet") if path.is_file())
    watched.update(remove)
    fingerprints = tuple((path, path.stat().st_size, path.stat().st_mtime_ns) for path in sorted(watched))
    absent = tuple(state.workdir / name for state in (selection.state for selection in selections)
                   for name in (cst.ARRAY_NAME, cst.MASKS_COMPACTED)
                   if not (state.workdir / name).exists())
    backup_bytes = sum(entry.size for entry in snapshots(root))
    plan = CompactionPlan(root,
                       tuple(selections),
                       tuple(sorted(remove)),
                       fingerprints,
                       conflicts_accepted,
                       absent,
                       backup_bytes,
                       )
    check_compaction_space(plan)
    return plan


def compact_run(root: str | Path,
                *,
                choose: Callable[[ArtifactReport], str],
                confirm: Callable[[CompactionPlan], bool],
                rebuild: Callable[[ArtifactReport], None] | None = None,
                publisher: Callable[[CompactionPlan], tuple[Path, ...]] | None = None,
                ) -> tuple[Path, ...]:
    """
    Preview conflicts, optionally rebuild, then confirm the exact deletion plan.
    """
    root = Path(root).expanduser().resolve()
    require_current_run(root)
    states = active_states(discover_saved_states(root))
    if states and all(state.compacted for state in states):
        return ()
    config = run_config(root)
    report = inspect_run(root, config)
    compacted_folders = {state.workdir for state in states if state.compacted}
    report = replace(report,
                     records=tuple(record for record in report.records if record.path.parent not in compacted_folders),
                     )
    report = replace(report, overwritten=(), disabled_steps=(), affected=downstream_steps(
        record.step for record in report.conflicts if record.step))
    accepted = False
    if report.needs_decision:
        decision = choose(report)
        if decision == "cancel":
            raise PipelineCancelled("Compact cancelled at conflict review; no files compacted.")
        if decision == "rebuild":
            if rebuild is None:
                raise PreflightRequired(report)
            rebuild(report)
            report = inspect_run(root, run_config(root))
            if report.conflicts:
                raise ValueError("Conflicts remain after rebuilding. Review the results before compacting.\n" + report.describe())
        elif decision == "continue" and not report.legacy:
            accepted = True
        else:
            raise ValueError("Earlier-version results cannot be compacted without rebuilding.")
    plan = plan_compaction(root, conflicts_accepted=accepted)
    if not confirm(plan):
        raise PipelineCancelled("Compact cancelled at file preview; no files compacted. Any completed rebuild has been kept.")
    return (publisher or apply_compaction)(plan)
