"""已获批模型注册表：只有通过 reviewer 审核的成功运行才能成为封桥签发用模型。"""
from src.database import pool
from src.domain.closure_model import ModelCache
from src.enums import RunState, Verdict
from src.errors import Problem
from src.models import approved_models, audit, datasets, reviews, runs


cache = ModelCache()


def activate(run_id, actor_id, note):
    with pool.connection() as conn:
        run = runs.retrieve(conn, run_id)
        if run is None:
            raise Problem(404, "run_missing", "Run was not found.")
        if run["state"] != RunState.SUCCEEDED:
            raise Problem(409, "run_not_complete", "Only a succeeded run can become the approved model.")
        review = reviews.retrieve(conn, run_id)
        if review is None or review["verdict"] != Verdict.APPROVE:
            raise Problem(409, "run_not_approved", "Only a reviewer-approved run can be activated.")
        dataset = datasets.retrieve(conn, run["dataset_id"])
        model = approved_models.activate(
            conn, run_id, run["dataset_id"], run["parameters"], dataset["checksum"], actor_id,
        )
        audit.record(conn, actor_id, "model.activated", run_id, {"note": note, "dataset_sha256": dataset["checksum"]})
    return model


def list_models(limit, offset):
    with pool.connection() as conn:
        return approved_models.list_models(conn, limit, offset)
