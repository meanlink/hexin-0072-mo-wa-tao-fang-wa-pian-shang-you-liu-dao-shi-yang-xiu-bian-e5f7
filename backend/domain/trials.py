from core.errors import DomainError
from core.jobs import enqueue
from domain import kiln
from domain.tiles import channel


def find(conn,key,*,lock=False):
    query="SELECT * FROM trim_trials WHERE id=%s"+(" FOR UPDATE" if lock else "")
    row=conn.execute(query,(key,)).fetchone()
    if row is None:
        raise DomainError(404,"Tile trim trial not found")
    return row


def _spec_for(conn,row):
    return conn.execute(
        "SELECT tile_code, channel, target_gap_mm, calibration_gap_mm "
        "FROM glaze_channels WHERE tile_code=%s AND channel=%s",
        (row["tile_code"],row["channel"]),
    ).fetchone()


def create(conn,code,number,actor,batch_no=None,piece_role=None):
    spec=channel(conn,code,number)
    if batch_no:
        kiln.ensure_batch(conn,batch_no)
    row=conn.execute(
        "INSERT INTO trim_trials(tile_code,channel,owner,kiln_batch_no) "
        "VALUES (%s,%s,%s,%s) RETURNING *",(code,number,actor,batch_no),
    ).fetchone()
    is_reference = piece_role == "reference" or (
        piece_role is None and kiln.is_reference_spec(spec)
    )
    if piece_role == "sample":
        is_reference = False
    if batch_no and is_reference:
        kiln.bind_reference(conn,batch_no,row["id"])
    return row


def queue(conn,key,actor):
    row=find(conn,key,lock=True)
    if row["state"]!="recording" or row["owner"]!=actor:
        raise DomainError(409,"Only the trial owner can submit a recording groove")
    scans=conn.execute(
        "SELECT endpoint FROM flow_scans WHERE trial_id=%s AND revision=%s",(key,row["revision"]),
    ).fetchall()
    if len(scans)!=2:
        raise DomainError(409,"Scan both ends of this groove and revision")
    # 窑批闸门：同窑试样必须等本窑对照片完成标定后才能送评，
    # 对照片没到/没出标定结论前，试样不可能被判合格。
    if row["kiln_batch_no"]:
        batch=kiln.get_batch(conn,row["kiln_batch_no"])
        spec=_spec_for(conn,row)
        is_reference = batch["reference_trial_id"] == key or kiln.is_reference_spec(spec)
        if not is_reference and kiln.reference_calibration(conn,batch) is None:
            raise DomainError(
                409,
                f"Kiln batch {row['kiln_batch_no']} reference piece (TILE-K7, calibration 0.30 mm) "
                "has no scored calibration yet; 对照片未到或未标定前，试样不能判合格；"
                "send and score the reference before samples",
            )
    job=enqueue(conn,"assess-glaze-flow",{"trial_id":key,"revision":row["revision"]})
    conn.execute("UPDATE trim_trials SET state='queued' WHERE id=%s",(key,))
    # 顶层保留原作业字段（旧调用方取 json()['id']），同时嵌套 job / job_id 供新调用方使用
    return {**job,"job":job,"job_id":job["id"]}
