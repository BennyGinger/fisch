# GPU settings, benchmarks and proposed resource handling

Status: investigation and implementation planning. **No production GPU scheduler
or segmentation worker integration has been implemented by this investigation.**
Tracking's first worker comparison is complete; results and further boundaries
are recorded below. Segmentation and tracking have only been benchmarked separately.

## Current execution and ownership

- The conveyor runs CPU work concurrently subject to step limits. Segmentation
  and tracking share a single GPU executor, so their GPU jobs do not overlap.
- Step `execution`/`workers` settings select experiment-level execution in batch
  mode. Changing segmentation `workers` to 3 does not reproduce these independent
  process benchmarks in the current conveyor.
- Cellpose-kit caches model instances within a process and protects model eval
  with a lock. Its `threading=True` flag adds protection, not frame worker threads.
  The current stack-to-list path evaluates frames sequentially inside Cellpose.
- The old ImageAnalysis pipeline used frame threads for GPU 2D segmentation, but
  eval and TIFF saving shared a lock. Frame loading could overlap; model inference
  did not run concurrently on the shared model.
- New worker orchestration, GPU admission and recovery belong in FIScH, proposed
  under `workflows/runtime/gpu/`, coordinated by the conveyor. Cellpose-kit keeps
  model setup/cache and numerical inference responsibilities.

## Data, hardware and benchmark method

Run: `~/Dropbox/SOTE_Lab/Manuscript/006_5KETE/EndogenousA549/A549-HEK`.
Subset: `HETE/c1949/50nM`, acquisitions ending `001` and `002`, six series each,
45 frames per series, 1024 × 1024, GFP. Read the registered images recorded in
experiment state; never overwrite experimental inputs or outputs.

Hardware: RTX 3060, 12 GiB. Cellpose 3.1.1.3, cellpose-kit 1.4.0,
Torch 2.10.0+cu128. Saved segmentation settings: cyto3, denoising enabled,
diameter 40, flow threshold 0.4, cell probability threshold -0.1, no stitching,
independent 2D images. All production settings were retained.

Warm-model timing excludes model creation/warmup and quality comparison. GPU
memory figures below are approximate driver-reported process totals, excluding
desktop/graphics memory. Full-stack trials include loading and temporary saving;
sample trials include dispatch/result delivery with preloaded pixels. Disk caches
were not flushed. Mask agreement is not a biological accuracy measurement.

## Segmentation findings

### Shared-model threads and array batching: eight frames, three repetitions

| Method | Median seconds |
| --- | ---: |
| Current stack/list path | 4.86 |
| Two frame threads, shared model/lock | 4.98 |
| Four frame threads, shared model/lock | 5.03 |
| Array batching with per-frame normalization | 4.84 |
| Current path, denoising disabled (diagnostic only) | 3.47 |

Threads produced exactly the same masks but no speedup. Naive array batching
changed predictions because denoising normalized across frames. Explicit
`normalize.norm3D=False` restored almost identical boundaries and perfect AP50
agreement, with no meaningful speedup and roughly twice the GPU allocation for
the tested patch batch of 16. Denoising-off saved about 29% but changed predictions
substantially; **removing denoising is rejected as a production optimization**.

### Independent persistent GPU processes

Each worker holds its own denoising/segmentation models and lock. No shared model
is evaluated concurrently without protection. The eight-frame pilot reduced
4.96 s to 4.01 s with two workers, about 19% less time and exactly equal masks.

Full confirmation: both acquisitions, **12 stacks and 540 frames**, one complete
pass per configuration, full-stack jobs assigned to persistent workers:

| Workers | Complete workload time | Combined GPU memory |
| --- | ---: | ---: |
| 1 | 348.71 s (5:49) | 1008 MiB |
| 2 | 277.65 s (4:38) | 2016 MiB |

This is **20.4% less time / 1.256× throughput**. Every mask across all 12 stacks
matched exactly. Source sizes/mtimes remained unchanged.

### Worker scaling: twelve sampled frames, three repetitions

Twelve divides evenly among 1/2/3/4 workers. Three was tested first; four was
allowed only because three improved over two, following the user's stop rule.

| Workers | Median seconds | Approximate combined GPU memory |
| --- | ---: | ---: |
| 1 | 7.55 | 1000 MiB |
| 2 | 6.14 | 2000 MiB |
| 3 | 5.88 | 3000 MiB |
| 4 | 5.90 | 4000 MiB |

All outputs were exactly equal in every repetition. Three saved another 4.2%
relative to two. Four showed no demonstrated additional benefit; ranges overlap.
The agreed target is **default maximum 3 segmentation workers**, with automatic
reduction when resources are insufficient. This is not a universal optimum:
larger images, 3D, model choices, available CPU/RAM and other GPUs change costs.
Only one GPU was tested, and only the 1→2 improvement received a full-run test.

## Proposed GPU resource handling (not implemented)

1. Use independent persistent processes, retain model reuse, and cap useful work
   by ready independent tasks. Do not silently change denoising or scientific
   parameters to fit memory.
