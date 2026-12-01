"""封桥安排交接产物：只读取签发当时冻结的决策快照，绝不重新计算。"""
import csv
import io


CSV_COLUMNS = [
    "plan_no", "bridge_code", "slot_code", "starts_at", "ends_at",
    "baseline_axles", "committed_added_axles", "candidate_added_axles",
    "standalone_total_axles", "combined_total_axles",
    "standalone_predicted_wear_mm", "combined_predicted_wear_mm",
    "wear_limit_mm", "standalone_within_limit", "combined_within_limit",
    "approved_run_id", "dataset_sha256",
]


def handoff_payload(plan):
    """从已签发计划组装交接清单；未签发计划没有可交接的预测依据。"""
    decision = plan["decision"]
    model = decision["model"]
    return {
        "plan_id": plan["id"],
        "plan_no": plan["plan_no"],
        "status": plan["status"],
        "signed_seq": plan["signed_seq"],
        "signed_at": plan["signed_at"],
        "frozen_at_issuance": True,
        "model": model,
        "outcome": decision["outcome"],
        "all_slots_within_limit": decision["all_slots_within_limit"],
        "slots": decision["slots"],
    }


def render_csv(handoff):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    model = handoff["model"]
    for slot in handoff["slots"]:
        row = {
            "plan_no": handoff["plan_no"],
            "bridge_code": slot["bridge_code"],
            "slot_code": slot["slot_code"],
            "starts_at": slot["starts_at"],
            "ends_at": slot["ends_at"],
            "baseline_axles": slot["baseline_axles"],
            "committed_added_axles": slot["committed_added_axles"],
            "candidate_added_axles": slot["candidate_added_axles"],
            "standalone_total_axles": slot["standalone_total_axles"],
            "combined_total_axles": slot["combined_total_axles"],
            "standalone_predicted_wear_mm": slot["standalone_predicted_wear_mm"],
            "combined_predicted_wear_mm": slot["combined_predicted_wear_mm"],
            "wear_limit_mm": slot["wear_limit_mm"],
            "standalone_within_limit": slot["standalone_within_limit"],
            "combined_within_limit": slot["combined_within_limit"],
            "approved_run_id": model["run_id"],
            "dataset_sha256": model["dataset_sha256"],
        }
        safe = {
            key: "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value
            for key, value in row.items()
        }
        writer.writerow(safe)
    return buffer.getvalue()
