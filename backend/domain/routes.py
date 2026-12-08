from fastapi import APIRouter,Depends

from core.access import allow
from core.db import transaction
from domain import kiln, reads,scans,tiles,trials,trimming
from domain.contracts import ChannelEntry,Code,KilnBatchEntry,Profile,TrimTag

router=APIRouter()


@router.get("/tile-catalog/{code}")
def lookup(code:Code,_=Depends(allow())):
    with transaction() as conn:
        return tiles.detail(conn,code)


@router.post("/tile-catalog/{code}/trials",status_code=201)
def start(code:Code,body:ChannelEntry,user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return trials.create(
            conn,code,body.channel,user["id"],
            batch_no=body.batch_number,piece_role=body.piece_role,
        )


@router.get("/kiln-batches")
def list_batches(_=Depends(allow())):
    with transaction() as conn:
        rows=conn.execute(
            "SELECT b.*, "
            "(SELECT count(*) FROM trim_trials t WHERE t.kiln_batch_no=b.batch_no) AS trial_count, "
            "(SELECT count(*) FROM trim_trials t WHERE t.kiln_batch_no=b.batch_no "
            " AND t.state IN ('checked','needs_trim','archived')) AS concluded_count "
            "FROM kiln_batches b ORDER BY b.created_at, b.batch_no"
        ).fetchall()
        return {"batches": [dict(r) for r in rows]}


@router.post("/kiln-batches",status_code=201)
@router.post("/kiln-batch",status_code=201)
def register_batch(body:KilnBatchEntry,user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        kiln.ensure_batch(conn,body.batch_no,body.calibration_gap_mm)
        if body.reference_tile_code is not None:
            # 预登记对照片槽位（真正的对照片 trial 仍走 /tile-catalog/{code}/trials）
            spec=tiles.channel(conn,body.reference_tile_code,1)
            if kiln.is_reference_spec(spec) or body.reference_tile_code==kiln.REFERENCE_TILE_CODE:
                conn.execute(
                    "UPDATE glaze_channels SET calibration_gap_mm=COALESCE(calibration_gap_mm,%s) "
                    "WHERE tile_code=%s AND channel=1",
                    (kiln.REFERENCE_CALIBRATION_GAP_MM,body.reference_tile_code),
                )
        return kiln.batch_detail(conn,body.batch_no)


@router.get("/kiln-batches/{batch_no}")
@router.get("/kiln-batch/{batch_no}")
def batch_report(batch_no:str,_=Depends(allow())):
    with transaction() as conn:
        normalized=kiln.normalize_batch_no(batch_no)
        return kiln.batch_detail(conn,normalized)


@router.get("/groove-trials/{key}")
def report(key:int,_=Depends(allow())):
    with transaction() as conn:
        return reads.trace(conn,key)


@router.post("/groove-trials/{key}/profiles",status_code=201)
def scan(key:int,body:Profile,user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return scans.record(conn,key,body,user["id"])


@router.post("/groove-trials/{key}/assess",status_code=202)
def model(key:int,user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return trials.queue(conn,key,user["id"])


@router.post("/groove-trials/{key}/trim",status_code=201)
def correction(key:int,body:TrimTag,user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return trimming.note(conn,key,body,user["id"])


@router.post("/groove-trials/{key}/archive")
def archive(key:int,user=Depends(allow("admin"))):
    with transaction() as conn:
        return trimming.archive(conn,key,user["id"])
