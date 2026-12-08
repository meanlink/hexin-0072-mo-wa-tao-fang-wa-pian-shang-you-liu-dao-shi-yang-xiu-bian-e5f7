from random import Random

from domain.kiln import REFERENCE_CALIBRATION_GAP_MM, REFERENCE_TILE_CODE


def seed(conn):
    for code, name in (("TILE-J2", "新砂檐口曲槽"), ("TILE-K7", "对照片")):
        conn.execute(
            "INSERT INTO teaching_tiles(code,label,channel_count) VALUES (%s,%s,1) ON CONFLICT DO NOTHING",(code,name),
        )
        calibration = REFERENCE_CALIBRATION_GAP_MM if code == REFERENCE_TILE_CODE else None
        conn.execute(
            "INSERT INTO glaze_channels(tile_code,channel,groove_width_mm,target_gap_mm,"
            "calibration_gap_mm) VALUES (%s,1,4,0.45,%s) "
            "ON CONFLICT (tile_code,channel) DO UPDATE SET "
            "calibration_gap_mm = COALESCE(glaze_channels.calibration_gap_mm, EXCLUDED.calibration_gap_mm)",
            (code, calibration),
        )
    rand=Random(72)
    for index in range(48):
        delta=(0.14 if index<24 else 1.7)+rand.uniform(-0.07,0.07)
        base=4+rand.uniform(-0.3,0.3)
        slope=rand.uniform(0.1,0.27)
        left=[round(base+slope*j+rand.uniform(-0.02,0.02),4) for j in range(6)]
        right=[round(left[-1]+delta-slope*j+rand.uniform(-0.02,0.02),4) for j in range(6)]
        conn.execute(
            "INSERT INTO flow_examples(code,near_points,far_points,outcome) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (f"PEAK-{index:02}",left,right,"joined" if index<24 else "stepped"),
        )
