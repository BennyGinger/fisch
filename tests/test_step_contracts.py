"""Keep shared step contracts independent and preserve selected input behavior."""

from collections.abc import Mapping
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

from fisch.environment import constant as cst
from fisch.run_data.api import ExperimentState
from fisch.settings.models import TrackSettings
from fisch.steps.api import ArtifactRequirement, DEFINITIONS, StepProfile
from fisch.tasks.api import resolve_inputs, resolve_quantification_mask
from fisch.workflows.planning.api import configured_profile


@pytest.mark.parametrize('module', ['fisch.steps.api', 'fisch.tasks.api'])
def test_shared_step_apis_do_not_import_execution(module: str) -> None:
    """
    Read definitions and resolve paths without initializing orchestration or runners.
    """
    script = """
import importlib
import json
import sys
importlib.import_module(sys.argv[1])
prefixes = ('fisch.workflows', 'fisch.gui', 'fisch.integrity',
            'fisch.tasks.convert', 'fisch.tasks.bg_sub', 'fisch.tasks.segmentation',
            'fisch.tasks.registration', 'fisch.tasks.tracking', 'fisch.tasks.analysis')
print(json.dumps(sorted(name for name in sys.modules
                        if any(name == prefix or name.startswith(prefix + '.')
                               for prefix in prefixes))))
"""
    result = subprocess.run([sys.executable, '-c', script, module],
                            capture_output=True,
                            text=True,
                            check=True,
                            )
    assert json.loads(result.stdout) == []


@pytest.fixture
def mask_state(tmp_path: Path) -> ExperimentState:
    """
    Record distinct existing mask variants without invoking numerical processing.
    """
    artifacts: dict[cst.ArtifactType, Path] = {
        cst.ARTI_IMG_RAW: Path(cst.ARRAY_RAW),
        cst.ARTI_SEG: Path(cst.MASK_SEG),
        cst.ARTI_TRACK: Path(cst.MASK_TRACK),
        cst.ARTI_TRACK_REPAIRED: Path(cst.MASK_TRACK_REPAIRED),
        cst.ARTI_TRACK_EDITED: Path(cst.MASK_TRACK_EDITED),
    }
    for path in artifacts.values():
        (tmp_path / path).write_bytes(b'saved artifact')
    return ExperimentState(workdir=tmp_path,
                           artifacts=artifacts,
                           completed_steps=(cst.StepName.TRACK, cst.StepName.REPAIR_TRACK,
                                            cst.StepName.EDIT_TRACK),
                           )


def _extraction_profile(*, repaired: bool = False, editing: bool = True) -> StepProfile:
    """
    Resolve the selected tracking source and optional accepted editing requirement.
    """
    config: Mapping[str, Any] = {cst.StepName.TRACK: {'enabled': True},
                               cst.StepName.REPAIR_TRACK: {'enabled': repaired},
                               cst.StepName.EDIT_TRACK: {'enabled': editing}}
    return configured_profile(DEFINITIONS[cst.StepName.EXTRACT].profile, config)


@pytest.mark.parametrize('repaired', [False, True])
def test_edited_mask_preserves_the_selected_source_identity(mask_state: ExperimentState, repaired: bool) -> None:
    """
    Prefer edited pixels while retaining raw/repaired tracking labels and provenance keys.
    """
    profile = _extraction_profile(repaired=repaired)
    kind = cst.ARTI_TRACK_REPAIRED if repaired else cst.ARTI_TRACK
    assert profile.additional_artifacts == (kind,)
    assert profile.mask_requirement == ArtifactRequirement(kind,
                                                           preferred_artifacts=(cst.ARTI_TRACK_EDITED,),
                                                           required_step=cst.StepName.EDIT_TRACK,
                                                           )
    selected_kind, path = resolve_quantification_mask(mask_state, profile)
    assert selected_kind == kind
    assert path == mask_state.workdir / cst.MASK_TRACK_EDITED
    assert resolve_inputs(mask_state, profile)[kind] == path


def test_missing_recorded_edited_mask_does_not_fall_back(mask_state: ExperimentState) -> None:
    """
    Reject a missing preferred revision even when its unedited source still exists.
    """
    (mask_state.workdir / cst.MASK_TRACK_EDITED).unlink()
    assert (mask_state.workdir / cst.MASK_TRACK).is_file()
    with pytest.raises(ValueError, match='selected tracking mask'):
        resolve_quantification_mask(mask_state, _extraction_profile())


