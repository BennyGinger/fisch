"""Deterministic resource recovery, exclusivity and process serialization checks."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
import torch

from fisch.environment import constant as cst
from fisch.workflows.definitions import DEFINITIONS
from fisch.run_data.api import ExperimentState
from fisch.workflows.runtime.resources import pools


def _identity(settings: Any, state: ExperimentState, profile: Any) -> list[ExperimentState]:
    """
    Return a picklable result without reading scientific input data.
    """
    return [state]


def test_typed_cuda_oom_follows_cause_without_message_guessing() -> None:
    """
    Classify typed wrapped CUDA OOM, excluding unrelated memory/runtime failures.
    """
    error = RuntimeError('tracking failed')
    error.__cause__ = torch.cuda.OutOfMemoryError('test allocation')
    assert pools.is_cuda_oom(error)
    assert not pools.is_cuda_oom(MemoryError('CPU allocation'))
    assert not pools.is_cuda_oom(RuntimeError('CUDA out of memory'))


def test_oom_reduces_pool_and_preserves_successes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Retry only failed items at 3, 2 and 1 while retaining successful results.
    """
    sizes: list[int] = []
    attempts: dict[str, int] = {}

    class FakePool(ThreadPoolExecutor):
        """
        Keep deterministic worker failures in process while exercising recovery.
        """
        def __init__(self, maximum: int, **kwargs: Any) -> None:
            """
            Record each replacement pool's capacity.
            """
            sizes.append(maximum)
            super().__init__(max_workers=maximum)

    def runner(settings: Any, state: ExperimentState, profile: Any) -> list[ExperimentState]:
        """
        Fail one item until the reduced pool reaches one worker.
        """
        key = state.workdir.name
        attempts[key] = attempts.get(key, 0) + 1
        if key == 'oom' and sizes[-1] > 1:
            raise torch.cuda.OutOfMemoryError('injected')
        return [state]

    monkeypatch.setattr(pools, 'ProcessPoolExecutor', FakePool)
    profile = DEFINITIONS[cst.StepName.SEGMENT].profile
    from fisch.settings.models import SegmentSettings
    settings = SegmentSettings()
    good = ExperimentState.init(tmp_path / 'good', tmp_path / 'raw.tif')
    retry = ExperimentState.init(tmp_path / 'oom', tmp_path / 'raw.tif')
    with pools.ScientificWorkers() as workers:
        assert workers.run(runner, settings, good, profile) == [good]
        assert workers.run(runner, settings, retry, profile) == [retry]
        assert workers.segmentation_limit == 1
        assert workers.run(runner, settings, good, profile) == [good]
    assert sizes == [3, 2, 1]
    assert attempts == {'good': 2, 'oom': 3}


