from uuid import uuid4


SUMMARY = "id, run_id, dataset_id, parameters, dataset_sha256, activated_by, active, created_at"


def activate(conn, run_id, dataset_id, parameters, dataset_sha256, actor_id):
    conn.execute("UPDATE approved_models SET active=false WHERE active")
    return conn.execute(
        f"""INSERT INTO approved_models(id,run_id,dataset_id,parameters,dataset_sha256,activated_by,active)
        VALUES (%s,%s,%s,%s,%s,%s,true)
        ON CONFLICT(run_id) DO UPDATE SET active=true, activated_by=EXCLUDED.activated_by
        RETURNING {SUMMARY}""",
        (uuid4(), run_id, dataset_id, _json(parameters), dataset_sha256, actor_id),
    ).fetchone()


def active(conn):
    return conn.execute(
        f"SELECT {SUMMARY} FROM approved_models WHERE active=true",
    ).fetchone()


def list_models(conn, limit, offset):
    return conn.execute(
        f"SELECT {SUMMARY} FROM approved_models ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
        (limit, offset),
    ).fetchall()


def _json(value):
    from psycopg.types.json import Jsonb
    return Jsonb(value)
