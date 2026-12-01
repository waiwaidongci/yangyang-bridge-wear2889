CREATE INDEX slots_bridge ON inspection_slots (bridge_id);
CREATE INDEX assignments_slot ON plan_assignments (slot_id);
CREATE INDEX assignments_plan ON plan_assignments (plan_id);
CREATE INDEX plans_status_recent ON closure_plans (status, created_at DESC, id DESC);
CREATE UNIQUE INDEX approved_model_single_active ON approved_models (active) WHERE active;
CREATE INDEX approved_model_run ON approved_models (run_id);
