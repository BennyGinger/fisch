# File-management domain restructuring

Status: initial extraction complete, 2026-11-30; file-operation planning
consolidated into file management on 2026-12-04. Retained for owner review.
No changes have been committed. Existing integrity work and other uncommitted
changes have been preserved.

## Current boundary (2026-12-04)

File management now owns **both planning and application of file operations**.
Its API includes `plan_update`, `plan_portable_update`, `can_compact`,
`plan_compaction`, `compact_run`, `plan_reset` and `reset_run`, alongside the
existing application, history and safety operations. The implementations are
joined with their existing operation modules rather than duplicated or split
into another package hierarchy.

`workflows/planning` retains pipeline-specific scope/guard/budget operations.
`fisch.rebuild` retains numerical reconstruction planning and coordination;
`fisch.legacy` retains historical interpretation and adoption review, calling the
file-management API for the shared relocation plan. Data and step-contract
extraction is deferred to a separate review.

The original boundary and validation below describe the initial extraction and
are superseded where they assign file-operation planning to workflows.

## Original agreed boundary

**All plan construction and maintenance orchestration lives in
`fisch.workflows.planning/` for now.** `fisch.file_management/` applies explicit
file transformations and owns their execution safeguards. Further separation of
planning from orchestration can follow after these responsibilities are clearer.

| Owner | Responsibility |
| --- | --- |
| Integrity | Read-only structure, inputs, artifacts, completion and space findings. |
| Workflow planning | File-operation plans, eligibility, numerical scope, response settings, previews and processing budgets. |
| Workflow orchestration, inside planning for now | Inspection, review callbacks, preservation, processing invocation, verification and completion/failure sequencing. |
| File management | Execute reviewed migration, moves, metadata/table transformations, compaction, reset, backup, restore, deletion and cleanup; enforce locks, fingerprints, space, atomic publication and rollback at the existing operation boundaries. |
| Shared support | Existing settings, experiment-state persistence, artifact contracts/provenance and naming rules remain single-owned. |
| GUI/CLI | Present plans/findings and collect decisions through the domain APIs. |

No new manager class, universal action dispatcher, duplicated transformation rules
or hierarchy of microdomains was introduced. Related functions remain grouped in
modules. File-operation plan types belong to file management as executor input
contracts; `ProcessingPlan` belongs to workflow planning.

The completed [integrity record](Done/integrity_restructure_plan.md) and updated
[architecture guide](Guides/workflow_architecture.md) provide surrounding context.

## Entry points and module ownership

Cross-domain callers use `fisch.file_management.api` for file actions and
`fisch.workflows.planning.api` for maintenance planning and orchestration.

| Workflow planning API | File-management API |
| --- | --- |
| `plan_migration`, `plan_update`, `plan_portable_update` | `migrate`, `update`, `apply_portable_update` |
| `can_compact`, `plan_compaction`, `compact_run` | `apply_compaction` |
| `plan_reset`, `reset_run` | `apply_reset` |
| `plan_downstream_update`, `plan_full_rebuild`, `plan_required_rebuild`, `update_downstream`, `execute_plan` | `rebuild_backup_size`, `retain_rebuild_backups`, `preserve_replaced_results`, `finalize_rebuild` |
| `execution_config`, `upgrade_execution_config`, `finish_upgrade` | `mark_upgrade_pending`, `publish_settings`, `protect_files` |
| `geometry_reviews`, `rebuild_analysis_tables`, `full_rebuild_scope`, `full_rebuild_folders`, `replacement_states` | `accept_reviewed_geometry` |
| — | `snapshots`, `restore_history`, `delete_history`, file plan and snapshot types |

`workflows/planning/{relocation,naming,compaction,reset,rebuild}.py` group the plan
builders and related sequences. `planning/api.py` adds the existing compatibility
guards to the public maintenance planning operations.

`file_management/{relocation,migration,naming,compaction,reset,rebuild}.py` group
the corresponding transformations. `models.py` owns `PortablePlan`,
`CompactionSelection`, `CompactionPlan` and `ResetPlan`. `history.py` owns
`Snapshot` and its inventory/restore/delete operations. `snapshots.py`,
`run_history.py` and `transactions.py` retain their existing backup and rollback
implementations. The old `workflows/file_management/` package is removed, with no
compatibility adapters.

### Shared support and safety decisions

- `run_config()` now lives in `settings/loader.py`. Its saved-settings and
  inferred-completed-steps fallback behaviour is unchanged.
