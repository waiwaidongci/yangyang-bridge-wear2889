"""封桥检修台账的确定性演示数据：两座绕行桥与各自三个巡检时段。"""
from datetime import datetime, timedelta, timezone

from src.models import bridges


# (桥编号, 桥名, 磨耗限值 mm, 时段编号, 基准车轴, 伸缩量, 积水小时, 换缝日龄)
DEMO_BRIDGES = [
    ("W07", "望江西支桥", 14.0, [
        ("08-10", 8200, 18.0, 60.0, 420.0),
        ("13-15", 9600, 22.0, 55.0, 420.0),
        ("20-22", 7100, 15.0, 80.0, 420.0),
    ]),
    ("W18", "望江东支桥", 12.5, [
        ("08-10", 7800, 20.0, 70.0, 610.0),
        ("13-15", 8900, 24.0, 65.0, 610.0),
        ("20-22", 6400, 16.0, 90.0, 610.0),
    ]),
]


def seed_closure_directory(conn):
    base_day = datetime(2026, 12, 3, 0, 0, tzinfo=timezone.utc)
    slot_index = 0
    for code, name, limit, slots in DEMO_BRIDGES:
        bridge = bridges.create_bridge(conn, code, name, limit)
        for slot_code, baseline, travel, wet, age in slots:
            hour_start = int(slot_code.split("-")[0])
            starts_at = base_day + timedelta(hours=hour_start)
            ends_at = starts_at + timedelta(hours=2)
            bridges.create_slot(
                conn, bridge["id"], slot_code, starts_at, ends_at,
                baseline, travel, wet, age,
            )
            slot_index += 1
    return {"bridges": len(DEMO_BRIDGES), "slots": slot_index}
