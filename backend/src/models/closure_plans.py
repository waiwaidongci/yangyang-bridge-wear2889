from uuid import uuid4

from psycopg.types.json import Jsonb


PLAN_SUMMARY = "id, plan_no, closed_bridge, status, created_at, signed_at, attempts, defer_reason"


def insert(conn, plan_no, closed_bridge, assignments, actor_id, request_key):
    plan_id = uuid4()
    created = conn.execute(
        """INSERT INTO closure_plans(id,plan_no,closed_bridge,created_by,request_key)
        VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT(created_by,request_key) DO NOTHING RETURNING id""",
        (plan_id, plan_no, closed_bridge, actor_id, request_key),
    ).fetchone()
    if created is None:
        return conn.execute(
            "SELECT * FROM closure_plans WHERE created_by=%s AND request_key=%s",
            (actor_id, request_key),
        ).fetchone(), False
    plan_id = created["id"]
    _replace_assignments(conn, plan_id, assignments)
    return retrieve(conn, plan_id), True


def retrieve(conn, plan_id, lock=False):
    statement = "SELECT * FROM closure_plans WHERE id=%s FOR UPDATE" if lock else "SELECT * FROM closure_plans WHERE id=%s"
    return conn.execute(statement, (plan_id,)).fetchone()


def by_no(conn, plan_no):
    return conn.execute("SELECT * FROM closure_plans WHERE plan_no=%s", (plan_no,)).fetchone()


def latest(conn, status, limit, offset):
    if status is None:
        query = f"SELECT {PLAN_SUMMARY} FROM closure_plans"
        args = ()
    else:
        query = f"SELECT {PLAN_SUMMARY} FROM closure_plans WHERE status=%s"
        args = (status,)
    return conn.execute(
        query + " ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s", (*args, limit, offset),
    ).fetchall()


def assignments(conn, plan_id):
    return conn.execute(
        "SELECT slot_id, added_axles FROM plan_assignments WHERE plan_id=%s ORDER BY slot_id",
        (plan_id,),
    ).fetchall()


def replace_assignments(conn, plan_id, assignments):
    conn.execute("DELETE FROM plan_assignments WHERE plan_id=%s", (plan_id,))
    _replace_assignments(conn, plan_id, assignments)


def _replace_assignments(conn, plan_id, assignments):
    conn.executemany(
        "INSERT INTO plan_assignments(plan_id,slot_id,added_axles) VALUES (%s,%s,%s)",
        [(plan_id, slot_id, axles) for slot_id, axles in assignments.items()],
    )


def next_sign_seq(conn):
    return conn.execute("SELECT nextval('closure_sign_seq') AS seq").fetchone()["seq"]


def mark_issued(conn, plan_id, actor_id, seq, decision):
    conn.execute(
        """UPDATE closure_plans SET status='issued', issued_by=%s, signed_seq=%s, signed_at=now(),
        decision=%s, defer_reason=NULL, attempts=attempts+1 WHERE id=%s""",
        (actor_id, seq, Jsonb(decision), plan_id),
    )


def mark_deferred(conn, plan_id, decision, reason):
    conn.execute(
        "UPDATE closure_plans SET status='deferred', decision=%s, defer_reason=%s, attempts=attempts+1 WHERE id=%s",
        (Jsonb(decision), reason, plan_id),
    )


def mark_rescheduled(conn, plan_id):
    conn.execute(
        """UPDATE closure_plans SET status='draft', decision=NULL, defer_reason=NULL,
        rescheduled_at=now() WHERE id=%s""",
        (plan_id,),
    )


def committed_contributions(conn, slot_ids):
    """仅统计已签发（issued）计划的车轴：暂缓与草稿不占叠加额度，重试因此不会重复计轴。"""
    if not slot_ids:
        return {}, {}
    rows = conn.execute(
        """SELECT pa.slot_id, pa.added_axles, cp.plan_no
        FROM plan_assignments pa
        JOIN closure_plans cp ON cp.id=pa.plan_id
        WHERE cp.status='issued' AND pa.slot_id = ANY(%s) AND pa.added_axles > 0
        ORDER BY cp.signed_seq, cp.plan_no""",
        (list(slot_ids),),
    ).fetchall()
    totals, plan_lists = {}, {}
    for row in rows:
        totals[row["slot_id"]] = totals.get(row["slot_id"], 0) + row["added_axles"]
        plan_lists.setdefault(row["slot_id"], []).append(row["plan_no"])
    return totals, plan_lists