- Compatibility/source and free-space guards have one implementation in
  `file_management/guards.py`. The main file API exports them; existing lightweight
  workflow package exports are retained for processing callers. This narrow
  guard module can load without importing maintenance operations or the numerical
  registry. `require_workflow_steps` and processing-output budgeting remain in
  workflow planning.
- File planners reuse file-management space checks and migration-state
  transformation through its API. Executors still recheck the existing preview
  fingerprints and space budgets at publication; there is no second copy of
  these rules.
- History enumeration remains with file management as an inventory of its own
  retained snapshots. Restore/delete receive the explicitly selected snapshots;
  no additional restore-plan framework was needed.
- `preserve_replaced_results` now receives the selected experiment states rather
  than an entire integrity report. The workflow supplies the same states as before.
- Rebuild orchestration selects retained paths and enabled steps. File management
  publishes states/settings and retires superseded files. `finalize_rebuild()`
  keeps that transaction open while the workflow validates dependencies, so
  verification failure still rolls back state, settings and cleanup.
- `protect_files()` similarly retains rollback around coordinated master-table
  publication. These helpers are called under the workflow's existing writer
  guard. Reset likewise holds its guard across planning and application, preserving
  its original validation/removal order and partial-failure guidance.
- Numerical rebuilds and master aggregation reuse their existing task
  implementations. Migration/location updates preserve their existing table
  transformations; they never launch per-experiment numerical processing.
- Shared artifacts/experiments modules remain where they are. This extraction
  does not assign them wholesale to either integrity or file management.

## Stages and progress

### Phase 1 — Inventory and baseline

- [x] Map pipeline, GUI, CLI, preview, history, processing-plan and safety callers.
- [x] Apply the reviewed all-planning-in-workflows boundary.
- [x] Resolve shared configuration, contracts and guard ownership.
- [x] Save a temporary pre-refactor checkout and run focused baseline checks.

Baseline: **76 passed** across file management, compaction, reset, portable
experiments, migration, space and compartment export tests.

### Phase 2 — Separate planning and sequencing

- [x] Move file-operation plan builders, eligibility and naming plans to planning.
- [x] Move numerical plans, replacement selection, scope/settings and verification.
- [x] Move compaction review/rebuild/confirmation, reset and upgrade sequencing.
- [x] Separate transactional rebuild publication from workflow output selection.
- [x] Preserve distinct geometry acceptance and master-only aggregation actions.

### Phase 3 — Extract the domain and update callers

- [x] Move file executors and shared plan contracts to `fisch.file_management`.
- [x] Expose the two public APIs and update application imports.
- [x] Update tests, monkeypatch targets and processing-worker plan imports.
- [x] Remove the old package without copied implementations or adapters.

### Phase 4 — Dependency review and validation

- [x] Check the executor package has no imports of workflow planning, GUI or
  numerical runner registration.
- [x] Verify rollback, stale previews, cancellation, backup/restore, migration,
  compaction, reset, scope and pipeline integration using temporary test data.
- [x] Add a focused successful/failed-verification regression for transactional
  rebuild publication, including exact restoration of settings and state bytes.
- [x] Check source diagnostics and compare import-only test diagnostics to baseline.
- [x] Update the architecture guide, developer index and this record.

## Validation and encountered issues

- The original focused **76 tests pass after extraction**.
- Broad suite excluding `tests/gui`: **743 passed, 1 deselected**. The deselection
  is the previously documented Windows-only updater mock on Linux:
  `tests/startup/test_updater.py::test_legacy_hidden_configs_are_made_visible`.
- GUI backup actions, previews, guidance/status, management inspection, run results
  and process isolation: **55 passed, 1 deselected**. The excluded preview test
  expects a raw-to-channel-registration edge that already fails with the current
  workflow order. Reproduced against the saved pre-refactor source/test checkout,
  with its own import paths and caches cleared.
- GUI reset: **5 passed**. Focused portable-file management: **13 passed,
  5 deselected**; the migration modal group was excluded using the existing
  integrity validation limits, rather than changing user interaction during this
  refactor.
- Scoped Pyright on every changed application module and the new regression test:
  **0 errors, 0 warnings**. Existing edited tests had **179 diagnostics before and
  after**, with no new diagnostic messages; they are import-only changes outside
  the newly typed regression test. Pylance is unavailable in this environment.
