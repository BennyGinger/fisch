# Tracking and Repair tracks

[Guide home](../README.md)

Related: [Overview](../tracking.md) · [File Viewer](../tools/tracking_viewer.md) · [Tracking editor](../tools/tracking_editor.md) · [Shared settings](common.md)

Open **Process → Tracking** to link segmented objects through time. Tracking
requires segmentation for each selected channel, either already saved or produced
by included Segmentation. A segmentation label is a per-frame object; a tracking
label links observations over time. Tracking requires at least two frames.

## Tracking settings

| Parameter | Meaning |
| --- | --- |
| Include in workflow | Include raw tracking as a producer or reuse its valid saved output. |
| Overwrite | Recompute raw tracks and the selected dependent work. |
| Channels to track | Select the segmented channels whose identities should be linked. |
| Trackastra options (advanced) | Linking mode, pretrained model and maximum linking distance. |

Tracking writes genuine unrepaired **`proc_masks_track.tif`**. One Tracking GPU
worker runs at a time, coordinated with Segmentation. Review suspicious identity
switches and gaps in File Viewer before extracting measurements.

## Independent optional Repair tracks

**Process → Repair tracks** is a separate step for stationary or nearly stationary
cells. Leave it disabled for migrating cells. Its IoU identity reconnection builds
a reference from consistently occupied pixels, rejects weak or ambiguous
observations, then reconstructs gaps with the existing mask-repair algorithm.

| Parameter | Meaning |
| --- | --- |
| Include in workflow | Use repaired tracks as the selected quantification source. |
| Overwrite | Rerun Repair from raw tracks, without rerunning Tracking. |
| Minimum mask consistency (0–1) | Observed-mask Dice consistency; also controls the equivalent IoU for identity matching and reconstruction, with a minimum IoU of 0.5. |
| Minimum appearances | Consistent observations needed to keep a track. |
| Extrapolate start / end | Extend repaired masks toward the recording endpoints. |
| Workers (advanced) | Up to five independent CPU repair processes, bounded by CPU allocation and an estimate of available RAM. |

Repair requires genuine raw tracking; independent segmentation labels cannot
substitute for it. It supports 2D time series (`TYX` per channel). It writes
**`proc_track_repaired.tif`**, preserving raw tracking. Repair-only runs can use
saved raw tracks with Tracking bypassed. Rejected shapes remain empty until
reconstruction; collision-clipped fragments do not count as complete cells.

Quantification uses repaired masks when Repair is included, otherwise raw tracks
when Tracking is included, otherwise included Segmentation. A missing selected
source produces an early error; an old file from a bypassed producer is not a
fallback. Changing Repair settings affects repaired masks and their dependent
measurements. Changing tracking inputs/settings affects both raw and repaired
results. Accepted edits retain their separate artifact identity.

## Older results and compacted experiments

Old `track.params.postprocess` settings load automatically into `repair_track` in
memory. Saving writes the independent section; loading alone changes no files.

A verified historical combined tracking-and-repair result remains usable even
when genuine raw tracks were never saved. **Intermediate missing - editable**
is an attention status, not a declaration that all results are outdated.
**Manage files → Rebuild…** reviews missing raw tracks together with any outdated
results. Accepted reconstruction keeps a restorable experiment backup and renames
the repaired final when necessary, preserving its pixels, original timestamps and
recorded history. Restoring raw tracks alone preserves valid repaired masks and
measurements. Rebuild Tracking before actually rerunning Repair. An
unverified historical output is never accepted as genuine raw input to Repair.

Compacted experiments are **analysis only**: compatible quantification/distance
analysis and viewing remain available. Rebuild before processing or editing masks.

In a mixed run, processing continues for editable experiments while compacted
experiments are protected from processing overwrite. Their compatible analysis
may still run; missing selected mask roles require rebuilding rather than falling
back to another mask type.
