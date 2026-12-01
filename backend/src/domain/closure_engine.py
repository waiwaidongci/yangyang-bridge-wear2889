"""封桥检修签发的纯领域规则：基准车流叠加新增车轴后逐时段估磨耗、逐桥判限。

本模块不接触数据库与 HTTP，槽位、既有计划贡献和预测器都以数据传入，
便于在没有 PostgreSQL/Redis 的环境下直接验证签发、暂缓与改期重算规则。
"""
from src.domain.numeric import number


# 与观测合同保持一致：模型仅在该过车轴数区间内经过验证。
AXLES_MIN = 100
AXLES_MAX = 50000


def _iso(value):
    """把数据库时间统一为 ISO 字符串，保证决策快照可直接 JSON 序列化并冻结。"""
    return value.isoformat() if hasattr(value, "isoformat") else value


class ClosureViolation(Exception):
    """拟签安排本身不合法（非叠加原因），对应 HTTP 422。"""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def total_axles(baseline_axles, added_axles):
    """平日车流叠加新增车轴，并校验仍处于已获批模型的有效输入区间。"""
    total = int(baseline_axles) + int(added_axles)
    if total < AXLES_MIN or total > AXLES_MAX:
        raise ClosureViolation(
            "axles_out_of_range",
            f"叠加后总车轴数 {total} 超出已获批模型输入区间 [{AXLES_MIN}, {AXLES_MAX}]。",
        )
    return total


def evaluate_plan(slots, existing_contrib, candidate, predictor, model_ref, plan_no):
    """计算一份拟签计划在每个绕行槽位上的磨耗与签发结论。

    slots: 本计划涉及的槽位完整记录（含基准车流与伸缩量、积水、日龄特征）。
    existing_contrib: {slot_id: 已签安排在该槽位的新增车轴合计}，仅含 issued 计划。
    candidate: {slot_id: 本次拟签安排的新增车轴}。
    predictor: 可调用对象，接收 (axles, travel_mm, wet_hours, age_days) 返回磨耗毫米数。
    model_ref: 已获批模型身份信息，原样冻结进决策快照。
    """
    if not candidate:
        raise ClosureViolation("assignments_empty", "封桥安排至少包含一个绕行时段的新增车轴。")
    slot_by_id = {slot["id"]: slot for slot in slots}
    missing = [str(slot_id) for slot_id in candidate if slot_id not in slot_by_id]
    if missing:
        raise ClosureViolation("slot_missing", f"绕行时段不存在：{', '.join(missing)}。")
    if len(candidate) != len(slots):
        raise ClosureViolation("slot_missing", "槽位清单与安排不一致，无法逐时段评估。")

    slot_results = []
    standalone_blocking = []
    combined_blocking = []
    for slot in slots:
        slot_id = slot["id"]
        added = int(candidate[slot_id])
        committed = int(existing_contrib.get(slot_id, 0))
        standalone_total = total_axles(slot["baseline_axles"], added)
        combined_total = total_axles(slot["baseline_axles"], committed + added)
        limit = float(slot["wear_limit_mm"])
        common = [float(slot["travel_mm"]), float(slot["wet_hours"]), float(slot["age_days"])]

        standalone_wear = number(predictor(standalone_total, *common))
        combined_wear = number(predictor(combined_total, *common))
        standalone_ok = standalone_wear <= limit
        combined_ok = combined_wear <= limit
        if not standalone_ok:
            standalone_blocking.append(slot_id)
        if not combined_ok:
            combined_blocking.append(slot_id)

        slot_results.append({
            "slot_id": str(slot_id),
            "bridge_id": str(slot["bridge_id"]),
            "bridge_code": slot["bridge_code"],
            "slot_code": slot["slot_code"],
            "starts_at": _iso(slot["starts_at"]),
            "ends_at": _iso(slot["ends_at"]),
            "baseline_axles": int(slot["baseline_axles"]),
            "committed_added_axles": committed,
            "candidate_added_axles": added,
            "standalone_total_axles": standalone_total,
            "combined_total_axles": combined_total,
            "travel_mm": common[0],
            "wet_hours": common[1],
            "age_days": common[2],
            "wear_limit_mm": number(limit),
            "standalone_predicted_wear_mm": standalone_wear,
            "combined_predicted_wear_mm": combined_wear,
            "standalone_within_limit": standalone_ok,
            "combined_within_limit": combined_ok,
            "contributing_plans": sorted(existing_contrib.get(f"plans:{slot_id}", [])),
        })

    if standalone_blocking:
        raise ClosureViolation(
            "standalone_wear_exceeded",
            "拟签安排单独执行即超出桥缝磨耗限值，需调整绕行时段或车轴数。",
        )
    outcome = "issued" if not combined_blocking else "deferred"
    return {
        "plan_no": plan_no,
        "model": model_ref,
        "outcome": outcome,
        "all_slots_within_limit": outcome == "issued",
        "blocking_slot_ids": [str(slot_id) for slot_id in combined_blocking],
        "slots": slot_results,
    }
