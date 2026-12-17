"""Process-local incremental inspection using existing integrity rules."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from fisch.run_data.api import RunInventory, build_inventory, reconcile_inventory, discover_saved_states, ExperimentState
from fisch.environment import constant as cst, naming
from fisch.legacy.api import is_history, LEGACY_RUN_METADATA, LEGACY_SETTINGS
from fisch.run_data.api import is_branch
from fisch.run_data.layout import STATE_FILENAME, is_internal_path
from fisch.input_selection import collect_supported_files
from .structure import StructureReport
from .report import RunIntegrityReport, UnavailableInspection
from .artifacts.models import ArtifactReport


@dataclass(frozen=True)
class InspectionSnapshot:
    """
    Pair cached scientific findings with the filesystem facts they describe.
    """
    inventory: RunInventory
    report: RunIntegrityReport


class InspectionSession:
    """
    Reinspect changed experiments and dependencies without persistent cache files.
    """

    def __init__(self, root: Path) -> None:
        """
        Start a fresh inspection lifetime for one run directory.
        """
        self.root = root.expanduser().resolve()
        self.snapshot: InspectionSnapshot | None = None
        self._config: dict[str, Any] | None = None

    def refresh(self, config: Mapping[str, Any], *, paths: Iterable[Path] | None = None, force: bool = False) -> InspectionSnapshot:
        """
        Reconcile file facts and reuse unaffected static inspection findings.
        """
        from .api import inspect_run
        paths = tuple(paths) if paths is not None else None
        previous = self.snapshot
        if previous is None:
            inventory = build_inventory(self.root)
            changed = set(inventory.files)
        else:
            inventory, changes = reconcile_inventory(previous.inventory, paths=paths)
            changed = set(changes.paths)
            if paths is not None:
                # Folder hints reconcile facts; only known file notifications
                # explicitly invalidate unchanged fingerprints after publication.
                changed.update(path.resolve() for path in paths
                               if path.resolve() in previous.inventory.files or path.resolve() in inventory.files)
            if not changed and self._config == config and not force:
                return previous
        if previous is not None and self._config == config and not force:
            changed = self._relevant_paths(changed, previous, inventory)
            if not changed:
                snapshot = InspectionSnapshot(inventory, replace(previous.report, inventory=inventory))
                self.snapshot = snapshot
                return snapshot
        states = discover_saved_states(self.root, inventory=inventory)
        previous_artifacts = previous.report.artifacts if previous is not None else None
        reuse = previous_artifacts if isinstance(previous_artifacts, ArtifactReport) else None
        affected: set[Path] | None = None
        if reuse is not None and self._config == config and not force:
            affected = self._affected_folders(reuse, changed, states)
        report = inspect_run(self.root, config, pre_run=False, inventory=inventory,
                             previous_artifacts=reuse, affected_folders=affected, states=states)
        snapshot = InspectionSnapshot(inventory, report)
        if any(isinstance(getattr(report, name), UnavailableInspection)
               for name in ('structure', 'inputs', 'artifacts', 'availability', 'inventory')):
            return snapshot
        self.snapshot = snapshot
        self._config = deepcopy(dict(config))
        return snapshot

    def _relevant_paths(self, paths: set[Path], previous: InspectionSnapshot, inventory: RunInventory) -> set[Path]:
        """
        Limit invalidation to existing selection, artifact and control-file contracts.
        """
        structure = previous.report.structure
        states = structure.compatibility.states if isinstance(structure, StructureReport) else ()
        raw = set(collect_supported_files(self.root, states=states, inventory=previous.inventory))
        raw.update(collect_supported_files(self.root, states=states, inventory=inventory))
        raw.update(state.original_image for state in states)
        recorded = previous.report.artifacts
        known_artifacts = {record.path for record in recorded.records} if isinstance(recorded, ArtifactReport) else set()
        for state in states:
            known_artifacts.update(path for kind in state.artifacts if (path := state.artifact(kind)) is not None)
        masters = {self.root / name for _, name in cst.MASTER_TABLES}
        controls = {self.root / naming.RUN_METADATA / naming.SETTINGS,
                    self.root / LEGACY_RUN_METADATA / LEGACY_SETTINGS,
                    self.root / naming.RUN_METADATA / 'ignore.txt',
                    self.root / naming.RUN_METADATA / 'upgrade_pending.json'}
        return {path for path in paths if not is_history(path, self.root)
                and (path in controls or path in masters or path in raw or path in known_artifacts or path.name == STATE_FILENAME
                     or (not is_internal_path(path, self.root)
                         and (path.name in cst.MANAGED_NAMES or is_branch(path))))}

    def _affected_folders(self, report: ArtifactReport, changed: set[Path], states: Sequence[ExperimentState]) -> set[Path]:
        """
        Expand changed filesystem branches through recorded provenance references.
        """
        affected = {path.parent for path in changed}
        for state in (*report.states, *states):
            if any(path == state.original_image or path == state.workdir or state.workdir in path.parents
                   or path in state.workdir.parents for path in changed):
                affected.add(state.workdir)
            if any('.acquisition' in path.parts or '.fits_experiment' in path.parts for path in changed
                   if state.workdir.parent in path.parents):
                affected.add(state.workdir)
        # Membership, ignore rules and saved state affect selection globally.
        if any(path.name in ('ignore.txt', 'settings.toml') for path in changed):
            affected.update(state.workdir for state in report.states)
        while True:
            expanded = set(affected)
            for record in report.records:
                if record.metadata is None:
                    continue
                references = record.metadata.artifact.derived_from
                if isinstance(references, list) and any(
                        (record.path.parent / reference.get('artifact_path', '')).resolve().parent in affected
                        for reference in references if isinstance(reference, dict)):
                    expanded.add(record.path.parent)
            if expanded == affected:
                return affected
            affected = expanded
