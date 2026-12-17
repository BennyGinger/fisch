# Incremental integrity and responsive GUI inspection

Status: implemented and validated, 2026-12-17. All gates completed below.

## Agreed scope

Preserve the findings and scientific rules of a fresh integrity inspection. Reduce
both repeated inspection triggers and the work of each inspection. On opening a
run, establish a fresh background baseline. Cache only in memory for the open run.
FIScH's own actions are primary change notifications; browser filesystem events
are a safety net. Sync sits beside Full Report, with the same size and design.
No content hashing, persistent inspection database, new fingerprint domain or
continuous whole-run polling. A short timer may batch pending notifications.
Existing pre-run checks, locks, transactional guards and numerical behaviour remain.
Preserve all existing dirty work and do not modify or interrupt real experiments.

## Ownership and handoffs

1. **Run data / inventory**: extract the existing filesystem fingerprint into
   `run_data/fingerprints.py`; add a reusable physical filesystem inventory in
   `run_data/inventory.py`. Supply file facts and deltas, never validity decisions.
   Reuse cached header facts keyed by fingerprint. Input selection retains ignore,
   exclusion and supported-input rules, and may consume a supplied inventory.
2. **Integrity / incremental findings**: index records once by experiment and
   step. Consume a supplied inventory in existing checks. A Qt-free inspection
   session reuses unaffected findings and checks changed experiments plus relevant
   dependencies and master tables. Settings and inclusion changes invalidate the
   appropriate findings. Static and pre-run modes remain distinct; failures are
   never converted into a clean result. No numerical runners in integrity imports.
3. **Workflow / change publication**: after a step publishes an artifact and its
   state successfully, convey the experiment/output change through the existing
   workflow reporter and GUI process message channel. File management continues
   to own publication; its completed actions invalidate relevant inspection data.
4. **GUI / scheduling and presentation**: a small inspection controller owns
   background scheduling, batching, run-switch generations and shutdown. It uses
   the owning APIs, reads draft settings, and never modifies them. Routine GUI
   updates read cached findings. Sync reconciles externally changed paths and
   refreshes affected findings; browser display decoration signals do not cause
   refresh loops. While processing, accumulate changes and keep Running status;
   refresh only after publication/safe completion, including failure/cancellation.

### Shared inventory contract

Proposed public exports from `run_data.api` (agents coordinate changes here):

- `FileFingerprint` and `fingerprint(path)`; absent files return `None`.
- `RunInventory(root, files, directories)` with `total_bytes`.
- `InventoryChanges(added, modified, deleted)` with union `paths`.
- `build_inventory(root)` reads filesystem facts once.
- `reconcile_inventory(previous, paths=None)` returns `(inventory, changes)`;
  omitted hints reconcile the whole run, folder hints reconcile that branch.

Proposed public integrity session contract:

- `InspectionSession(root)` retains process-local inventory and reports.
- `refresh(config, *, paths=None, force=False)` returns an inspection snapshot;
  first call builds baseline, later calls reconcile supplied changes, explicit
  Sync reconciles all relevant paths without rechecking unchanged artifacts.
- Snapshot exposes exactly `inventory` and `report`; GUI presentation derives
  status, raw inputs, locations and cached readiness from those reports.

## Validation gates

- [x] A. Fingerprints/inventory preserve physical facts and selection policies;
  changes detect additions, modifications, deletion and rename without image reads.
- [x] B. Indexed/full and incremental integrity findings match for unchanged runs,
  revised upstream outputs, settings, missing inputs, exclusions and master tables.
  Unchanged refresh avoids unnecessary metadata reads; CLI preflight benefits from
  shared indexing/inventory while retaining authoritative validation.
- [x] C. Completion notifications occur after publication, traverse the existing
  process transport and are collected without checking in-progress outputs.
- [x] D. GUI initial/post-run/settings/action checks run in the background, Sync
  matches Full Report styling, stale run-switch results are discarded, shutdown
  joins workers, browser decoration does not create loops. Existing guards and
  supported GUI interactions remain covered by offscreen tests.
- [x] E. Integrate and review handoffs, update user/dev guides, run focused tests,
  configured Pyright and diff checks. Report hardware/native Qt limits separately.

## Implementation journal

- Initial audit confirms post-run refresh currently runs synchronously, integrity
  repeatedly filters all records per experiment/step, and initial checks repeat
  filesystem/ND2 metadata work. Existing run-data header caching, file-task worker,
  workflow reporter and process channel will be reused rather than duplicated.
- Parallel work is split between inventory, integrity and completion notifications;
  the primary agent owns GUI integration, cross-domain review and documentation.


### Gate A handoff: run-data facts and selection

- `run_data.api` now exports the fingerprint/inventory contract above. Existing
  `inspect_header` caching shares `FileFingerprint`; metadata results are copied
  before returning to prevent callers mutating retained historical provenance.
  TIFF/ND2 header and Parquet schema caches contain metadata only, not pixels or
  table rows, and are bounded in process memory.
- `discover_saved_states(..., inventory=...)` and
  `collect_supported_files(..., inventory=...)` consume a supplied physical
  inventory while preserving existing layouts, legacy recognition, backup
  filtering, ignore/exclusion policies and invalid-state handling.
- Run-data remains independent of integrity, workflows, numerical tasks and Qt.
  No disk cache or serialization format is introduced.

### Gate B handoff: integrity findings

- `integrity.api.inspect_run` builds one physical inventory for filesystem checks
  when none is supplied. Grouping by series/step removes repeated whole-record
  filtering. Space-only/omitted checks do not scan. The optional final report field
  `inventory` carries physical facts or an explicit unavailable reason.
