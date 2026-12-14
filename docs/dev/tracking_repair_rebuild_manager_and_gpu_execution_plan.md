# Tracking repair, rebuild manager and resource execution plan

Status: **implemented; final verification recorded below**. Follow the gates in order and update this
record with evidence and limitations. Preserve all unrelated working-tree edits.
No real experiment may be migrated or rebuilt during implementation tests.

## Agreed contracts

- `track` writes unrepaired `proc_masks_track.tif`; independent `repair_track`
  writes `proc_track_repaired.tif`, with separate settings/model, enable/overwrite
  controls, step profile, provenance, completion and invalidation.
- Repair requires genuine raw tracking, never segmentation masks. Repair-only
  execution may reuse existing raw tracking. Selected consumers use repaired
  masks when Repair is included, otherwise raw tracking. Missing requested
  outputs do not silently fall back to another source.
- Old `track.params.postprocess` remains readable through in-memory translation
  before validation. An explicit new section wins. Preserve old artifact history;
  do not manufacture a separate historical Repair execution or missing raw input.
- A read-only legacy classifier interprets old combined outputs using recorded
  provenance/settings. Verified legacy final results remain reusable without
  rebuilding. Missing intermediates are orange attention, not whole-run version
  incompatibility. Unknown provenance is reported rather than guessed.
- Manage files backs up affected files/state, applies reviewed transformations,
  validates and rolls back on failure. Rename legacy repaired tracking to the new
  name before producing raw tracking at the old name. Actual rebuilt artifacts
  get genuine new revisions/timestamps; renaming preserves computation history.
- Compacted experiments are **analysis only**: compatible quantification/distance
  analysis and viewing are allowed. Processing/mask edits require explicit
  rebuild. Apply this per experiment and preserve other runnable experiments.
- Shared GUI/CLI dependency availability considers required execution, existing
  usable outputs and upstream outputs planned per active experiment/channel.
  Existing complete/legacy/compacted results may be reused without their missing
  intermediates. Recheck actual inputs at execution.
- Release GPU ownership after tracking backend work; schedule Repair on CPU,
  up to five resource-bounded workers. Later enable up to three persistent
  segmentation GPU processes, coordinated with tracking to prevent unintended
  mixed GPU execution. Confirmed GPU OOM reduces 3→2→1 for the remainder of the
  run. Keep valid successes, retry unfinished work, and do not downgrade on
  unrelated exceptions or unexplained worker death. GUI/CLI share runtime logic.

## Implementation gates

1. **Models, settings and profiles — validated.** Add the independent step/artifact,
   move postprocessing out of TrackSettings, translate old settings, and update
   templates/layouts and dependency ordering. Validate old/new/explicit settings,
   profiles, serialization and focused settings tests; run Pyright.
2. **Execution and consumers — validated.** Tracking emits raw masks; Repair owns
   the unchanged numerical algorithm and final publication. Route quantification,
   compartments, viewers/editing, compaction, reset, lineage and rebuild plans to
   the selected mask producer. Validate repair-only/disabled/overwrite behavior,
   downstream invalidation and numerical equivalence.
3. **Legacy artifacts and backed-up transformations — validated.** Add effective
   read-only classification without rewriting historical metadata. Expose missing
   intermediates and reviewed file-manager migration/rebuild actions with rollback.
   Validate repair-on/off/unknown old histories, attention status, preservation of
   revisions/timestamps and injected transformation failures using temporary data.
4. **Availability and compacted policy — validated.** Shared preflight checks per
   active experiment/channel and planned producer; GUI controls consume it. Keep
   compacted compatible analysis usable while gating processing/editing. Validate
   GUI/CLI parity, no segmentation fallback for Repair, future valid producers,
   complete-result reuse, mixed runs and runtime disappearance checks.
