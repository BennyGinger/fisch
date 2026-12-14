"""Bound persistent scientific workers and recover only from confirmed CUDA OOM."""

from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
import logging
import multiprocessing
import os
from pathlib import Path
from math import prod
import sys
import psutil
from threading import Condition
from typing import Any

from fisch.workflows.definitions.models import StepProfile
from fisch.run_data.api import ExperimentState

logger = logging.getLogger(__name__)
Runner = Callable[[Any, ExperimentState, StepProfile], list[ExperimentState]]


@dataclass(frozen=True)
class WorkerResult:
    """
    Carry a typed resource failure across process boundaries without parsing text.
    """
    states: list[ExperimentState]
    cuda_oom: bool = False
    detail: str = ''


def is_cuda_oom(error: BaseException) -> bool:
    """
    Inspect the typed exception chain before multiprocessing serializes it.
    """
    torch = sys.modules.get('torch')
    if torch is None:
        return False
    oom_type = torch.cuda.OutOfMemoryError
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, oom_type):
            return True
        current = current.__cause__ or current.__context__
    return False


def execute_resource_item(runner: Runner, settings: Any, state: ExperimentState, profile: StepProfile) -> WorkerResult:
    """
    Execute in the child and classify CUDA allocation failures before serialization.
    """
    try:
        if profile.step_name == 'segment':
            settings = settings.model_copy(update={'execution': 'process'})
        return WorkerResult(runner(settings, state, profile))
    except Exception as error:
        if is_cuda_oom(error):
            return WorkerResult([], cuda_oom=True, detail=str(error))
        raise


def configure_scientific_worker() -> None:
    """
    Keep native CPU thread pools from multiplying across scientific processes.
    """
    import cv2
    import torch
    cv2.setNumThreads(1)
    torch.set_num_threads(1)


def cpu_worker_limit(requested: int = 5) -> int:
    """
    Bound independent CPU repair workers by the process CPU allocation.
    """
    count = len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else (os.cpu_count() or 1)
    return max(1, min(5, requested, count))