- `InspectionSession.refresh` reuses unchanged findings; changed experiments and
  their recorded dependents use existing checker functions. Master-table findings
  are recomposed. Re-inclusion uses newly discovered state, covering previously
  excluded experiments absent from the cached active report.
- Unrelated logs/notebooks/unsupported presentation files only update physical
  facts/size. Folder hints with no meaningful change do not force science checks.
  Known file hints can invalidate an unchanged fingerprint after internal actions.
- Settings changes conservatively reevaluate scientific findings using cached
  physical metadata. This is intentionally simpler than a separate parameter-level
  dependency framework. An incomplete/unavailable inspection is not cached as a
  reusable successful baseline, so manual Sync can retry a transient failure.
- Raw channel/frame/colour facts are cached per acquisition fingerprint. ND2 frame
  summaries reuse the existing reader shape/series count rather than reopen the
  acquisition for every position; TIFF multi-series frame handling is preserved.

### Gate C handoff: internal publication

- Existing `RunProgress` accepts an optional completed-artifact callback; the
  workflow reporter reports finalized series/acquisition branches after a runner
  returns successfully. It does not interpret logs or run integrity per output.
- The existing process pipe carries `artifacts_changed` and `PipelineWorker`
  exposes the same signal for spawned and inline execution. CLI execution has no
  Qt dependency or callback requirement. GUI collects changes during processing.
- Final GUI reconciliation checks all cheap filesystem facts, including after
  cancellation/failure, to cover an output published before a completion message.
  Unchanged scientific findings still remain reusable.

### Gate D integration and review

- `InspectionController` reuses the public `FileTaskWorker` underlying the existing
  file-task dialog. It runs one inspection plus at most one pending request,
  batches bursts, rejects superseded/run-switch results, suspends while processing
  and joins workers on close. No old-path forwarding modules were introduced.
- Initial and explicit action checks retain the responsive Processing dialog.
  Ordinary draft edits, Sync and post-run refresh use background requests. Routine
  channel/phase/status controls consume cached headers and readiness; historical
  missing-intermediate status is also prepared off the GUI thread.
- Sync is directly beside Full Report, with identical font, style and dimensions.
  It reconciles the run without forcing unchanged scientific checks. There is no
  periodic full-run timer; a 100 ms timer merely batches pending notifications.
- Browser model additions/removals/renames/content updates provide safety hints;
  initial directory population and FIScH colour/badge-only signals are ignored.
  Shared inventory remains authoritative for unopened/hidden directories.
- Root review fixed scope loss between queued external hints and newer settings
  requests. Scope is accumulated independently; a full Sync dominates narrower
  requests. A persistent inspection-error state prevents a later selection/status
  redraw from displaying an earlier clean finding as newly verified.
- Conversion navigation waits for refreshed successful findings before advancing.
  Existing navigation tests now await background inspection completion. Four
  placeholder empty-TIFF fixtures were replaced with valid converted inputs;
  twelve workflow fixture failures were resolved by supplying the existing
  `StepSpec.workflow_config` contract, without weakening production guards.

### Evidence recorded before final regression

- 96 focused inventory/integrity/contracts tests passed in the primary integration
  run. Subagent handoffs included 82 integrity regressions, 6 inventory/discovery
  tests and 7 publication/progress/process-transport tests (overlapping groups).
- 58 conversion/import/status checks and 26 controller/initial/status checks passed.
  The actual spawned Stop/restart test passes; its prompt-stop timing measures the
  process shutdown separately from independent background inspection completion.
- Synthetic metadata-only benchmark, 120 disposable 8x8 experiments: initial
  0.474 s / 360 reader opens; unchanged 0.037 s / zero opens; one changed artifact
  0.324 s / one open; fresh full 0.362 s / 119 opens. Incremental findings matched
  full findings. These instrumented synthetic numbers are not a prediction of
  production runtime. Global structure/readiness work retains a fixed cost.
- Pylance tooling is unavailable. Environment-matched Pyright is used with the
  repository environment and test import paths. Final output is recorded below.
- All filesystem tests and benchmarks use disposable temporary experiments.
  Production DoseResponse files and its running pipeline were left untouched.


## Final integration result (2026-12-17)

- **379 core regressions passed** across inventory, incremental/full integrity,
  raw input checks, file management, rebuilding, exclusions, portability, step
  contracts, workflow execution, settings and legacy support.
- **130 main-window/controller/navigation/status tests passed** in one offscreen
  group, including queued hint retention, full Sync precedence, persistent failure
  feedback, conversion advance and unchanged scientific-cache reuse.
- **49 file-management/preview/spawned-process/stop tests passed** in a separate
  offscreen group. These GUI groups do not overlap: **179 GUI tests passed**.
- Final configured Pyright across implementation and new/changed inspection,
  navigation and process tests: **0 errors, 0 warnings**. Pylance tooling was not
  available. The previously existing optional-value diagnostics in the interactive
  workflow test file were verified identical before/after its fixture update;
  the changed fixture lines introduce no diagnostics.
- `git diff --check` passes. Native GUI groups emit the existing Torch
  `torch.jit.script_method` deprecation. Disposable Matplotlib config/cache lives
  under `/tmp` during process tests; no user configuration is overwritten.
- Remaining conservative scope: a changed relevant experiment reuses metadata
  facts but still recomposes shared structure/availability/master findings;
  settings changes reevaluate all scientific findings using cached file facts.
  No parameter-level dependency framework or persistent inspection state was added.
- Production DoseResponse was not reopened for benchmarking, changed, migrated,
  rerun or interrupted. Synthetic timings above validate avoided metadata reads,
  not processing/GPU acceleration or a production-scale speedup guarantee.
