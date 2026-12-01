from uuid import uuid4


BRIDGE_SUMMARY = "id, code, name, wear_limit_mm, created_at"
SLOT_SUMMARY = """s.id, s.bridge_id, b.code AS bridge_code, s.slot_code, s.starts_at, s.ends_at,
    s.baseline_axles, s.travel_mm, s.wet_hours, s.age_days, b.wear_limit_mm"""


def create_bridge(conn, code, name, wear_limit_mm):
    return conn.execute(
        f"INSERT INTO bridges(id,code,name,wear_limit_mm) VALUES (%s,%s,%s,%s) "
        f"ON CONFLICT(code) DO UPDATE SET name=EXCLUDED.name, wear_limit_mm=EXCLUDED.wear_limit_mm "
        f"RETURNING {BRIDGE_SUMMARY}",
        (uuid4(), code, name, wear_limit_mm),
    ).fetchone()


def bridge_by_code(conn, code):
    return conn.execute(f"SELECT {BRIDGE_SUMMARY} FROM bridges WHERE code=%s", (code,)).fetchone()


def list_bridges(conn, limit, offset):
    return conn.execute(
        f"SELECT {BRIDGE_SUMMARY} FROM bridges ORDER BY code LIMIT %s OFFSET %s", (limit, offset),
    ).fetchall()


def create_slot(conn, bridge_id, slot_code, starts_at, ends_at, baseline_axles, travel_mm, wet_hours, age_days):
    return conn.execute(
        """INSERT INTO inspection_slots
        (id,bridge_id,slot_code,starts_at,ends_at,baseline_axles,travel_mm,wet_hours,age_days)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT(bridge_id,slot_code) DO UPDATE SET
            starts_at=EXCLUDED.starts_at, ends_at=EXCLUDED.ends_at,
            baseline_axles=EXCLUDED.baseline_axles, travel_mm=EXCLUDED.travel_mm,
            wet_hours=EXCLUDED.wet_hours, age_days=EXCLUDED.age_days
        RETURNING id""",
        (uuid4(), bridge_id, slot_code, starts_at, ends_at, baseline_axles, travel_mm, wet_hours, age_days),
    ).fetchone()


def slots_by_ids(conn, slot_ids):
    if not slot_ids:
        return []
    return conn.execute(
        f"""SELECT {SLOT_SUMMARY} FROM inspection_slots s JOIN bridges b ON b.id=s.bridge_id
        WHERE s.id = ANY(%s) ORDER BY b.code, s.starts_at, s.id""",
        (list(slot_ids),),
    ).fetchall()


def list_slots(conn, bridge_id, limit, offset):
    if bridge_id is None:
        return conn.execute(
            f"""SELECT {SLOT_SUMMARY} FROM inspection_slots s JOIN bridges b ON b.id=s.bridge_id
            ORDER BY b.code, s.starts_at, s.id LIMIT %s OFFSET %s""",
            (limit, offset),
        ).fetchall()
    return conn.execute(
        f"""SELECT {SLOT_SUMMARY} FROM inspection_slots s JOIN bridges b ON b.id=s.bridge_id
        WHERE s.bridge_id=%s ORDER BY s.starts_at, s.id LIMIT %s OFFSET %s""",
        (bridge_id, limit, offset),
    ).fetchall()
