# Legacy recognition and translation domain

Status: implemented; final verification recorded below. Preserve existing dirty work and real data.

## Boundaries

`fisch.legacy.api` recognises supported historical application representations and
returns translated copies in memory. Loading never writes files. Existing settings
models validate current representations; integrity evaluates consistency and input
availability; rebuild coordinates reviewed reconstruction; file management retains
backups, transactions and publication. Unknown inputs are never guessed to be legacy.

Scope is the formats already supported: FITS naming/portable containers, pre-4
final-image checkpoints, historical settings/state/provenance and tracking roles.
No importer for arbitrary ImageAnalysis_pipeline layouts is introduced. ScopeIO's
format readers, startup upgrade compatibility and disposable component caches keep
their current ownership. Generic header caching moves out of legacy.

## Stages

1. Extract lightweight naming and settings translation, define the public API;
   preserve TOML comments, original documents and established precedence. Validated.
2. Consolidate historical state/channel/producer/table metadata interpretation and
   pure migration transformations. Route existing callers through the API. Validated.
3. Keep file operations and consistency decisions with existing owners, move the
   generic header reader to shared artifact support, verify import boundaries. Validated.
4. Add focused copy/recognition regressions; run historical migration, settings,
   integrity, rebuild and GUI checks plus Pyright. Update guides and record results.
   Validated.

## Public API and ownership

All cross-domain callers use `fisch.legacy.api`:

| Responsibility | Entry points |
| --- | --- |
| Recognise supported names and layouts | `is_legacy_name`, `canonical_name`, `canonical_path`, `read_names`, `metadata_directory`, `legacy_paths`, branch discovery helpers |
| Translate settings into a copy | `translate_settings`, `translate_registration_params` |
| Translate state and channel representations into copies | `translate_state`, `translate_channel_metadata` |
| Interpret recorded provenance | `tracking_output_role`, `same_producer`, `recorded_step_parameters`, `historical_repair_settings` |
| Read/translate table field aliases | `parquet_field`, `translate_parquet_fields` |
| Interpret historical mask roles | `effective_tracking_state`, `legacy_final_without_raw` |
| Review explicit adoption and prepare payloads | `plan_migration`, `prepare_migration_state`, `migrate_payload`, `accepted_inputs` |

`plan_migration` belongs here because it plans adoption of historical formats. It
reuses the portable-relocation planner through `fisch.file_management.api`; file management applies the
accepted `PortablePlan`. The API does not write or start numerical work. Migration
payload preparation is explicit: ordinary recognition does not adopt metadata or
invent historical computations. Integrity retains current-format compatibility,
settings comparison and master freshness decisions. Settings models validate the
translated current schema. Existing precedence and ambiguous-role behaviour are
preserved, including contradictory registration evidence in recorded metadata.

Implementation modules: `naming.py`, `settings.py`, `state.py`, `metadata.py`,
`tracking.py`, `artifacts.py` and `migration.py`. The public API lazily loads the
state/migration helpers to keep recognition independent of numerical registration.
Current names remain in `environment/naming.py`. Cached header facts now belong
to `run_data/headers.py`.

## Removed forwarding imports

No old-path forwarding files are retained for these moved responsibilities. The moved
`file_management/migration.py` and `legacy/headers.py` are removed. Rebuild callers
and tests now import `fisch.rebuild.api` directly; `workflows/planning/rebuild.py`,
`decisions.py`, `preview.py` and `report.py` are removed, along with their rebuild
exports from workflow planning. The old `ProcessingPlan`, `plan_required_rebuild`
and `update_downstream` API aliases are removed; callers use `RebuildPlan`,
`plan_rebuild` and `apply`. Settings and producer translations likewise have no
old-path forwarding exports. Package `__init__.py` does not duplicate the legacy API.

## Validation so far

- 77 initial settings/translation/migration regressions passed.
- 397 broader legacy, workflow, settings, input-selection, label, integrity,
  file-management, compaction, rebuild and portability regressions passed before
  the final `plan_migration` ownership move; migration checks are repeated below.
- Environment-matched Pyright: zero errors/warnings across affected source domains
  and new legacy tests. Pylance tooling is unavailable in this session.
- All filesystem tests use temporary synthetic experiments; real data is untouched.

## Final validation

- **397 core tests passed** after moving migration planning into the legacy API.
- **58 migration/storage/preview tests passed** in a focused ownership check;
  these overlap with the core/GUI groups and are not an additive total.
- GUI validation uses separate offscreen groups to avoid native teardown coupling:
  management/preview/portable/status (52 passed), tracking-editor/lineage/outcome
  (22 passed), and actual spawned-worker/stop/quit (13 passed). Navigation/browser
  fixtures were updated for the existing Repair wording, explicit Rebuild review,
  and the rule that an absent master is a future output rather than a stale file.
- Pylance tools are unavailable. Environment-matched Pyright reports **zero errors
  and warnings in the affected code and new/updated navigation tests**. A broader
  whole-source scan found an unrelated existing Qt override signature diagnostic
  in unchanged `gui/help/guide.py:24`; that file was left untouched.
- The GUI groups emit the existing Torch `torch.jit.script_method` deprecation.
  Offscreen checks do not replace a desktop appearance review. All data writes in
  validation are restricted to synthetic temporary experiments.

Final navigation/browser group: **25 passed**. Across the four separate GUI groups,
**112 tests passed**. Final affected-code Pyright and `git diff --check` pass.