def test_unrelated_failure_does_not_reduce_workers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Propagate scientific failures and preserve the resource limit.
    """
    class FakePool(ThreadPoolExecutor):
        """
        Use ordinary threads to inject deterministic exceptions.
        """
        def __init__(self, maximum: int, **kwargs: Any) -> None:
            """
            Match the process-pool construction contract.
            """
            super().__init__(max_workers=maximum)

    def fail(settings: Any, state: ExperimentState, profile: Any) -> list[ExperimentState]:
        """
        Raise an unrelated failure.
        """
        raise ValueError('bad scientific input')

    monkeypatch.setattr(pools, 'ProcessPoolExecutor', FakePool)
    with pools.ScientificWorkers() as workers:
        with pytest.raises(ValueError, match='bad scientific input'):
            workers.run(fail, None, ExperimentState.init(tmp_path, tmp_path / 'raw.tif'), DEFINITIONS[cst.StepName.TRACK].profile)
        assert workers.segmentation_limit == 3


def test_real_spawn_serializes_state_and_profile(tmp_path: Path) -> None:
    """
    Exercise an actual persistent spawned process without requiring a GPU.
    """
    state = ExperimentState.init(tmp_path, tmp_path / 'raw.tif')
    profile = DEFINITIONS[cst.StepName.REPAIR_TRACK].profile
    with pools.ScientificWorkers(repair_workers=1) as workers:
        assert workers.run(_identity, None, state, profile) == [state]
        assert workers.run(_identity, None, state, profile) == [state]


def test_gpu_families_never_overlap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Drain segmentation before allowing tracking to acquire GPU ownership.
    """
    from threading import Event
    from fisch.settings.models import SegmentSettings
    started, release, tracked = Event(), Event(), Event()

    class FakePool(ThreadPoolExecutor):
        """
        Exercise concurrent family admission deterministically.
        """
        def __init__(self, maximum: int, **kwargs: Any) -> None:
            """
            Accept the process-pool construction contract.
            """
            super().__init__(max_workers=maximum)

    def runner(settings: Any, state: ExperimentState, profile: Any) -> list[ExperimentState]:
        """
        Hold the segmentation job until the test explicitly releases it.
        """
        if profile.step_name == cst.StepName.SEGMENT:
            started.set()
            assert release.wait(5)
        else:
            assert release.is_set()
            tracked.set()
        return [state]

    monkeypatch.setattr(pools, 'ProcessPoolExecutor', FakePool)
    state = ExperimentState.init(tmp_path, tmp_path / 'raw.tif')
    with pools.ScientificWorkers() as workers, ThreadPoolExecutor(2) as callers:
        segmentation = callers.submit(workers.run, runner, SegmentSettings(), state, DEFINITIONS[cst.StepName.SEGMENT].profile)
        assert started.wait(5)
        tracking = callers.submit(workers.run, runner, None, state, DEFINITIONS[cst.StepName.TRACK].profile)
        assert not tracked.is_set()
        release.set()
        assert segmentation.result(timeout=5) == [state]
        assert tracking.result(timeout=5) == [state]


def test_concurrent_oom_drains_without_retrying_successes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Coordinate simultaneous OOM results and retain a peer's successful publication.
    """
    from threading import Barrier
    from fisch.settings.models import SegmentSettings
    barrier = Barrier(3)
    sizes: list[int] = []
    attempts: dict[str, int] = {}

    class FakePool(ThreadPoolExecutor):
        """
        Allow three simultaneous jobs to finish with mixed outcomes.
        """
        def __init__(self, maximum: int, **kwargs: Any) -> None:
            """
            Record capacity for each drained replacement pool.
            """
            sizes.append(maximum)
            super().__init__(max_workers=maximum)

    def runner(settings: Any, state: ExperimentState, profile: Any) -> list[ExperimentState]:
        """
        Fail two peers once while the third completes successfully.
        """
        key = state.workdir.name
        attempts[key] = attempts.get(key, 0) + 1
        if attempts[key] == 1:
            barrier.wait(timeout=5)
            if key != 'good':
                raise torch.cuda.OutOfMemoryError('injected concurrent allocation failure')
        return [state]

    monkeypatch.setattr(pools, 'ProcessPoolExecutor', FakePool)
    states = [ExperimentState.init(tmp_path / name, tmp_path / 'raw.tif') for name in ('bad1', 'good', 'bad2')]
    with pools.ScientificWorkers() as workers, ThreadPoolExecutor(3) as callers:
        futures = [callers.submit(workers.run, runner, SegmentSettings(), state, DEFINITIONS[cst.StepName.SEGMENT].profile)
                   for state in states]
        assert [future.result(timeout=5) for future in futures] == [[state] for state in states]
    assert sizes == [3, 2]
    assert attempts == {'bad1': 2, 'good': 1, 'bad2': 2}


def test_cpu_repair_does_not_hold_gpu_ownership(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Admit the next segmentation task while a persisted repair task is still active.
    """
    from threading import Event
    from fisch.settings.models import SegmentSettings
    started, release = Event(), Event()

    class FakePool(ThreadPoolExecutor):
        """
        Keep independent CPU and GPU jobs observable without hardware.
        """
        def __init__(self, maximum: int, **kwargs: Any) -> None:
            """
            Match the process-pool construction contract.
            """
            super().__init__(max_workers=maximum)

    def runner(settings: Any, state: ExperimentState, profile: Any) -> list[ExperimentState]:
        """
        Hold only CPU repair and let GPU work finish independently.
        """
        if profile.step_name == cst.StepName.REPAIR_TRACK:
            started.set()
            assert release.wait(5)
        return [state]

    monkeypatch.setattr(pools, 'ProcessPoolExecutor', FakePool)
    state = ExperimentState.init(tmp_path, tmp_path / 'raw.tif')
    with pools.ScientificWorkers() as workers, ThreadPoolExecutor(2) as callers:
        repair = callers.submit(workers.run, runner, None, state, DEFINITIONS[cst.StepName.REPAIR_TRACK].profile)
        assert started.wait(5)
        try:
            segmentation = callers.submit(workers.run, runner, SegmentSettings(), state, DEFINITIONS[cst.StepName.SEGMENT].profile)
            assert segmentation.result(timeout=5) == [state]
            assert not repair.done()
        finally:
            release.set()
        assert repair.result(timeout=5) == [state]


