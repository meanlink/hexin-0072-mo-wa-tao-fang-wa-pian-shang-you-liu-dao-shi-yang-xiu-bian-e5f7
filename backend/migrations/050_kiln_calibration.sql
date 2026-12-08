-- 窑批（窑批号）：开窑后先送本窑对照片（TILE-K7，标定端差 0.30 mm），
-- 再送同窑六片试样；对照片与试样走同一条开槽送评路径，共用同一个窑批号。
CREATE TABLE kiln_batches (
    batch_no text PRIMARY KEY,
    reference_trial_id bigint REFERENCES trim_trials(id),
    calibration_gap_mm double precision NOT NULL DEFAULT 0.30
        CHECK (calibration_gap_mm BETWEEN 0.05 AND 5),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- 每条开槽试样（含对照片自身）都可登记所属窑批
ALTER TABLE trim_trials ADD COLUMN kiln_batch_no text REFERENCES kiln_batches(batch_no);
CREATE INDEX trim_trials_kiln_batch_idx
    ON trim_trials(kiln_batch_no) WHERE kiln_batch_no IS NOT NULL;

-- 同一窑同槽位可有六片试样（外加对照片）同时在评：旧的“每槽位仅一条活动 trial”
-- 唯一索引与窑批多片送评冲突，予以移除；trial 主键与状态机仍保证每条记录独立。
DROP INDEX IF EXISTS active_channel_trial;
CREATE INDEX trim_trials_tile_channel_idx ON trim_trials(tile_code, channel);

-- 对照片槽位的标定端差：TILE-K7 一号槽为 0.30 mm
ALTER TABLE glaze_channels ADD COLUMN calibration_gap_mm double precision
    CHECK (calibration_gap_mm IS NULL OR calibration_gap_mm BETWEEN 0.05 AND 5);
UPDATE glaze_channels SET calibration_gap_mm = 0.30
    WHERE tile_code = 'TILE-K7' AND channel = 1 AND calibration_gap_mm IS NULL;

-- 判分快照：本次结论实际使用的窑批对照片、原始端差与标定修正、校准后的实际端差。
-- 结论随判分落库即固定；晚到的对照片记录只写它自己的判分行，不会改写这里，
-- 也不会改动已下的修边单（trimming_notes 仍只引用原 revision 的判分）。
ALTER TABLE flow_predictions ADD COLUMN kiln_batch_no text;
ALTER TABLE flow_predictions ADD COLUMN reference_trial_id bigint;
ALTER TABLE flow_predictions ADD COLUMN reference_raw_gap_mm double precision;
ALTER TABLE flow_predictions ADD COLUMN calibration_offset_mm double precision;
ALTER TABLE flow_predictions ADD COLUMN actual_gap_mm double precision;
ALTER TABLE flow_predictions ADD COLUMN calibration_state text
    CHECK (calibration_state IS NULL
           OR calibration_state IN ('reference', 'calibrated', 'uncalibrated'));
