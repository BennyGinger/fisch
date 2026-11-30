# File-management domain restructuring

Status: implementation complete, 2026-11-30; retained here for owner review.
No changes have been committed. Existing integrity work and other uncommitted
changes have been preserved.

## Agreed boundary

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