def test_editing_requires_acceptance_before_using_a_saved_mask(mask_state: ExperimentState) -> None:
    """
    Existing edited pixels alone do not satisfy an included interactive editing step.
    """
    state = replace(mask_state, completed_steps=(cst.StepName.TRACK,))
    with pytest.raises(ValueError, match='accepted Edit tracking'):
        resolve_quantification_mask(state, _extraction_profile())


def test_accepted_historical_alias_remains_usable(mask_state: ExperimentState) -> None:
    """
    Reuse accepted edits recorded under the older tracking artifact identity.
    """
    artifacts = dict(mask_state.artifacts)
    artifacts.pop(cst.ARTI_TRACK_EDITED)
    artifacts[cst.ARTI_TRACK] = Path(cst.MASK_TRACK_EDITED)
    state = replace(mask_state, artifacts=artifacts)
    assert resolve_quantification_mask(state, _extraction_profile()) == (
        cst.ARTI_TRACK, state.workdir / cst.MASK_TRACK_EDITED)
    assert resolve_quantification_mask(state, _extraction_profile(editing=False)) == (
        cst.ARTI_TRACK, state.workdir / cst.MASK_TRACK)


def test_unconfigured_mask_lookup_keeps_its_saved_variant_fallback(mask_state: ExperimentState) -> None:
    """
    State-only inspection may locate edited masks without imposing workflow acceptance.
    """
    state = replace(mask_state, completed_steps=())
    assert resolve_quantification_mask(state) == (cst.ARTI_TRACK_EDITED,
                                                 state.workdir / cst.MASK_TRACK_EDITED)


def test_segmentation_selection_does_not_require_tracking_edits(mask_state: ExperimentState) -> None:
    """
    Keep segmentation quantification independent of an unrelated editing inclusion.
    """
    profile = configured_profile(DEFINITIONS[cst.StepName.EXTRACT].profile,
                                 {cst.StepName.SEGMENT: {'enabled': True},
                                  cst.StepName.EDIT_TRACK: {'enabled': True}},
                                 )
    state = replace(mask_state, completed_steps=())
    assert profile.mask_requirement is not None
    assert profile.mask_requirement.required_step is None
    assert resolve_quantification_mask(state, profile) == (cst.ARTI_SEG, state.workdir / cst.MASK_SEG)


@pytest.mark.parametrize('repair_enabled,track_overwrite,repair_overwrite,legacy,should_run', [
    (True, False, False, True, False),
    (False, False, False, True, True),
    (True, True, False, True, True),
    (True, False, True, True, True),
    (True, False, False, False, True),
])
def test_runtime_reuses_legacy_finals_only_when_integrity_allows(mask_state: ExperimentState,
                                                               monkeypatch: pytest.MonkeyPatch,
                                                               repair_enabled: bool,
                                                               track_overwrite: bool,
                                                               repair_overwrite: bool,
                                                               legacy: bool,
                                                               should_run: bool,
                                                               ) -> None:
    """
    Respect the shared reuse assessment before bypassing a scheduled tracking runner.
    """
    from fisch.integrity import completion
    from fisch.integrity.inputs import availability
    from fisch.workflows.runtime.steps.api import item_runner_for, StepSpec

    monkeypatch.setattr(completion, 'checkpoint_complete', lambda *args: False)
    monkeypatch.setattr(availability, 'reusable_output', lambda *args: False)
    monkeypatch.setattr(availability, 'legacy_final_without_raw', lambda state: legacy)
    calls: list[ExperimentState] = []

    def runner(settings: TrackSettings, state: ExperimentState, profile: StepProfile) -> list[ExperimentState]:
        """
        Record actual processing without opening or modifying saved artifacts.
        """
        calls.append(state)
        return [state]

    config: Mapping[str, Any] = {
        'track': {'enabled': True, 'params': {'overwrite': track_overwrite}},
        'repair_track': {'enabled': repair_enabled, 'params': {'overwrite': repair_overwrite}},
    }
    profile = configured_profile(DEFINITIONS[cst.StepName.TRACK].profile, config)
    spec = StepSpec(profile, TrackSettings, runner, 'cpu', workflow_config=config)
    settings = TrackSettings(channel_to_track=['GFP'], overwrite=track_overwrite)
    assert item_runner_for(spec)(settings, mask_state, profile) == [mask_state]
    assert bool(calls) is should_run
