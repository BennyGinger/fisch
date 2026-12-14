"""Current on-disk vocabulary, independent of historical compatibility."""

RUN_METADATA = '.pipeline'
ACQUISITION_METADATA = '.acquisition'
SETTINGS = 'settings.toml'
PREFIX = 'proc_'
PARQUET_ARTIFACT = b'pipeline_artifact'
PARQUET_MEMBERSHIP = b'pipeline_active_experiments'

CURRENT_IMAGES = ('proc_array.tif', 'proc_array_raw.tif', 'proc_array_reg_channel.tif',
                  'proc_array_reg.tif', 'proc_array_bgsub.tif')
CURRENT_MASKS = ('proc_masks_seg.tif', 'proc_masks_track.tif', 'proc_masks.tif',
                 'proc_track_edited.tif', 'proc_track_edited_filtered.tif', 'proc_track_repaired.tif')
CURRENT_TABLES = ('proc_quantification.parquet', 'proc_distance_profile.parquet')
REFERENCE = 'proc_ref_{label}.tif'
ROI = 'proc_roi_{label}.tif'
OVERLAY = 'proc_track_overlay'

HISTORY_DIRECTORIES = {'backup', 'legacy', 'settings_history'}
