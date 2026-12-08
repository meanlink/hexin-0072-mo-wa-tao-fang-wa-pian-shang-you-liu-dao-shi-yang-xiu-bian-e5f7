"""窑批与对照片标定。

一个窑批（窑批号）把同一窑开窑后的一片对照片（TILE-K7，标定端差 0.30 mm）
和至多六片试样串在一起。所有片子都走同一条开槽描线 / 送评路径。

读数在窑与窑之间可能整体涨落：对照片的真实标定端差已知（0.30 mm），
而它的原始读数端差是 ``reference_raw_gap``，于是本窑的相对零点涨落为
``offset = 标定端差 - 对照片原始端差``。试样的实际端差 = 原始端差 + offset，
送评结论只跟校准后的实际端差与校准后的曲线形状走，不跟读数涨落走。

标定结果在判分落库时快照到 flow_predictions；之后晚到的对照片记录只会写
它自己的判分行，永远不会回改既有结论或已下的修边单。
"""

import re

from core.errors import DomainError

REFERENCE_TILE_CODE = "TILE-K7"
REFERENCE_CALIBRATION_GAP_MM = 0.30

# 窑批号允许字母、数字、下划线、连字符、点与中文，长度 1..40；不含路径分隔符。
_BATCH_RE = re.compile(r"^[\w一-鿿.\-]{1,40}$", re.UNICODE)


def normalize_batch_no(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if not _BATCH_RE.match(text):
        raise DomainError(422, "Kiln batch number must be 1-40 letters, digits, '_', '-', '.' or Chinese characters")
    return text


def get_batch(conn, batch_no: str, *, lock: bool = False):
    query = "SELECT * FROM kiln_batches WHERE batch_no=%s" + (" FOR UPDATE" if lock else "")
    row = conn.execute(query, (batch_no,)).fetchone()
    if row is None:
        raise DomainError(404, "Kiln batch not found")
    return row


def ensure_batch(conn, batch_no: str, calibration_gap_mm: float | None = None):
    conn.execute(
        "INSERT INTO kiln_batches(batch_no, calibration_gap_mm) "
        "VALUES (%s, COALESCE(%s, %s)) ON CONFLICT (batch_no) DO NOTHING",
        (batch_no, calibration_gap_mm, REFERENCE_CALIBRATION_GAP_MM),
    )
    return get_batch(conn, batch_no)


def bind_reference(conn, batch_no: str, trial_id: int):
    """把窑批的对照片试样绑定到第一条对照片 trial；已绑定则不覆盖（历史快照稳定）。"""
    conn.execute(
        "UPDATE kiln_batches SET reference_trial_id = COALESCE(reference_trial_id, %s) "
        "WHERE batch_no=%s",
        (trial_id, batch_no),
    )
    return get_batch(conn, batch_no)


def is_reference_spec(spec) -> bool:
    """槽位是否承担本窑对照片标定：TILE-K7 或槽位显式登记了标定端差。"""
    if spec is None:
        return False
    return spec.get("tile_code") == REFERENCE_TILE_CODE or spec.get("calibration_gap_mm") is not None


def nominal_gap_mm(spec=None, batch=None) -> float:
    for value in (
        spec.get("calibration_gap_mm") if spec else None,
        batch["calibration_gap_mm"] if batch else None,
        REFERENCE_CALIBRATION_GAP_MM,
    ):
        if value is not None:
            return float(value)
    return REFERENCE_CALIBRATION_GAP_MM


def endpoint_gap(near: list[float], far: list[float]) -> float:
    """原始近、远读数在相接端点处的端差（近末端 vs 远首端）。"""
    return abs(float(near[-1]) - float(far[0]))


def calibration_offset(nominal_gap: float, reference_raw_gap: float) -> float:
    """把本窑原始端差修正回实际端差所需的平移量。"""
    return float(nominal_gap) - float(reference_raw_gap)


def calibrated_far_points(far: list[float], offset: float) -> list[float]:
    """把远端整条扫描平移 offset，消除近/远两端读数的相对零点涨落。

    平移整条远端曲线不改变远端自身斜率与波动特征，只校正两端相接处的
    端差与均值差，使六维表示回到合成参考的几何空间。原始 flow_scans 不动。
    """
    return [float(value) + float(offset) for value in far]


def reference_calibration(conn, batch):
    """取窑批已完成判分的对照片标定快照；对照片还没送评/出结论时返回 None。"""
    reference_trial_id = batch["reference_trial_id"] if batch else None
    if reference_trial_id is None:
        return None
    trial = conn.execute(
        "SELECT id, tile_code, channel, kiln_batch_no, state, owner FROM trim_trials WHERE id=%s",
        (reference_trial_id,),
    ).fetchone()
    if trial is None:
        return None
    prediction = conn.execute(
        "SELECT * FROM flow_predictions WHERE trial_id=%s ORDER BY revision DESC LIMIT 1",
        (reference_trial_id,),
    ).fetchone()
    if prediction is None:
        return None
    nominal = prediction["actual_gap_mm"]
    if nominal is None:
        spec = conn.execute(
            "SELECT calibration_gap_mm FROM glaze_channels WHERE tile_code=%s AND channel=%s",
            (trial["tile_code"], trial["channel"]),
        ).fetchone()
        nominal = (spec["calibration_gap_mm"] if spec else None) or REFERENCE_CALIBRATION_GAP_MM
    raw_gap = prediction["reference_raw_gap_mm"]
    if raw_gap is None:
        raw_gap = prediction["measured_gap"]
    offset = prediction["calibration_offset_mm"]
    if offset is None:
        offset = calibration_offset(float(nominal), float(raw_gap))
    return {
        "reference_trial_id": reference_trial_id,
        "reference_tile_code": trial["tile_code"],
        "reference_channel": trial["channel"],
        "reference_state": trial["state"],
        "nominal_gap_mm": float(nominal),
        "reference_raw_gap_mm": float(raw_gap),
        "calibration_offset_mm": float(offset),
        "reference_prediction": prediction,
    }


def batch_detail(conn, batch_no: str):
    batch = get_batch(conn, batch_no)
    trials = conn.execute(
        "SELECT * FROM trim_trials WHERE kiln_batch_no=%s ORDER BY id", (batch_no,),
    ).fetchall()
    result = []
    for trial in trials:
        report = conn.execute(
            "SELECT * FROM flow_predictions WHERE trial_id=%s ORDER BY revision DESC LIMIT 1",
            (trial["id"],),
        ).fetchone()
        item = dict(trial)
        if report is not None:
            item["latest_report"] = dict(report)
            item["actual_gap_mm"] = report["actual_gap_mm"] if report["actual_gap_mm"] is not None \
                else report["measured_gap"]
            item["calibration_state"] = report["calibration_state"]
        else:
            item["latest_report"] = None
            item["actual_gap_mm"] = None
            item["calibration_state"] = None
        result.append(item)
    calibration = reference_calibration(conn, batch)
    concluded = [t for t in result if t["state"] in ("checked", "needs_trim", "archived")]
    return {
        "batch": dict(batch),
        "kiln_batch": dict(batch),
        "kiln_batch_no": batch_no,
        "batch_no": batch_no,
        "reference": calibration,
        "trials": result,
        "summary": {
            "trial_count": len(result),
            "concluded_count": len(concluded),
            "checked_count": sum(1 for t in result if t["state"] in ("checked", "archived")),
            "needs_trim_count": sum(1 for t in result if t["state"] == "needs_trim"),
            "all_concluded": len(result) > 0 and len(concluded) == len(result),
        },
    }
