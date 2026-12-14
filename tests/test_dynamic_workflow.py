"""Workflow ordering is defined once and portable results are checked against it."""
from itertools import permutations
from pathlib import Path
from shutil import copytree
from typing import Any

import numpy as np
import pytest
from scope_io import ScopeIO
from scope_io.metadata.models import ImageMetadata

from fisch.environment import constant as cst
from fisch.tasks.common.artifact_results import save_step_result
from fisch.run_data.api import image_for
from fisch.tasks.common.preview import image_input_for
from fisch.integrity.artifacts import inspect_run
from fisch.integrity.artifacts.conflicts import _workflow_order_problem
from fisch.integrity.artifacts import ArtifactRecord
from fisch.workflows.definitions.inputs import configured_profile
from fisch.workflows.definitions.registry import REGISTRY
from test_experiment_exclusion import _series


def _order(monkeypatch: pytest.MonkeyPatch, preprocess: tuple[cst.StepName, ...]) -> tuple[cst.StepName, ...]:
    """
    Evaluate the constants as a fresh app launch with only WORKFLOW_ORDER edited.
    """
    order = (cst.StepName.CONVERT, *preprocess, cst.StepName.SEGMENT,
             cst.StepName.TRACK, cst.StepName.REPAIR_TRACK, cst.StepName.EDIT_TRACK,
             cst.StepName.DISTANCE_PROFILE, cst.StepName.EXTRACT)
    source = Path(cst.__file__).read_text(encoding='utf-8')
    start = source.index('WORKFLOW_ORDER:')
    end = source.index('\n\n\nDIST_PIPELINE', start)
    source = source[:start] + 'WORKFLOW_ORDER = ' + repr(tuple(map(str, order))) + source[end:]
    namespace: dict[str, Any] = {'__name__': 'workflow_constants_test'}
    exec(compile(source, cst.__file__, 'exec'), namespace)
    for name in ('WORKFLOW_ORDER', 'IMAGE_STEPS', 'IMAGE_STAGE_ARTIFACTS', 'IMAGE_STAGE_NAMES', 'validate_workflow_order'):
        monkeypatch.setattr(cst, name, namespace[name])
    return order


@pytest.mark.parametrize('preprocess', list(permutations((cst.StepName.BG_SUB, cst.StepName.REGISTER_CHANNEL, cst.StepName.REGISTER_TIME))))
def test_one_order_drives_inputs_discovery_and_gui(tmp_path: Path,
                                                  monkeypatch: pytest.MonkeyPatch,
                                                  preprocess: tuple[cst.StepName, ...],
                                                  ) -> None:
    """
    Keep input resolution, saved-image discovery and GUI labels on the same order.
    """
    order = _order(monkeypatch, preprocess)
    config = {str(step): {'enabled': True} for step in order}
    previous = cst.ARTI_IMG_RAW
    for step in preprocess:
        profile = configured_profile(REGISTRY[step].profile, config)
        assert profile.input_artifact == previous
        previous = cst.IMAGE_OUTPUTS[step]
    assert configured_profile(REGISTRY[cst.StepName.SEGMENT].profile, config).input_artifact == previous
    # Reload registry definitions in isolation to verify unconfigured defaults too.
    import fisch.workflows.definitions.registry as registry
    namespace: dict[str, Any] = {'__name__': 'workflow_registry_test'}
    exec(compile(Path(registry.__file__).read_text(), registry.__file__, 'exec'), namespace)
    assert namespace['REGISTRY'][preprocess[0]].profile.input_artifact == cst.ARTI_IMG_RAW
    assert namespace['REGISTRY'][cst.StepName.SEGMENT].profile.input_artifact == previous
    for name in cst.IMAGE_STAGE_NAMES:
        (tmp_path / name).touch()
    image = image_for(tmp_path)
    assert image is not None and image.name == cst.IMAGE_OUTPUT_NAMES[preprocess[-1]]
    import fisch.gui.file_preview.models as models
    namespace = {'__name__': models.__name__}
    exec(compile(Path(models.__file__).read_text(), models.__file__, 'exec'), namespace)
    assert {name: namespace['_FILE_STEPS'][name] for name in cst.IMAGE_STAGE_NAMES} == {
        name: step for step, name in cst.IMAGE_OUTPUT_NAMES.items()}
    config[preprocess[-1]]['enabled'] = False
    assert configured_profile(REGISTRY[cst.StepName.SEGMENT].profile, config).input_artifact == cst.IMAGE_OUTPUTS[preprocess[-2]]


