"""Publish reviewed canonical artifacts with rollback protection."""

from __future__ import annotations

from dataclasses import replace
import os
import shutil
import tempfile
from pathlib import Path
from fisch.workflows.artifacts.provenance import read_metadata
from fisch.channel_labels.lock import run_write_guard
from fisch.environment import constant as cst
from fisch.environment.paths import experiment_state_path
from fisch.workflows.experiments import save_experiment_state
from scope_io.writers.metadata_update import rewrite_metadata
from fisch.integrity.space import file_bytes
from fisch.file_management.guards import require_free_space
from fisch.file_management.models import CompactionPlan


def _check_compaction_space(plan: CompactionPlan) -> None:
    """
    Budget canonical outputs, publication scratch files and rollback copies.
    """
    sources = {path for selection in plan.selections for path in (selection.image, selection.mask)
               if path is not None}
    protected = set(plan.remove)
    for selection in plan.selections:
        protected.update(selection.state.workdir / name for name in (cst.ARRAY_NAME, cst.MASKS_COMPACTED))
        protected.add(experiment_state_path(selection.state.workdir))
    require_free_space(plan.root, file_bytes(protected) + 2 * file_bytes(sources), action='compact this run')


def apply_compaction(plan: CompactionPlan) -> tuple[Path, ...]:
    """
    Apply the exact preview under the same run lock used by pipeline writes.
    """
    with run_write_guard(plan.root):
        return _apply_compaction(plan)


def _apply_compaction(plan: CompactionPlan) -> tuple[Path, ...]:
    """
    Publish canonical results transactionally, then remove superseded intermediates.
    """
    for path in plan.absent_targets:
        if path.exists():
            raise ValueError(f"{path} changed after the compact preview; preview again.")
    for path, size, modified in plan.fingerprints:
        if not path.is_file() or (path.stat().st_size, path.stat().st_mtime_ns) != (size, modified):
            raise ValueError(f"{path} changed after the compact preview; preview again.")
    if not plan.selections:
        return ()
    _check_compaction_space(plan)
    backup_dir = Path(tempfile.mkdtemp(prefix=".pipeline_compact_", dir=plan.root))
    backups = {}
    created = []
    touched = []
    preserve_backups = False
    try:
        targets = set(plan.remove)
        for selected in plan.selections:
            targets.update(selected.state.workdir / name for name in
                           (cst.ARRAY_NAME, cst.MASKS_COMPACTED))
            targets.add(experiment_state_path(selected.state.workdir))
        for index, path in enumerate(sorted(targets)):
            if path.is_file():
                backup = backup_dir / str(index)
                try:
                    os.link(path, backup)
                except OSError:
                    shutil.copy2(path, backup)
                backups[path] = backup
        published = []
        for selected in plan.selections:
            state = selected.state
            artifacts = dict(state.artifacts)
            for source, target_name, role in (
                (selected.image, cst.ARRAY_NAME, cst.ARTI_IMG),
                (selected.mask, cst.MASKS_COMPACTED, None),
            ):
                if source is None:
                    continue
                metadata = read_metadata(source)
                payload = metadata.with_custom_metadata({"compaction": {
                    "source_artifact": source.name,
                    "conflicts_accepted": plan.conflicts_accepted,
                }})
                target = state.workdir / target_name
                touched.append(target)
                if target not in backups:
                    created.append(target)
                rewrite_metadata(source, payload, output_path=target)
                verified = read_metadata(target)
                if verified.artifact.created_at != metadata.artifact.created_at:
                    raise ValueError(f"Compact verification failed: {target}")
                published.append(target)
                if role == cst.ARTI_IMG:
                    artifacts[cst.ARTI_IMG] = Path(target.name)
                    artifacts[cst.ARTI_IMG_COMPACTED] = Path(target.name)
                else:
                    kind = cst.ARTI_TRACK if metadata.artifact.artifact_type == cst.ARTI_TRACK else cst.ARTI_SEG
                    artifacts[kind] = Path(target.name)
                    artifacts[cst.ARTI_MASK_COMPACTED] = Path(target.name)
            compacted = replace(state,
                               artifacts=artifacts,
                               compacted=True,
                               compaction_conflicts_accepted=plan.conflicts_accepted,
                               )
            state_path = experiment_state_path(state.workdir)
            touched.append(state_path)
            save_experiment_state(compacted)
        # Originals stay in place until every retained artifact and state is verified.
        for path in plan.remove:
            touched.append(path)
            path.unlink()
        return tuple(published)
    except Exception:
        failed = []
        for path in reversed(list(dict.fromkeys(touched))):
            try:
                if path in backups:
                    os.replace(backups[path], path)
                elif path in created:
                    path.unlink(missing_ok=True)
            except OSError as error:
                failed.append(f"{path}: {error}")
        if failed:
            preserve_backups = True
            raise RuntimeError(f"Compact rollback incomplete; backups retained at {backup_dir}: {failed}")
        raise
    finally:
        if not preserve_backups:
            shutil.rmtree(backup_dir)