def volume_worker_limit(state: ExperimentState, profile: StepProfile, maximum: int = 5) -> int:
    """
    Estimate a conservative process cap from source volume and available host RAM.
    """
    path = state.artifact(profile.input_artifact)
    if path is None or not path.is_file():
        return min(maximum, cpu_worker_limit())
    from scope_io import ScopeIO
    voxels = prod(ScopeIO.from_path(path).reader.shape)
    available = psutil.virtual_memory().available
    # Respect a container limit when one is present; host free RAM can be larger.
    limit_path = Path('/sys/fs/cgroup/memory.max')
    current_path = Path('/sys/fs/cgroup/memory.current')
    if limit_path.is_file() and current_path.is_file():
        limit = limit_path.read_text().strip()
        if limit.isdecimal():
            available = min(available, max(0, int(limit) - int(current_path.read_text())))
    # Reserve room for input/output labels, repair temporaries and other stages.
    per_worker = voxels * 32 + 512 * 1024 * 1024
    return max(1, min(maximum, cpu_worker_limit(), int(available * .6) // per_worker))


class ScientificWorkers:
    """
    Keep one GPU family active and retain a reduced segmentation cap after OOM.
    """
    def __init__(self, segmentation_workers: int = 3, repair_workers: int = 5) -> None:
        """
        Initialize lazy pools; no scientific models are loaded in the GUI process.
        """
        self.segmentation_limit = max(1, min(3, segmentation_workers))
        self.repair_limit = cpu_worker_limit(repair_workers)
        self._gpu: ProcessPoolExecutor | None = None
        self._repair: ProcessPoolExecutor | None = None
        self._family: str | None = None
        self._condition = Condition()
        self._closed = False
        self._active = 0
        self._repair_active = 0
        self._generation = 0
        self._recovering = False
        self._fatal_oom: str | None = None

    def run(self, runner: Runner, settings: Any, state: ExperimentState, profile: StepProfile) -> list[ExperimentState]:
        """
        Run persisted Repair on CPU or a coordinated model task on the GPU pool.
        """
        if profile.step_name == 'repair_track':
            return self._run_repair(runner, settings, state, profile)
        return self._run_gpu(runner, settings, state, profile)

    def _run_repair(self, runner: Runner, settings: Any, state: ExperimentState, profile: StepProfile) -> list[ExperimentState]:
        """
        Admit bounded CPU work without acquiring GPU ownership.
        """
        with self._condition:
            if self._closed:
                raise RuntimeError('Scientific worker execution has stopped.')
            requested = getattr(settings, 'workers', None) or 5
            if getattr(settings, 'execution', None) == 'serial':
                requested = 1
            self.repair_limit = min(self.repair_limit, requested, volume_worker_limit(state, profile))
            while self._repair_active >= self.repair_limit and not self._closed:
                self._condition.wait()
            if self._closed:
                raise RuntimeError('Scientific worker execution has stopped.')
            if self._repair is None:
                self._repair = ProcessPoolExecutor(self.repair_limit, mp_context=multiprocessing.get_context('spawn'), initializer=configure_scientific_worker)
            future = self._repair.submit(execute_resource_item, runner, settings, state, profile)
            self._repair_active += 1
        try:
            result = future.result()
            if result.cuda_oom:
                raise RuntimeError('Unexpected CUDA allocation during CPU Repair: ' + result.detail)
            return result.states
        finally:
            with self._condition:
                self._repair_active -= 1
                self._condition.notify_all()

    def _run_gpu(self, runner: Runner, settings: Any, state: ExperimentState, profile: StepProfile) -> list[ExperimentState]:
        """
        Execute one GPU family at a time and retain successful publications.
        """
        while True:
            with self._condition:
                requested = getattr(settings, 'workers', None) or 3
                if getattr(settings, 'execution', None) == 'serial':
                    requested = 1
                if profile.step_name == 'segment':
                    self.segmentation_limit = min(self.segmentation_limit, requested, volume_worker_limit(state, profile, 3))
                while True:
                    if self._closed:
                        raise RuntimeError('Scientific worker execution has stopped.')
                    if self._fatal_oom is not None:
                        raise RuntimeError('CUDA memory exhausted with one worker: ' + self._fatal_oom)
                    limit = self.segmentation_limit if profile.step_name == 'segment' else 1
                    if (not self._recovering and self._active < limit
                            and (not self._active or self._family == profile.step_name)):
                        break
                    self._condition.wait()
                if self._gpu is not None and self._family != profile.step_name:
                    self._gpu.shutdown(wait=True, cancel_futures=True)
                    self._gpu = None
                if self._gpu is None:
                    self._gpu = ProcessPoolExecutor(limit, mp_context=multiprocessing.get_context('spawn'), initializer=configure_scientific_worker)
                    self._family = profile.step_name
                generation = self._generation
                future = self._gpu.submit(execute_resource_item, runner, settings, state, profile)
                self._active += 1
            try:
                result = future.result()
            except BaseException:
                with self._condition:
                    self._active -= 1
                    self._condition.notify_all()
                raise
            with self._condition:
                self._active -= 1
                self._condition.notify_all()
                if not result.cuda_oom:
                    return result.states
                self._recover_gpu(generation, result, profile)

    def _recover_gpu(self, generation: int, result: WorkerResult, profile: StepProfile) -> None:
        """
        Drain allocation failures under the admission condition and reduce capacity.
        """
        if self._closed:
            raise RuntimeError('Scientific worker execution has stopped.')
        leader = generation == self._generation and not self._recovering
        if leader:
            self._recovering = True
            while self._active and not self._closed:
                self._condition.wait()
            if self._closed:
                raise RuntimeError('Scientific worker execution has stopped.')
            assert self._gpu is not None
            self._gpu.shutdown(wait=True, cancel_futures=True)
            self._gpu = None
            if profile.step_name != 'segment' or self.segmentation_limit == 1:
                self._fatal_oom = result.detail
            else:
                self.segmentation_limit -= 1
                logger.warning('CUDA out of memory: retrying unfinished segmentation with %d workers.', self.segmentation_limit)
            self._generation += 1
            self._recovering = False
            self._condition.notify_all()
        else:
            while generation == self._generation and not self._closed:
                self._condition.wait()
            if self._closed:
                raise RuntimeError('Scientific worker execution has stopped.')

    def close(self) -> None:
        """
        Release model processes and cancel queued work when execution ends.
        """
        with self._condition:
            if self._closed:
                return
            self._closed = True
            self._condition.notify_all()
            pools = (self._gpu, self._repair)
        for pool in pools:
            if pool is not None:
                pool.shutdown(wait=True, cancel_futures=True)
        self._gpu = self._repair = None

    def __enter__(self) -> 'ScientificWorkers':
        """
        Return the run's shared resource coordinator.
        """
        return self

    def __exit__(self, *args: object) -> None:
        """
        Close all process pools on success, failure or cancellation.
        """
        self.close()
