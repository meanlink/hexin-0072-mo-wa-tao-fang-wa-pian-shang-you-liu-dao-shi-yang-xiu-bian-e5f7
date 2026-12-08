from domain import kiln
from domain.trials import find


def _report_view(row):
    """判分行对外视图：在原始列之外补上语义别名，方便查样核对实际端差。"""
    view = dict(row)
    actual = row["actual_gap_mm"] if row["actual_gap_mm"] is not None else row["measured_gap"]
    view["actual_gap"] = actual
    view["actual_gap_mm"] = actual
    view["calibrated_gap_mm"] = actual
    view["corrected_gap_mm"] = actual
    if row["calibration_offset_mm"] is not None:
        view["offset_mm"] = row["calibration_offset_mm"]
        view["calibration_offset"] = row["calibration_offset_mm"]
    if row["reference_raw_gap_mm"] is not None:
        view["reference_measured_gap"] = row["reference_raw_gap_mm"]
        view["reference_raw_gap"] = row["reference_raw_gap_mm"]
    return view


def _reference_view(conn, calibration):
    if calibration is None:
        return None
    ref_id = calibration["reference_trial_id"]
    trial = conn.execute("SELECT * FROM trim_trials WHERE id=%s", (ref_id,)).fetchone()
    scans = conn.execute(
        "SELECT * FROM flow_scans WHERE trial_id=%s ORDER BY revision,endpoint", (ref_id,),
    ).fetchall()
    prediction = calibration["reference_prediction"]
    return {
        "trial": dict(trial) if trial is not None else None,
        "trial_id": ref_id,
        "reference_trial_id": ref_id,
        "tile_code": calibration["reference_tile_code"],
        "reference_tile_code": calibration["reference_tile_code"],
        "channel": calibration["reference_channel"],
        "scans": [dict(s) for s in scans],
        "raw_readings": {s["endpoint"]: s["points_mm"] for s in scans},
        "report": _report_view(prediction) if prediction is not None else None,
        "nominal_gap_mm": calibration["nominal_gap_mm"],
        "calibration_gap_mm": calibration["nominal_gap_mm"],
        "reference_raw_gap_mm": calibration["reference_raw_gap_mm"],
        "calibration_offset_mm": calibration["calibration_offset_mm"],
        "actual_gap_mm": calibration["nominal_gap_mm"],
    }


def trace(conn, key):
    trial = find(conn, key)
    scans = conn.execute("SELECT * FROM flow_scans WHERE trial_id=%s ORDER BY revision,endpoint", (key,)).fetchall()
    reports = [
        _report_view(row)
        for row in conn.execute(
            "SELECT * FROM flow_predictions WHERE trial_id=%s ORDER BY revision", (key,),
        ).fetchall()
    ]
    tags = conn.execute("SELECT * FROM trimming_notes WHERE trial_id=%s ORDER BY original_revision", (key,)).fetchall()

    batch_view = None
    calibration_view = None
    reference_view = None
    if trial["kiln_batch_no"]:
        batch = kiln.get_batch(conn, trial["kiln_batch_no"])
        batch_view = dict(batch)
        batch_view["kiln_batch_no"] = batch["batch_no"]
        calibration = kiln.reference_calibration(conn, batch)
        reference_view = _reference_view(conn, calibration)
        latest = reports[-1] if reports else None
        if latest is not None and latest.get("calibration_state") in ("calibrated", "reference"):
            calibration_view = {
                "kiln_batch_no": trial["kiln_batch_no"],
                "batch_no": trial["kiln_batch_no"],
                "calibration_state": latest.get("calibration_state"),
                "reference_trial_id": latest.get("reference_trial_id"),
                "reference_raw_gap_mm": latest.get("reference_raw_gap_mm"),
                "calibration_offset_mm": latest.get("calibration_offset_mm"),
                "nominal_gap_mm": (
                    reference_view["nominal_gap_mm"] if reference_view else kiln.REFERENCE_CALIBRATION_GAP_MM
                ),
                "actual_gap_mm": latest.get("actual_gap_mm"),
                "actual_gap": latest.get("actual_gap_mm"),
                "used_reference": reference_view,
            }

    return {
        "trial": dict(trial),
        "scans": [dict(s) for s in scans],
        "reports": reports,
        "notes": [dict(n) for n in tags],
        # 查样核对：窑批、用过的对照片（含原始近远读数）、标定参数与实际端差
        "kiln_batch": batch_view,
        "batch": batch_view,
        "calibration": calibration_view,
        "reference": reference_view,
        "actual_gap_mm": reports[-1].get("actual_gap_mm") if reports else None,
    }