5. **Resource scheduling — validated with the hardware limitation below.** Independent CPU repair scheduling, bounded
   work and cancellation; persistent segmentation processes with exclusive GPU
   family scheduling and typed OOM recovery. Validate GPU release while repair
   runs, dependency readiness, 3→2→1 retries, retained completed work, cleanup,
   unrelated errors and process serialization. Use deterministic fake backends
   first, then isolated GPU validation where available.
6. **Documentation and final verification — validated.** Update user/developer
   guides, old settings examples and benchmark record. Run appropriate regression
   groups, Pyright for changed Python and diff checks. Record baseline failures
   separately; do not claim unrun platform/GPU tests.

## Evidence and progress

- Planning is based on the completed isolated benchmarks recorded in
  [GPU settings and benchmarks](gpu_settings_and_benchmarks.md): segmentation
  benefits from three independent model processes; tracking's dominant measured
  cost is CPU mask repair and improves through five full-task workers. This does
  not establish performance or memory safety on all GPUs or combined CPU workloads.
- Initial working tree already contains input-selection changes and scheduler
  heartbeat work. Those edits are preserved; they are not part of this migration.
- Gate 1: **48 settings/compatibility tests passed**. An offscreen main-window
  smoke check builds the independent Repair tab and controls. Focused Pyright
  reports **0 errors, 0 warnings**. Historical settings translation is pure and
  explicit new Repair settings take precedence. Shared pure compatibility lives
  in `fisch.legacy.tracking` to keep settings loading independent from integrity
  orchestration; artifact inspection will consume that API.

- Gate 2: raw publication and independent numerical Repair preserve the original
  mask bytes; failed Repair preserves an existing final. Selected analysis sources
  are strict and tracked variants keep the existing table object identity. Editing
  uses a separate artifact key rather than replacing raw tracking. Compaction,
  file previews, reset's managed names, lineage and rebuild profiles include Repair.
- Gate 3: synthetic legacy-on/off/unknown histories are classified from recorded
  parameters. Effective role interpretation writes nothing. Transaction tests
  verify byte-for-byte preservation, retained snapshots and rollback after an
  injected state-publication failure. Manage files offers both a backed-up role
  update and reviewed missing-raw reconstruction. Only reviewed Tracking targets
  are relocated during processing plans; analysis-only work leaves them alone.
- Gate 4: shared availability checks cover saved/planned inputs, selected tracking
  channels, legacy-final reuse and strict raw-only Repair. Saved mask channels
  remain selectable with Segmentation bypassed. GUI tests cover orange missing
  intermediates and compacted analysis-only status without hiding a real block.
  A real synthetic quantification run reads compacted masks, publishes measurements
  and retains the compacted flag. Mask edits remain blocked until explicit rebuild.
- Gate 5: deterministic tests cover typed wrapped CUDA OOM, simultaneous OOM
  drainage, 3→2→1 recovery, successful peer retention, unrelated-error propagation,
  exclusive GPU families and GPU progress while CPU Repair remains active. Actual
  spawned processes serialize state/profile and perform numerical Repair with
  durable publication. Native CPU threads are bounded inside scientific workers;
  host RAM/source-volume estimates can lower process admission before execution.
  Batch, conveyor and bounded interactive computation use the same coordinator.
- Implementation placement: the shared GPU/CPU owner lives in
  `workflows/runtime/resources`, rather than a GPU-only directory. Header facts are
  cached by filesystem revision without pixel reads. Historical metadata stays
  unchanged; only actual numerical executions create new producing-step events.
- Final regression groups: **259 core/settings/workflow/file-management tests**,
  **55 GUI status/settings/launcher tests**, **68 window/range/source-choice tests**,
  and **51 analysis/legacy-settings tests**. Later focused checks after resource
  refactoring are recorded with the final verification. Tests use synthetic/temp
  data; no real experiment has been renamed, rebuilt or overwritten.
- Pylance tooling is unavailable in this session. Project-environment Pyright is
  used instead for changed implementation and focused tests, including GUI tests.
  `git diff --check` passes. Torch emits existing deprecation warnings during GUI
  model discovery; these are not test failures.