- Initial collection exposed stale guard imports and the old mixed facade's
  dependencies. Resolved by keeping the lightweight workflow package surface and
  placing maintenance operations in `workflows.planning.api`; no pervasive lazy
  imports or numerical registry duplication was added.
- Two GUI mocks still patched planning operations on the file API; their targets
  now follow the public planning API. A type annotation on the former mixed API
  was updated to the new `ProcessingPlan` owner.

- Additional isolated GUI groups: artifact decisions/compaction worker **9 passed**;
  conversion/navigation **21 passed**; tracking launcher **2 passed, 1 deselected**.
  Together the selected GUI groups have **105 passing tests**.
- `test_gui_cannot_restore_hidden_editing_as_a_pipeline_step` also fails unchanged
  in the saved pre-refactor checkout: its `_save_settings` mock does not accept
  `refresh_inventory`. It was left unchanged. A combined GUI invocation stalled
  after this failure; isolated artifact and navigation groups completed normally.
- `git diff --check` passes. The executor package has no imports of planning,
  GUI or `definitions.registry`, and no application/test imports reference the
  removed `workflows.file_management` package.

No live processing data was used. No unresolved architecture question blocks this
extraction; owner review can focus on the two APIs and the boundary above.

## File-operation planning move — 2026-12-04

- Merged the five workflow file-action modules into the existing file-management
  operations/API; removed the old module paths without compatibility shims.
- Updated source callers, tests and GUI patch targets to the public file API.
  Legacy migration no longer imports the workflow relocation planner.
- Preserved planner/apply bodies, lock scopes, stale-preview guards, space budgets,
  ignored-file protection, backup/rollback and optional rebuild callbacks.
- Baseline focused tests: **105 passed**. The same group after the move:
  **105 passed** (compaction, reset, portability, migration, location/space,
  rebuild manager, input selection and legacy).
- Fresh file-management/legacy/rebuild/pipeline imports pass. Initial import
  rewriting also altered two processing-space module paths; these were corrected
  before rerunning the successful focused group.
- Changed-source Pyright: **0 errors, 0 warnings**. Pylance tooling is unavailable.
  GUI checks, test diagnostic comparison and final checks follow below.

- Test diagnostic comparison: edited existing tests retain the same **151 baseline
  diagnostics**, with no new messages. They are import/patch-target edits; no
  existing diagnostic was suppressed. Changed source diagnostics remain clean.
- GUI: management/portable/rebuild/reset/status **40 passed**; file previews
  **14 passed**; guidance **11 passed, 1 baseline deselected**. The baseline wording
  assertion still expects “Rebuild analysis” while the current GUI says “Rebuild”;
  the saved pre-refactor checkout reproduces the failure.
- Artifact decision/result checks: **12 passed, 4 deselected** in a bounded group.
  The legacy decision test expects a `Rebuild…` button while the current GUI has
  `Rebuild results…`, so its Qt timer leaves the dialog open. The saved baseline
  reproduces that timeout. The remaining result checks are run separately below.
- Comparing the moved planner/coordinator ASTs confirms their bodies are unchanged
  apart from internal helper references and the deferred review import. Shared
  artifacts, definitions, experiments and metadata match the saved snapshot.

### Final verification of this slice

- **79 distinct GUI tests passed** across portable/manager/rebuild/reset/status,
  file previews, guidance, current artifact decisions/compaction publication and
  result dialogs. One guidance wording assertion is baseline-failing; the two
  historical-decision timer cases retain their baseline button-label mismatch.
  The full result module and current decision cases pass when run separately.
- Broader suite outside `tests/gui`: **788 passed, 14 failed, 1 deselected**.
  All 14 failed cases reproduce against the saved pre-move checkout with its own
  source/test import paths. Twelve use empty TIFF fixtures rejected by current
  inspection; one expects the older mask-producer error wording; one real-model
  test cannot write `/home/ben/.cellpose/run.log` in this environment. No new
  broad-suite failure was found. The deselection is the previously documented
  Linux/Windows updater mock case.
- Final changed-source Pyright: **0 errors, 0 warnings**. Edited tests add no
  diagnostics compared with the saved baseline. Fresh imports, moved-function
  comparison, updated documentation links and `git diff --check` pass.
- Remaining follow-up: shared artifacts/experiments/metadata and step contracts,
  plus the shared lock's owner. None of those responsibilities was moved here.
  Existing dirty work is preserved and this slice is not committed.
