"""Exercise transactional publication across the planning/execution boundary."""

from pathlib import Path

import pytest

from fisch.channel_labels.lock import run_write_guard
from fisch.environment import constant as cst
from fisch.environment.paths import experiment_state_path
from fisch.file_management import api as files
from fisch.settings.loader import load_settings, run_settings_path
from fisch.workflows.experiments import ExperimentState, discover_saved_states, save_experiment_state


@pytest.mark.parametrize('verification_fails', [False, True])
def test_rebuild_publication_remains_reversible_until_verified(tmp_path: Path, verification_fails: bool) -> None:
    """
    Commit cleanup only after workflow verification, restoring all files on failure.
    """
    acquisition = tmp_path / 'source'
    folder = acquisition / 'source_s1'
    folder.mkdir(parents=True)
    original = acquisition / 'source.tif'
    original.write_bytes(b'original acquisition')
    current = folder / cst.ARRAY_RAW
    current.write_bytes(b'rebuilt output')
    superseded = folder / cst.ARRAY_NAME
    superseded.write_bytes(b'previous compacted output')
    state = ExperimentState(workdir=folder,
                            artifacts={cst.ARTI_RAW: Path('../source.tif'),
                                       cst.ARTI_IMG: Path(current.name),
                                       cst.ARTI_IMG_RAW: Path(current.name),
                                       cst.ARTI_IMG_COMPACTED: Path(superseded.name)},
                            compacted=True,
                            migration_checkpoint=str(cst.StepName.CONVERT),
                            run_dir=tmp_path,
                            )
    save_experiment_state(state)
    state_path = experiment_state_path(folder)
    state_before = state_path.read_bytes()
    settings = run_settings_path(tmp_path)
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text('[convert]\nenabled = false\n', encoding='utf-8')
    settings_before = settings.read_bytes()
    kept: dict[Path, set[Path | None]] = {folder: {original, current}}

    def publish() -> None:
        """
        Model workflow verification inside the executor's publication transaction.
        """
        with run_write_guard(tmp_path):
            with files.finalize_rebuild(tmp_path, [state], kept, (str(cst.StepName.CONVERT),)):
                assert not superseded.exists()
                assert not discover_saved_states(tmp_path)[0].compacted
                if verification_fails:
                    raise ValueError('dependency verification failed')

    if verification_fails:
        with pytest.raises(ValueError, match='dependency verification failed'):
            publish()
        assert superseded.read_bytes() == b'previous compacted output'
        assert state_path.read_bytes() == state_before
        assert settings.read_bytes() == settings_before
    else:
        publish()
        assert not superseded.exists()
        rebuilt = discover_saved_states(tmp_path)[0]
        assert not rebuilt.compacted and rebuilt.migration_checkpoint is None
        assert cst.ARTI_IMG_COMPACTED not in rebuilt.artifacts
        assert load_settings(settings)['convert']['enabled']
    assert current.read_bytes() == b'rebuilt output'
    assert original.read_bytes() == b'original acquisition'