- Hardware/platform limit: this implementation was not newly benchmarked against
  a live CUDA device, forced hardware OOM or a native Windows desktop. Recovery
  behavior is validated with deterministic typed failures; actual process and
  scientific-publication checks run on CPU. The earlier real-GPU benchmarks remain
  the performance evidence. RAM admission is conservative estimation, not a proof
  that every experiment will fit with one worker. Existing GUI process-tree stop
  logic covers spawned descendants; new real-GPU cancellation was not exercised.

- Final verification completed: **463 focused tests passed** across the groups
  above plus **17 file-preview/manager checks** and **13 real process/stop checks**.
  The preview fixture initially crashed at native Qt teardown after its assertions
  passed; explicitly disposing its preview widget through deferred deletion fixes
  its lifetime, and the complete 17-test group now exits successfully. Pyright
  reports **0 errors, 0 warnings** for the changed implementation and focused tests;
  the final diff check is clean.
- Additional execution boundaries verified: shutdown prevents an in-flight OOM
  from restarting a process pool; direct batch execution owns its coordinator and
  uses picklable callables. Mixed runs bind a temporary analysis-only scope for
  compacted peers, so global processing overwrite applies to editable experiments
  without modifying compacted ones. All-compacted processing still requires an
  explicit rebuild, and analysis preserves the durable compacted flag.


## Continuation: unified rebuild manager (2026-12-04)

Status: **implemented and validated**. Earlier tracking/repair and resource results above
remain the baseline. Preserve existing dirty work and all real experiment data.

### Agreed domain boundaries and API

- Integrity remains read-only. Reuse its consistency, completion and input
  availability checks; expose missing-intermediate/editability findings through
  the existing report instead of introducing a duplicate checker.
- `fisch.rebuild.api` owns rebuild plans, pre-run response choices and coordination.
  Workflow definitions supply dependency order; existing workflow engines execute
  numerical work. There is no separate numerical rebuild executor.
- File management continues to own backups, legacy file transformations,
  transactional publication and rollback. Legacy classification remains in
  `fisch.legacy`; the rebuild manager selects its reviewed use.
- Consistency and editing availability are independent: a verified final with a
  missing intermediate remains scientifically usable; outdated artifacts can have
  all reconstruction inputs. Compacted compatible analysis remains available.
- One generic GUI Rebuild action combines missing intermediates, outdated results,
  prerequisites and master-table updates into one deduplicated per-experiment plan.
  Restoring raw tracking alone preserves a valid repaired final and measurements.
  An upstream stale input rebuilds actual affected downstream work in order.
- Widen Manage files and size its action column from button hints. Screen limits
  must not silently clip buttons; remove the tracking-specific action section.

### Refactor gates

1. **Report integration — validated.** Expose existing availability and legacy raw
   intermediate findings in integrity reports. Test consistency/availability
   independence and omitted/unavailable inspection semantics.
2. **Domain extraction — validated.** Move rebuild planning, response preview and
   coordination from workflows into `rebuild/`, split by responsibility, and
   expose a clear API. Migrate production callers and tests directly; remove old
   forwarding imports. Keep file operations and numerical engines
   in their established domains. Validate import boundaries and existing behavior.
3. **Combined rebuild planning — validated.** Consume one integrity inspection,
   combine stale scopes and missing-intermediate scopes, expand prerequisites and
   affected outputs once, and include master-only work. Preserve valid historical
   finals when only their intermediate is missing. Validate combined cases,
   mixed runs, no duplicate work, backed-up preparation and post-run checks.
4. **Shared entry points and GUI — validated.** Route pre-run choices and Manage
   files through the rebuild API. Provide one generic Rebuild action and one
   reviewed plan. Widen the dialog and prevent button clipping. Validate GUI
   actions/layout and pipeline integration without touching real experiments.
