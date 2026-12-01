"""Create the three local accounts, deterministic observations and closure fixtures once."""
import json

from src.config import settings
from src.database import pool
from src.domain.closure_fixture import seed_closure_directory
from src.domain.contract import Parameters, SAMPLE_FILE
from src.domain.fixture import sample_rows
from src.enums import Role, Verdict
from src.models import approved_models, audit, datasets, reviews, runs, users
from src.schemas.datasets import DatasetInput
from src.security import password_digest
from src.services.compute import build_report
from src.services.datasets import prepare


class _RunInput:
    def __init__(self, dataset_id, parameters):
        self.dataset_id = dataset_id
        self.parameters = parameters


class _Review:
    def __init__(self, verdict, note):
        self.verdict = verdict
        self.note = note


def seed():
    if len(settings.demo_password) < 12:
        raise RuntimeError("Set DEMO_PASSWORD before seeding.")
    rows, checksum = prepare(DatasetInput(name=SAMPLE_FILE, rows=sample_rows()))
    with pool.connection() as conn:
        for role in Role:
            if users.by_username(conn, role.value) is None:
                users.insert(conn, role.value, role.value, password_digest(settings.demo_password))
        dataset_row, _created = datasets.insert(conn, SAMPLE_FILE, checksum, rows, None)
        seed_closure_directory(conn)

        # 准备一个已成功且通过审核的运行，作为封桥签发默认引用的已获批模型。
        if approved_models.active(conn) is None:
            reviewer = users.by_username(conn, Role.REVIEWER.value)
            parameters = Parameters()
            queued, _created = runs.enqueue(
                conn, _RunInput(dataset_row["id"], parameters), reviewer["id"], "seed-approved-run",
            )
            job = runs.claim(conn)
            report = build_report({**job, "dataset_checksum": checksum}, rows)
            runs.finish(conn, job["id"], job["claim_token"], report, None)
            if report["handoff"]["eligible"]:
                reviews.create(
                    conn, job["id"], reviewer["id"],
                    _Review(Verdict.APPROVE, "演示用已获批模型，供封桥安排签发引用。"),
                )
                approved_models.activate(
                    conn, job["id"], dataset_row["id"], parameters.model_dump(), checksum, reviewer["id"],
                )
                audit.record(conn, reviewer["id"], "model.activated", job["id"], {"seed": True})
        return conn.execute(
            "SELECT (SELECT count(*) FROM users) AS users, (SELECT count(*) FROM datasets) AS datasets, "
            "(SELECT count(*) FROM bridges) AS bridges, (SELECT count(*) FROM inspection_slots) AS slots, "
            "(SELECT count(*) FROM approved_models WHERE active) AS active_models"
        ).fetchone()


if __name__ == "__main__":
    pool.open(wait=True)
    try:
        print(json.dumps(seed(), default=str))
    finally:
        pool.close()