2. Detect a confirmed CUDA out-of-memory exception in the worker, including its
   preserved cause chain, before crossing the process boundary. Return a small
   structured failure identifying the task and GPU OOM.
3. Stop dispatching new work; reconcile successful/unfinished tasks, release the
   affected pool and its GPU allocations, then retry unfinished work with
   **3 → 2 → 1**. Retain the reduced limit for the rest of the run and print an
   orange console warning. Completed valid outputs must be preserved.
4. If one worker still cannot fit, report a controlled processing failure while
   keeping the GUI available. This cannot guarantee recovery from driver/OS faults.
5. Invalid settings, corrupt inputs, model errors, unrelated RuntimeErrors and
   unexplained worker death must not be reclassified as OOM. A broken process pool
   alone does not establish memory exhaustion.
6. Validate retry limits, wrapped OOM classification, retained successes, cleanup,
   cancellation, and unrelated-error propagation with injected failures before
   shipping. Add isolated GPU checks without disrupting other jobs.

Memory headroom is a safety consideration, not a speed predictor. The RTX 3060
does not support NVIDIA MIG hardware partitioning. PyTorch allocator caps are not
reserved compute partitions. Avoid a fixed 6-GiB segmentation/6-GiB tracking split.
The conveyor needs common GPU scheduling; a full-run segmentation-before-tracking
barrier would undermine its intended per-experiment asynchronous operation.
Whether to allow segmentation and tracking concurrently remains unbenchmarked.

