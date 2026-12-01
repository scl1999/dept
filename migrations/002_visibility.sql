CREATE SCHEMA visibility;
CREATE TABLE visibility.scan (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    label text NOT NULL,
    mode text NOT NULL CHECK (mode IN ('live','surface','demo')),
    plan_hash text NOT NULL,
    plan jsonb NOT NULL CHECK (jsonb_typeof(plan) = 'object'),
    budget numeric(12,4) NOT NULL CHECK (budget >= 0),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE visibility.cell (
    scan_id uuid NOT NULL REFERENCES visibility.scan(id),
    prompt_key text NOT NULL,
    model_key text NOT NULL,
    repeat_no integer NOT NULL CHECK (repeat_no > 0),
    state text NOT NULL CHECK (state IN ('pending','running','complete','failed','unavailable','interrupted')),
    turn_id uuid REFERENCES llm_audit.turns(id),
    result jsonb CHECK (jsonb_typeof(result) = 'object'),
    started_at timestamptz,
    finished_at timestamptz,
    PRIMARY KEY (scan_id, prompt_key, model_key, repeat_no)
);
CREATE TABLE visibility.catalog (
    url text PRIMARY KEY,
    page jsonb NOT NULL CHECK (jsonb_typeof(page) = 'object'),
    seen_at timestamptz NOT NULL DEFAULT now()
);
