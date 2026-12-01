import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.domain import closure_engine
from src.domain.closure_export import handoff_payload, render_csv


MODEL_REF = {"run_id": "run-1", "dataset_sha256": "a" * 64, "parameters": {"trees": 40}, "method": "随机森林回归"}


class LinearPredictor:
    """磨耗随总车轴数线性增长，便于精确构造达标/超限场景。"""

    def __init__(self, slope=0.0008, base=4.0):
        self.slope = slope
        self.base = base

    def __call__(self, axles, travel_mm, wet_hours, age_days):
        return self.base + self.slope * axles + 0.01 * travel_mm + 0.002 * wet_hours + 0.0005 * age_days


def make_slot(slot_id, bridge="W07", baseline=8000, limit=14.0):
    return {
        "id": slot_id,
        "bridge_id": f"bridge-{bridge}",
        "bridge_code": bridge,
        "slot_code": slot_id,
        "starts_at": "2026-12-03T08:00:00Z",
        "ends_at": "2026-12-03T10:00:00Z",
        "baseline_axles": baseline,
        "travel_mm": 18.0,
        "wet_hours": 60.0,
        "age_days": 420.0,
        "wear_limit_mm": limit,
    }


def test_plan_within_every_limit_is_issued():
    slots = [make_slot("s1"), make_slot("s2", limit=20.0)]
    decision = closure_engine.evaluate_plan(
        slots, {}, {"s1": 1000, "s2": 500}, LinearPredictor(), MODEL_REF, "P-1",
    )
    assert decision["outcome"] == "issued"
    assert decision["all_slots_within_limit"] is True
    assert decision["blocking_slot_ids"] == []
    for slot in decision["slots"]:
        assert slot["standalone_total_axles"] == slot["baseline_axles"] + slot["candidate_added_axles"]
        assert slot["combined_total_axles"] == slot["standalone_total_axles"]
        assert slot["standalone_within_limit"] and slot["combined_within_limit"]


def test_standalone_exceedance_is_rejected_not_deferred():
    # 基准 8000 + 新增 20000 -> 预测磨耗远超 14mm 限值。
    slots = [make_slot("s1", limit=14.0)]
    with pytest.raises(closure_engine.ClosureViolation) as exc:
        closure_engine.evaluate_plan(slots, {}, {"s1": 20000}, LinearPredictor(), MODEL_REF, "P-1")
    assert exc.value.code == "standalone_wear_exceeded"


def test_concurrent_stack_exceedance_defers_later_plan():
    # 单份 3000 新增车轴达标（11000 轴→13.31mm≤14）；两份叠加（已签 3000 + 本份 3000，
    # 14000 轴→15.71mm）后超限，后签者暂缓。
    slots = [make_slot("s1", baseline=8000, limit=14.0)]
    alone = closure_engine.evaluate_plan(slots, {}, {"s1": 3000}, LinearPredictor(), MODEL_REF, "P-first")
    assert alone["outcome"] == "issued"

    decision = closure_engine.evaluate_plan(
        slots, {"s1": 3000, "plans:s1": ["P-first"]}, {"s1": 3000}, LinearPredictor(), MODEL_REF, "P-second",
    )
    assert decision["outcome"] == "deferred"
    assert decision["blocking_slot_ids"] == ["s1"]
    slot = decision["slots"][0]
    assert slot["standalone_within_limit"] is True
    assert slot["combined_within_limit"] is False
    assert slot["committed_added_axles"] == 3000
    assert slot["combined_total_axles"] == 8000 + 3000 + 3000
    assert slot["contributing_plans"] == ["P-first"]


def test_reschedule_recomputes_and_issues_when_stack_clears():
    slots = [make_slot("s1", baseline=8000, limit=14.0), make_slot("s2", bridge="W18", baseline=7000, limit=20.0)]
    # 原时段 s1 叠加超限被暂缓。
    deferred = closure_engine.evaluate_plan(
        slots, {"s1": 3000}, {"s1": 3000, "s2": 200}, LinearPredictor(), MODEL_REF, "P-second",
    )
    assert deferred["outcome"] == "deferred"
    # 改期到不冲突的时段组合后重算：s1 不再安排，全部达标。
    reissued = closure_engine.evaluate_plan(
        [slots[1]], {"s1": 3000}, {"s2": 200}, LinearPredictor(), MODEL_REF, "P-second",
    )
    assert reissued["outcome"] == "issued"


def test_retry_does_not_double_count_unissued_axles():
    # 已签贡献只包含 issued 计划；同一暂缓计划重试时，其自身车轴不会出现在 committed 中。
    slots = [make_slot("s1", limit=20.0)]
    committed = {"s1": 1500}  # 仅来自一份已签发计划
    first = closure_engine.evaluate_plan(slots, committed, {"s1": 1000}, LinearPredictor(), MODEL_REF, "P-x")
    second = closure_engine.evaluate_plan(slots, committed, {"s1": 1000}, LinearPredictor(), MODEL_REF, "P-x")
    assert first["slots"][0]["combined_total_axles"] == second["slots"][0]["combined_total_axles"]
    assert second["slots"][0]["committed_added_axles"] == 1500


def test_total_axles_bounds_enforced():
    with pytest.raises(closure_engine.ClosureViolation) as exc:
        closure_engine.total_axles(49000, 5000)
    assert exc.value.code == "axles_out_of_range"
    assert closure_engine.total_axles(8000, 0) == 8000


def test_empty_and_duplicate_slot_validation():
    slots = [make_slot("s1")]
    with pytest.raises(closure_engine.ClosureViolation):
        closure_engine.evaluate_plan(slots, {}, {}, LinearPredictor(), MODEL_REF, "P-1")
    with pytest.raises(closure_engine.ClosureViolation):
        closure_engine.evaluate_plan(slots, {}, {"missing": 10}, LinearPredictor(), MODEL_REF, "P-1")


def test_handoff_uses_frozen_snapshot_and_csv_renders():
    slots = [make_slot("s1")]
    decision = closure_engine.evaluate_plan(slots, {}, {"s1": 1000}, LinearPredictor(), MODEL_REF, "P-1")
    plan = {
        "id": "11111111-1111-1111-1111-111111111111",
        "plan_no": "P-1",
        "status": "issued",
        "signed_seq": 7,
        "signed_at": "2026-12-01T10:00:00Z",
        "decision": decision,
    }
    handoff = handoff_payload(plan)
    assert handoff["frozen_at_issuance"] is True
    assert handoff["model"]["run_id"] == "run-1"
    csv_text = render_csv(handoff)
    lines = csv_text.strip().splitlines()
    assert lines[0].startswith("plan_no,bridge_code,slot_code,")
    assert "P-1,W07,s1," in lines[1]
    assert ("a" * 64) in lines[1]