Sources: [Cellpose 3 timing guidance](https://cellpose.readthedocs.io/en/v3.1.1.1/benchmark.html),
[NVIDIA MIG support](https://docs.nvidia.com/datacenter/tesla/mig-user-guide/latest/supported-gpus.html),
[PyTorch allocator limits](https://docs.pytorch.org/docs/stable/generated/torch.cuda.memory.set_per_process_memory_fraction.html),
[CUDA OOM exception](https://docs.pytorch.org/docs/stable/generated/torch.cuda.OutOfMemoryError.html),
[Python process-pool failures](https://docs.python.org/3.12/library/concurrent.futures.html).

## Tracking investigation and benchmark plan

- Backend: Tracklink/Trackastra 0.5.6, `general_2d`, `greedy_nodiv`, maximum distance
  150. Saved optional static-mask repair is enabled: shape similarity 0.9, minimum
  appearances 15, extrapolate both ends. Include it and time it separately.
- Tracking must retain each complete time series: **do not distribute individual
  frames among trackers**, which would break temporal association.
- The current adapter creates a Trackastra model inside each tracking call;
  retaining a configured `TrackModel` does not provide Cellpose-style model reuse.
  Benchmark that actual behavior first, without changing production caching.
- The inspected Tracklink backend already supports batch-local CUDA OOM recovery
  in association prediction (batch decrement, then CPU fallback at batch size one).
  Record recovery/fallback warnings: results involving CPU fallback cannot be
  described as purely GPU timings. Do not modify or bypass that behavior.
- Use existing segmentation masks plus the same registered GFP images. Run one
  tracking worker first, then independent workers over separate complete series.
  Keep segmentation benchmarking stopped; tracking tests run separately.
- Record full tracking time, backend time, static repair, loading/saving, CUDA
  memory, and exact masks/track tables. If track IDs differ, compare temporal
  identities with a single mapping across the complete sequence, not merely
  per-frame object overlap. Preserve inputs and outputs in the experiment folders.
- Begin with the six series of acquisition `001`, keeping all 45 frames to match
  the saved minimum-appearances setting. Compare 1/2/3 workers; stop increasing
  if performance regresses. Confirm promising results on both acquisitions only
  if necessary. Concurrent segmentation+tracking is a separate future experiment.

### Tracking results: six complete series, 270 frames

One full pass per configuration on acquisition `001`, with existing segmentation
masks and registered GFP images. All saved tracking/repair settings above were
retained. Spawned worker processes handle separate complete series; no temporal
splitting. Timings include loading, current backend/model loading, repair and
temporary output saving, excluding worker startup/warmup and output comparison.

| Tracking worker processes | Complete workload time | Speedup vs 1 | Combined sampled GPU memory |
| --- | ---: | ---: | ---: |
| 1 | 173.37 s | 1.00× | 224 MiB |
| 2 | 97.34 s | 1.78× | 432 MiB |
| 3 | 78.15 s | 2.22× | 640 MiB |

Three workers reduced elapsed time by about **55%** versus one and another 20%
versus two. In all six series, both raw/repaired masks and track-table CSVs matched
the single-worker result **exactly**. All source image/mask sizes and mtimes, and
all inspected tracking numerical source-code hashes, remained unchanged. No
external compute process or CUDA OOM/CPU fallback was reported during the tests.
The observed association-prediction batch size was 4 on CUDA.

The important distinction is **CPU work**:

- Single-worker backend total: **9.81 s**, including model loading, CPU feature
  extraction, association prediction, graph linking and mask relabelling.
- Single-worker static-mask repair total: **162.32 s**, about **94%** of elapsed
  tracking time. This part uses CPU/NumPy/SciPy, not GPU inference.
- The worker improvement therefore mainly demonstrates parallel CPU repair across
  experiments; it is not evidence that three GPU inference jobs are necessary.
- Current conveyor resource ownership covers the entire tracking step, including
  that long CPU repair. A promising future design is to release GPU ownership
  after backend work and schedule repair/finalization on the CPU, allowing the
  next GPU job to proceed. Preserve tracking artifact readiness until repair and
  publication finish. This scheduling change has **not** been implemented or
  benchmarked alongside segmentation/other CPU steps.

Tracklink already handles some association OOMs internally, so those do not reach
FIScH as exceptions. The benchmark records warning/fallback observations only;
production resource policy would need explicit backend execution status if it
must react to that recovery. Do not turn warning-string matching into a generic
production failure classifier.

These are isolated tracking passes, not complete conveyor throughput measurements.
Other concurrent CPU stages could reduce the benefit. The six full sequences were
retained because minimum appearances is 15. Another GPU and simultaneous
segmentation/tracking have **not** been tested. The 4/5-worker extension follows.

### Tracking extension: 3, 4 and 5 workers on both acquisitions

Fresh comparison over **12 complete series / 540 frames**, with the same saved
settings, current adapter behavior, mask repair, inputs and timing boundaries.
One full pass per worker count, in increasing order. Four improved over three,
so five was tested; the stop-on-regression condition was not reached.

| Tracking worker processes | Complete workload time | Speedup vs fresh 3-worker baseline | Combined sampled GPU memory |
| --- | ---: | ---: | ---: |
| 3 | 149.93 s (2:30) | 1.000× | 660 MiB |
| 4 | 134.85 s (2:15) | 1.112× | 866 MiB |
| 5 | 126.93 s (2:07) | 1.181× | 1072 MiB |

Four saves **10.1%** of elapsed time relative to three; five saves another
**5.9%** relative to four, or **15.3%** relative to three. Five is the fastest
tracking process count tested, with diminishing returns. No higher count was run.

All 12 raw/repaired tracking masks and track-table CSVs matched the fresh 3-worker
baseline **exactly** with both four and five workers. No CUDA OOM/CPU fallback,
external compute process, input fingerprint change or tracking code-hash change
was observed. Source data, production settings and scheduler code were untouched.

This continues to measure mainly **CPU repair concurrency**, not a need for five
GPU inference slots. Summed per-task repair time increased from 398 s with three
workers to 551 s with five, even as total wall time fell: individual jobs became
slower under higher concurrency. Real conveyor CPU work may reduce these gains.
GPU memory remains modest; unused VRAM alone does not determine the useful count.

Twelve tasks divide evenly among three/four workers but not five. Dynamic task
assignment and final-worker imbalance are included in these real-workload times;
this is not a universal optimum for arbitrary run lengths. This was one complete
pass per configuration on one workstation, without segmentation or other CPU
pipeline stages running. Splitting CPU repair from GPU ownership remains a
proposal, not an implemented optimization.

The extended typed harness passes Pyright (**0 errors, 0 warnings**). Plan,
source/code fingerprints, timing/memory samples, raw/repaired masks and track
tables are under `/tmp/fisch-tracking-benchmark/worker-scaling/`; a readable
`report.md` and complete `report.json` retain the details.

Validation: typed tracking harness passes Pyright (**0 errors, 0 warnings**).
Temporal identity-comparison checks accept one global ID renaming but reject
per-frame identity swaps and extra tracks; actual benchmark outputs were bitwise
equal and needed no relabelling. No production Python changes were made.

## Reproducibility and artifacts

Temporary segmentation harnesses, raw JSON results and masks are currently under
`/tmp/fisch-cellpose-benchmark/` (`report.md`, `gpu-workers/report.md`,
`both-acquisitions/report.md`, `worker-scaling/report.md`). Temporary files are not
durable project documentation; the numerical findings and limitations are retained
in this file. Benchmark harnesses are typed; Pyright passed. Tracking plan,
numerical-code fingerprints, incremental results, full JSON report, raw/repaired
masks and track tables are under `/tmp/fisch-tracking-benchmark/`.

## Implementation following the benchmark

Tracking repair is now an independent persisted CPU task, rather than a tail of
GPU tracking. The shared runtime coordinates up to three Segmentation model
processes, one Tracking GPU worker, and up to five CPU Repair workers. Repair
admission also considers CPU allocation and estimated mask-volume/RAM demand.
This estimate is a concurrency safeguard, not a guarantee against CPU exhaustion.
The runtime does not reserve a fixed fraction of VRAM for either algorithm.

Typed CUDA OOM is classified inside the child, then outstanding jobs drain before
replacing the model pool and retrying unfinished Segmentation at lower capacity.
Completed outputs survive recovery. Unrelated errors and unexplained process
death are surfaced without treating them as allocation failures. The reduced
Segmentation cap persists across the run, including GPU-family switches.

Validation evidence belongs to the staged
[implementation record](tracking_repair_rebuild_manager_and_gpu_execution_plan.md). Deterministic
resource-failure tests and actual spawned CPU publication are distinct from a new
hardware benchmark; the timings above remain the original isolated measurements.