def test_shutdown_does_not_restart_pool_after_oom(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Drain an in-flight allocation failure without creating workers during shutdown.
    """
    from threading import Event
    from fisch.settings.models import SegmentSettings
    started, closing, release = Event(), Event(), Event()
    sizes: list[int] = []

    class FakePool(ThreadPoolExecutor):
        """
        Observe shutdown admission while keeping a failed scientific job active.
        """
        def __init__(self, maximum: int, **kwargs: Any) -> None:
            """
            Record each created process-pool replacement.
            """
            sizes.append(maximum)
            super().__init__(max_workers=maximum)

        def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
            """
            Signal when admission is closed before the active job drains.
            """
            closing.set()
            super().shutdown(wait, cancel_futures=cancel_futures)

    def runner(settings: Any, state: ExperimentState, profile: Any) -> list[ExperimentState]:
        """
        Return a typed allocation failure after shutdown has already started.
        """
        started.set()
        assert release.wait(5)
        raise torch.cuda.OutOfMemoryError('injected during shutdown')

    monkeypatch.setattr(pools, 'ProcessPoolExecutor', FakePool)
    state = ExperimentState.init(tmp_path, tmp_path / 'raw.tif')
    with pools.ScientificWorkers() as workers, ThreadPoolExecutor(2) as callers:
        job = callers.submit(workers.run, runner, SegmentSettings(), state, DEFINITIONS[cst.StepName.SEGMENT].profile)
        assert started.wait(5)
        stopped = callers.submit(workers.close)
        assert closing.wait(5)
        release.set()
        with pytest.raises(RuntimeError, match='has stopped'):
            job.result(timeout=5)
        stopped.result(timeout=5)
        with pytest.raises(RuntimeError, match='has stopped'):
            workers.run(_identity, SegmentSettings(), state, DEFINITIONS[cst.StepName.SEGMENT].profile)
    assert sizes == [3]


@pytest.mark.parametrize('engine', ['batch', 'conveyor'])
def test_mixed_run_preserves_compacted_processing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, engine: str) -> None:
    """
    Apply global overwrite to editable experiments while compacted peers stay protected.
    """
    from dataclasses import replace
    from fisch.workflows.definitions.registry import REGISTRY
    from fisch.workflows.runtime.batch import run_batch_workflow
    from fisch.workflows.runtime.scheduler import run_workflow_scheduler
    calls: list[Path] = []

    def runner(settings: Any, state: ExperimentState, profile: Any) -> list[ExperimentState]:
        """
        Observe numerical execution without reading image data.
        """
        calls.append(state.workdir)
        return [state]

    spec = REGISTRY[cst.StepName.BG_SUB]
    monkeypatch.setitem(REGISTRY, cst.StepName.BG_SUB, replace(spec, item_runner=runner))
    compacted = ExperimentState(tmp_path / 'compacted', compacted=True)
    editable = ExperimentState(tmp_path / 'editable')
    run = run_batch_workflow if engine == 'batch' else run_workflow_scheduler
    result = run({'bg_sub': {'enabled': True, 'params': {'overwrite': True}}}, [compacted, editable], terminal_progress=False)
    assert calls == [editable.workdir]
    assert next(state for state in result if state.compacted).compacted
    assert compacted.execution_scope is None