def test_invalid_order_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Reject duplicate, missing or prerequisite-breaking workflow orders.
    """
    order = list(cst.WORKFLOW_ORDER)
    first, second = order.index(cst.StepName.SEGMENT), order.index(cst.StepName.TRACK)
    order[first], order[second] = order[second], order[first]
    monkeypatch.setattr(cst, 'WORKFLOW_ORDER', tuple(order))
    with pytest.raises(ValueError, match='segment must precede track'):
        cst.validate_workflow_order()
    monkeypatch.setattr(cst, 'WORKFLOW_ORDER', tuple(order[:-1]))
    with pytest.raises(ValueError, match='every step exactly once'):
        cst.validate_workflow_order()


def test_portable_results_conflict_after_reorder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Compare two explicit orders independently of the application's current default.
    """
    _order(monkeypatch, (cst.StepName.REGISTER_TIME, cst.StepName.REGISTER_CHANNEL, cst.StepName.BG_SUB))
    root = tmp_path / 'original'
    root.mkdir()
    state = _series(root)[0]
    config = {str(step): {'enabled': step in (cst.StepName.CONVERT, cst.StepName.REGISTER_TIME, cst.StepName.BG_SUB), 'params': {}}
              for step in cst.WORKFLOW_ORDER}
    for step in (cst.StepName.REGISTER_TIME, cst.StepName.BG_SUB):
        profile = configured_profile(REGISTRY[step].profile, config)
        source = state.artifact(profile.input_artifact)
        assert source is not None
        reader = ScopeIO.from_path(source)
        state = save_step_result(reader, reader.get_array().array.astype(np.float32), reader.channel_labels, state, profile)
    assert not inspect_run(root, config).blocking_conflicts
    # Moving the complete acquisition does not change relative provenance.
    moved = tmp_path / 'moved'
    copytree(root, moved)
    assert not inspect_run(moved, config).blocking_conflicts
    from fisch.file_management.compaction import plan_compaction
    from fisch.file_management.compaction import apply_compaction
    compacted = tmp_path / 'compacted'
    copytree(root, compacted)
    apply_compaction(plan_compaction(compacted))
    assert not inspect_run(compacted, config, pre_run=False).blocking_conflicts
    _order(monkeypatch, (cst.StepName.BG_SUB, cst.StepName.REGISTER_CHANNEL, cst.StepName.REGISTER_TIME))
    report = inspect_run(moved, config)
    assert report.blocking_conflicts
    assert any('Workflow order changed' in record.problem for record in report.conflicts)
    assert {cst.StepName.BG_SUB, cst.StepName.REGISTER_TIME} <= {record.step for record in report.conflicts}
    compacted_report = inspect_run(compacted, config, pre_run=False)
    assert any('Workflow order changed' in record.problem for record in compacted_report.blocking_conflicts)


def test_order_history_survives_compacted_image_metadata(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """
    Preserve the recorded baseline when a different preprocessing order is selected.
    """
    _order(monkeypatch, (cst.StepName.REGISTER_TIME, cst.StepName.REGISTER_CHANNEL, cst.StepName.BG_SUB))
    metadata = ImageMetadata().with_custom_metadata({'workflow_order': ['register_time', 'bg_sub']})
    record = ArtifactRecord(tmp_path / cst.ARRAY_NAME, None, metadata)
    assert not _workflow_order_problem(record)
    _order(monkeypatch, (cst.StepName.BG_SUB, cst.StepName.REGISTER_CHANNEL, cst.StepName.REGISTER_TIME))
    assert 'Workflow order changed' in _workflow_order_problem(record)


def test_tuner_finds_metadata_beside_series(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Find saved series metadata when no run settings file is available.
    """
    monkeypatch.setattr("fisch.tasks.common.preview.run_settings_path", lambda parent: tmp_path / "absent.toml")
    state = _series(tmp_path)[0]
    profile = configured_profile(REGISTRY[cst.StepName.BG_SUB].profile, {'convert': {'enabled': True}, 'bg_sub': {'enabled': True}})
    raw = state.artifact(cst.ARTI_IMG_RAW)
    assert raw is not None
    reader = ScopeIO.from_path(raw)
    state = save_step_result(reader, reader.get_array().array.astype(np.float32), reader.channel_labels, state, profile)
    # No settings file: discovery must still find the acquisition's saved state.
    background = state.artifact(cst.ARTI_IMG_BGSUB)
    assert background is not None
    assert image_input_for(background, cst.StepName.BG_SUB) == raw
