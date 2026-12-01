-- 封桥检修安排签发：绕行桥、巡检时段、获批模型注册表与封桥计划。
CREATE TABLE bridges (
    id uuid PRIMARY KEY,
    code text NOT NULL UNIQUE,
    name text NOT NULL,
    wear_limit_mm numeric(6,3) NOT NULL CHECK (wear_limit_mm BETWEEN 0.001 AND 35),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE inspection_slots (
    id uuid PRIMARY KEY,
    bridge_id uuid NOT NULL REFERENCES bridges(id),
    slot_code text NOT NULL,
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    baseline_axles integer NOT NULL CHECK (baseline_axles BETWEEN 100 AND 49000),
    travel_mm numeric(6,3) NOT NULL CHECK (travel_mm BETWEEN 0 AND 60),
    wet_hours numeric(6,3) NOT NULL CHECK (wet_hours BETWEEN 0 AND 300),
    age_days numeric(7,3) NOT NULL CHECK (age_days BETWEEN 1 AND 2500),
    UNIQUE (bridge_id, slot_code),
    CHECK (ends_at > starts_at)
);
CREATE SEQUENCE closure_sign_seq;
CREATE TABLE closure_plans (
    id uuid PRIMARY KEY,
    plan_no text NOT NULL UNIQUE,
    closed_bridge text NOT NULL,
    status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','issued','deferred')),
    request_key text,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    issued_by uuid REFERENCES users(id),
    signed_seq bigint,
    signed_at timestamptz,
    rescheduled_at timestamptz,
    attempts integer NOT NULL DEFAULT 0,
    decision jsonb,
    defer_reason text,
    UNIQUE (created_by, request_key),
    CHECK ((status='issued') = (signed_seq IS NOT NULL AND signed_at IS NOT NULL AND issued_by IS NOT NULL AND decision IS NOT NULL)),
    CHECK ((status='deferred') = (defer_reason IS NOT NULL)),
    CHECK (status='draft' OR decision IS NOT NULL)
);
CREATE TABLE plan_assignments (
    plan_id uuid NOT NULL REFERENCES closure_plans(id) ON DELETE CASCADE,
    slot_id uuid NOT NULL REFERENCES inspection_slots(id),
    added_axles integer NOT NULL CHECK (added_axles BETWEEN 0 AND 50000),
    PRIMARY KEY (plan_id, slot_id)
);
CREATE TABLE approved_models (
    id uuid PRIMARY KEY,
    run_id uuid NOT NULL UNIQUE REFERENCES runs(id),
    dataset_id uuid NOT NULL REFERENCES datasets(id),
    parameters jsonb NOT NULL,
    dataset_sha256 char(64) NOT NULL,
    activated_by uuid NOT NULL REFERENCES users(id),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);
