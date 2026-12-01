"""封桥检修安排的创建、签发、暂缓与改期重算。"""
from src.database import pool
from src.domain import closure_engine
from src.domain.closure_contract import normalize_assignments
from src.domain.closure_export import handoff_payload
from src.enums import PlanStatus
from src.errors import Problem
from src.models import approved_models, audit, bridges, closure_plans
from src.services import model_registry


# 事务级咨询锁：两份封桥安排并发签发时在此串行，保证后签者看到先签者的车轴贡献。
SIGN_LOCK_KEY = 83017


def create_plan(data, actor_id, key):
    try:
        assignments = normalize_assignments(data.assignments)
    except ValueError as error:
        raise Problem(422, "invalid_assignments", str(error)) from None
    with pool.connection() as conn:
        existing_no = closure_plans.by_no(conn, data.plan_no)
        if existing_no is not None:
            raise Problem(409, "plan_no_conflict", "该封桥安排编号已存在。")
        slots = bridges.slots_by_ids(conn, list(assignments))
        if len(slots) != len(assignments):
            raise Problem(422, "slot_missing", "部分绕行时段不存在。")
        if key is None:
            raise Problem(400, "idempotency_required", "创建封桥安排需提供 Idempotency-Key。")
        plan, created = closure_plans.insert(conn, data.plan_no, data.closed_bridge, assignments, actor_id, key)
        if not created and (plan["plan_no"] != data.plan_no or plan["closed_bridge"] != data.closed_bridge):
            raise Problem(409, "request_key_conflict", "相同幂等键对应不同的封桥安排。")
        if created:
            audit.record(conn, actor_id, "closure.drafted", plan["id"], {"plan_no": data.plan_no})
    return _detail(plan["id"])


def issue_plan(plan_id, actor_id):
    with pool.connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (SIGN_LOCK_KEY,))
        plan = closure_plans.retrieve(conn, plan_id, lock=True)
        if plan is None:
            raise Problem(404, "plan_missing", "封桥安排不存在。")
        # 已签安排照原时段执行：重复签发请求直接返回签发当时冻结的结论，不再次计轴。
        if plan["status"] == PlanStatus.ISSUED:
            audit.record(conn, actor_id, "closure.issue_replayed", plan_id, {"signed_seq": plan["signed_seq"]})
            return _detail_conn(conn, plan)
        model = approved_models.active(conn)
        if model is None:
            raise Problem(409, "model_not_approved", "封桥签发前须先激活一个已获批模型。")

        assignment_rows = closure_plans.assignments(conn, plan_id)
        candidate = {row["slot_id"]: row["added_axles"] for row in assignment_rows}
        slots = bridges.slots_by_ids(conn, list(candidate))
        committed, plan_lists = closure_plans.committed_contributions(conn, list(candidate))
        for slot_id, plan_nos in plan_lists.items():
            committed[f"plans:{slot_id}"] = plan_nos

        dataset = _dataset_for(conn, model)
        predictor = model_registry.cache.predictor(model, dataset["rows"], _parameters(model))
        model_ref = {
            "run_id": str(model["run_id"]),
            "approved_model_id": str(model["id"]),
            "dataset_id": str(model["dataset_id"]),
            "dataset_sha256": model["dataset_sha256"],
            "parameters": model["parameters"],
            "method": "随机森林回归",
        }
        try:
            decision = closure_engine.evaluate_plan(
                slots, committed, candidate, predictor, model_ref, plan["plan_no"],
            )
        except closure_engine.ClosureViolation as error:
            audit.record(conn, actor_id, "closure.issue_rejected", plan_id, {"code": error.code})
            raise Problem(422, error.code, error.detail) from None

        if decision["outcome"] == "issued":
            seq = closure_plans.next_sign_seq(conn)
            closure_plans.mark_issued(conn, plan_id, actor_id, seq, decision)
            audit.record(conn, actor_id, "closure.issued", plan_id, {"signed_seq": seq})
        else:
            reason = _defer_reason(decision)
            closure_plans.mark_deferred(conn, plan_id, decision, reason)
            audit.record(conn, actor_id, "closure.deferred", plan_id, {"blocking": decision["blocking_slot_ids"]})
        # 在同一事务内物化结果，避免提交前另开连接读到旧状态。
        result = _detail_conn(conn, closure_plans.retrieve(conn, plan_id))
    return result


def reschedule(plan_id, data, actor_id):
    try:
        assignments = normalize_assignments(data.assignments)
    except ValueError as error:
        raise Problem(422, "invalid_assignments", str(error)) from None
    with pool.connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (SIGN_LOCK_KEY,))
        plan = closure_plans.retrieve(conn, plan_id, lock=True)
        if plan is None:
            raise Problem(404, "plan_missing", "封桥安排不存在。")
        if plan["status"] == PlanStatus.ISSUED:
            raise Problem(409, "plan_locked", "已签发安排照原时段执行，不能改期；如需调整请新建安排。")
        slots = bridges.slots_by_ids(conn, list(assignments))
        if len(slots) != len(assignments):
            raise Problem(422, "slot_missing", "部分绕行时段不存在。")
        closure_plans.replace_assignments(conn, plan_id, assignments)
        closure_plans.mark_rescheduled(conn, plan_id)
        audit.record(conn, actor_id, "closure.rescheduled", plan_id, {"slots": len(assignments)})
    return _detail(plan_id)


def list_plans(status, limit, offset):
    with pool.connection() as conn:
        return closure_plans.latest(conn, status.value if status else None, limit, offset)


def detail(plan_id):
    return _detail(plan_id)


def handoff(plan_id):
    with pool.connection() as conn:
        plan = closure_plans.retrieve(conn, plan_id)
        if plan is None:
            raise Problem(404, "plan_missing", "封桥安排不存在。")
        if plan["status"] != PlanStatus.ISSUED:
            raise Problem(409, "handoff_not_issued", "只有已签发安排存在可交接的预测依据。")
        return handoff_payload(plan)


def _detail(plan_id):
    with pool.connection() as conn:
        plan = closure_plans.retrieve(conn, plan_id)
        if plan is None:
            raise Problem(404, "plan_missing", "封桥安排不存在。")
        return _detail_conn(conn, plan)


def _detail_conn(conn, plan):
    rows = closure_plans.assignments(conn, plan["id"])
    return {**plan, "assignments": [dict(row) for row in rows]}


def _dataset_for(conn, model):
    from src.models import datasets
    dataset = datasets.retrieve(conn, model["dataset_id"])
    if dataset is None or dataset["checksum"] != model["dataset_sha256"]:
        raise Problem(409, "model_lineage_changed", "获批模型的输入数据集校验和与注册时不一致。")
    return dataset


def _parameters(model):
    from src.domain.contract import Parameters
    return Parameters.model_validate(model["parameters"])


def _defer_reason(decision):
    blocking = ", ".join(
        f"{slot['bridge_code']}/{slot['slot_code']}"
        for slot in decision["slots"] if not slot["combined_within_limit"]
    )
    return f"与已签发安排叠加后超出磨耗限值的时段：{blocking}。请改期后重新签发。"