5. **Documentation and final checks — validated.** Update architecture/user guides,
   references and this record. Run focused regressions, environment-matched
   Pyright and diff checks; record limitations precisely.

### Continuation implementation and evidence

- **Gate 1:** `RunIntegrityReport.availability` exposes the existing input checks
  and verified legacy missing-intermediate findings. Omitted checks stay `None`;
  expected inspection failures retain their reason. The consistency report remains
  independently valid when genuine raw tracking alone is missing.
- **Gate 2:** `rebuild/api.py` is the production entry point. `models.py` owns
  `RebuildPlan`; `planning.py` builds scope; `decisions.py`, `preview.py` and
  `review.py` own pre-run responses; `manager.py` coordinates existing operations.
  Old workflow forwarding modules were subsequently removed during legacy
  consolidation; callers and tests use the rebuild API directly. Numerical runners and
  transactional file operations remain in their existing domains.
- **Gate 3:** synthetic real-file tests verify one ordered combined scope for
  stale background subtraction, registration, missing segmentation/raw tracking,
  repair and extraction. Master-only rebuilds never start numerical processing.
  Restoring raw tracking preserves valid historical repaired-mask and measurement
  bytes. Old input references follow their recorded revision even when a new raw
  file occupies the former filename; embedded history is never rewritten.
- **Gate 4:** Manage files has one **Rebuild…** review and a wider initial window
  (1180 pixels, bounded by the screen). Controls size from their button hints;
  overflow scrolls on smaller displays. An offscreen layout/action test verifies
  visible buttons and that declining the review changes no experiment files.
  Accepted pre-run reconstruction performs the same backed-up legacy preparation
  under the existing writer lock. Internal preparation explicitly opts into
  same-thread lock reuse; ordinary inspection still rejects active writers.
- **Regression evidence:** 326 core workflow/settings/integrity/file-management
  tests passed; 36 management/preview/portable GUI tests passed. A separate group
  of 18 compartment-export, spawned-worker and stop/quit tests passed, including
  actual process cancellation and restart. These groups overlap on compartment
  exports and are not an additive total. Local mocked numerical runners explicitly
  use threads in the export test; production execution settings are unchanged.
- **Static checks:** environment-matched Pyright reports zero errors/warnings
  across the rebuild domain, affected integrity/file-management code, pipeline,
  GUI/CLI callers and new tests. Pylance tooling is unavailable in this session.
  Final checks and remaining toolchain deprecations are recorded below.

No production experiment or GPU workload was used for these validations. Qt
layout checks are offscreen; desktop appearance still benefits from visual review.
Torch emits its existing `torch.jit.script_method` deprecation warning in GUI
preview tests. Deferred common-prefix rebuilding remains a separate proposal.

Final report/API regression: **23 passed**, including omitted-versus-unavailable
availability checks. Final expanded Pyright check also includes changed existing
GUI/exclusion/export tests: **0 errors, 0 warnings**. `git diff --check` passes.

### Primary rebuild API

Callers import `fisch.rebuild.api`:

- `inspect_rebuild(root, config=None, *, states=None)` returns the existing
  `RunIntegrityReport`, reusing a supplied inventory.
- `plan_rebuild(root, *, inspection=None, config=None)` returns a reviewed
  `RebuildPlan` or `None`. A supplied inspection is consumed without repeating it.
- `apply(plan, run)` coordinates the accepted plan, using existing file-management
  operations and the normal pipeline callback for numerical processing.
- `execution_config(config, plan)` derives scoped execution settings without
  changing the saved draft; `prepare_run(root, states, config)` performs accepted
  legacy preparation for the ordinary pre-run path.
- `inspect_preflight` and `apply_pre_run_decision` share pre-run review decisions
  with GUI and CLI. Full-rebuild and compatibility entry points remain available
  without creating another implementation of their rules.

Legacy consolidation now owns `plan_migration()` and historical-data interpretation.
See [the follow-up record](legacy_domain_consolidation_plan.md).
