from core.errors import DomainError
from domain import kiln, manifold, tiles, trials


def _stored_result(conn, entry, row):
    """重试/重复作业重放已落库判分：不新增结论、不改状态。"""
    coords = [float(row["embedding_x"]), float(row["embedding_y"])]
    actual = row["actual_gap_mm"] if row["actual_gap_mm"] is not None else row["measured_gap"]
    spec = conn.execute(
        "SELECT target_gap_mm FROM glaze_channels WHERE tile_code=%s AND channel=%s",
        (entry["tile_code"], entry["channel"]),
    ).fetchone()
    target = float(spec["target_gap_mm"]) if spec else None
    return {
        "trial_id": entry["id"],
        "revision": row["revision"],
        "class": row["shape"],
        "shape": row["shape"],
        "measured_gap": row["measured_gap"],
        "reference_raw_gap_mm": row["reference_raw_gap_mm"],
        "calibration_offset_mm": row["calibration_offset_mm"],
        "actual_gap_mm": actual,
        "target_gap_mm": target,
        "gap_ok": (actual <= target + 1e-9) if target is not None else None,
        "points": coords,
        "embedding": {"x": coords[0], "y": coords[1]},
        "state": entry["state"],
        "verdict": entry["state"],
        "calibration_state": row["calibration_state"],
        "kiln_batch_no": row["kiln_batch_no"],
        "reference_trial_id": row["reference_trial_id"],
        "replayed": True,
    }


def assess(conn, key):
    entry = trials.find(conn, key, lock=True)

    # 幂等：同一修订已有判分（重试/重复作业）时直接回放原结论，绝不新增结论。
    existing = conn.execute(
        "SELECT * FROM flow_predictions WHERE trial_id=%s AND revision=%s",
        (key, entry["revision"]),
    ).fetchone()
    if existing is not None:
        return _stored_result(conn, entry, existing)

    if entry["state"] != "queued":
        raise DomainError(409, "Trial no longer awaits curvature scoring")

    reference_rows = conn.execute("SELECT * FROM flow_examples ORDER BY code LIMIT 240").fetchall()
    if len(reference_rows) < 18 or len({r["outcome"] for r in reference_rows}) < 2:
        raise DomainError(409, "Both types of channel flow examples are required")

    data = scans_for_revision(conn, key, entry["revision"])
    near, far = data["near"], data["far"]
    raw_gap = kiln.endpoint_gap(near, far)
    spec = tiles.channel(conn, entry["tile_code"], entry["channel"])
    target = float(spec["target_gap_mm"])

    batch_no = entry["kiln_batch_no"]
    batch = kiln.get_batch(conn, batch_no) if batch_no else None
    is_reference_trial = bool(
        batch is not None and batch["reference_trial_id"] == key
    ) or kiln.is_reference_spec(spec)

    calibration_state = None
    actual_gap = raw_gap
    offset = 0.0
    reference_trial_id = None
    reference_raw_gap = None
    model_near, model_far = near, far

    if batch_no and is_reference_trial:
        # 对照片自身：用其标定端差锚定本窑涨落，产出标定快照。
        nominal = kiln.nominal_gap_mm(spec, batch)
        reference_raw_gap = raw_gap
        offset = kiln.calibration_offset(nominal, raw_gap)
        actual_gap = nominal
        calibration_state = "reference"
        reference_trial_id = key
        model_far = kiln.calibrated_far_points(far, offset)
    elif batch_no:
        # 试样：必须能取到本窑对照片的已判分标定（队列闸门外的 worker 侧双保险）。
        calibration = kiln.reference_calibration(conn, batch)
        if calibration is None:
            raise DomainError(
                409,
                f"Kiln batch {batch_no} reference has no scored calibration; "
                "对照片未标定前试样不能放行 (sample cannot be released without the reference calibration)",
            )
        reference_trial_id = calibration["reference_trial_id"]
        reference_raw_gap = calibration["reference_raw_gap_mm"]
        offset = calibration["calibration_offset_mm"]
        actual_gap = raw_gap + offset
        calibration_state = "calibrated"
        model_far = kiln.calibrated_far_points(far, offset)
    else:
        calibration_state = "uncalibrated"
        actual_gap = raw_gap

    shape, coords = manifold.fit(reference_rows, model_near, model_far)
    gap_ok = actual_gap <= target + 1e-9
    status = "checked" if shape == "joined" and gap_ok else "needs_trim"

    conn.execute("UPDATE trim_trials SET state=%s WHERE id=%s", (status, key))
    conn.execute(
        "INSERT INTO flow_predictions(trial_id,revision,shape,measured_gap,embedding_x,embedding_y,"
        "kiln_batch_no,reference_trial_id,reference_raw_gap_mm,calibration_offset_mm,"
        "actual_gap_mm,calibration_state) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (key, entry["revision"], shape, raw_gap, coords[0], coords[1],
         batch_no, reference_trial_id, reference_raw_gap, offset if batch_no else None,
         actual_gap, calibration_state),
    )
    return {
        "trial_id": key,
        "revision": entry["revision"],
        "class": shape,
        "shape": shape,
        "measured_gap": raw_gap,
        "reference_raw_gap_mm": reference_raw_gap,
        "calibration_offset_mm": offset if batch_no else None,
        "actual_gap_mm": actual_gap,
        "target_gap_mm": target,
        "gap_ok": gap_ok,
        "points": coords,
        "embedding": {"x": float(coords[0]), "y": float(coords[1])},
        "state": status,
        "verdict": status,
        "calibration_state": calibration_state,
        "kiln_batch_no": batch_no,
        "reference_trial_id": reference_trial_id,
        "training_rows": len(reference_rows),
    }


def scans_for_revision(conn, key, revision):
    observations = conn.execute(
        "SELECT endpoint, points_mm FROM flow_scans WHERE trial_id=%s AND revision=%s",
        (key, revision),
    ).fetchall()
    return {row["endpoint"]: row["points_mm"] for row in observations}
