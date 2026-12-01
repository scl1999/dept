CREATE SCHEMA llm_audit;
SET search_path TO llm_audit, pg_catalog;

CREATE DOMAIN nonnegative_bigint AS bigint CHECK (VALUE >= 0);
CREATE DOMAIN money_amount AS numeric(28, 12) CHECK (VALUE <> 'NaN'::numeric);
CREATE DOMAIN jsonb_object AS jsonb CHECK (jsonb_typeof(VALUE) = 'object');
CREATE DOMAIN jsonb_array AS jsonb CHECK (jsonb_typeof(VALUE) = 'array');
CREATE DOMAIN sha256_hex AS text CHECK (VALUE ~ '^[0-9a-f]{64}$');

CREATE TABLE llm (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    agent_key text NOT NULL CHECK (btrim(agent_key) <> ''),
    version integer NOT NULL CHECK (version >= 1),
    schema_version integer NOT NULL CHECK (schema_version >= 1),
    model_id text NOT NULL,
    api_endpoint text NOT NULL,
    yaml_path text NOT NULL,
    yaml_source text NOT NULL,
    yaml_sha256 sha256_hex NOT NULL,
    git_commit text NOT NULL,
    config jsonb_object NOT NULL,
    registered_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (agent_key, version),
    UNIQUE (agent_key, yaml_sha256)
);

CREATE TABLE fx_rates (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    gbp_per_usd numeric(20, 12) NOT NULL CHECK (gbp_per_usd > 0 AND gbp_per_usd <> 'NaN'::numeric),
    effective_at timestamptz NOT NULL,
    observed_at timestamptz NOT NULL,
    source text NOT NULL,
    source_ref text NOT NULL,
    UNIQUE (source, effective_at, observed_at)
);

CREATE TABLE eval_suites (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    suite_key text NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    git_commit text NOT NULL,
    manifest_path text NOT NULL,
    manifest_sha256 sha256_hex NOT NULL,
    scorer_version text NOT NULL,
    cases jsonb_array NOT NULL,
    scoring_config jsonb_object NOT NULL,
    gates jsonb_object NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (suite_key, version)
);

CREATE TABLE eval_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    llm_id bigint NOT NULL REFERENCES llm(id),
    suite_id uuid NOT NULL REFERENCES eval_suites(id),
    baseline_run_id uuid REFERENCES eval_runs(id),
    mode text NOT NULL CHECK (mode IN ('hermetic', 'live')),
    state text NOT NULL CHECK (state IN ('queued', 'running', 'completed', 'failed', 'aborted')),
    run_config jsonb_object NOT NULL,
    app_commit text NOT NULL,
    seed bigint,
    planned_count integer NOT NULL CHECK (planned_count > 0),
    passed_count integer NOT NULL DEFAULT 0 CHECK (passed_count >= 0),
    failed_count integer NOT NULL DEFAULT 0 CHECK (failed_count >= 0),
    error_count integer NOT NULL DEFAULT 0 CHECK (error_count >= 0),
    skipped_count integer NOT NULL DEFAULT 0 CHECK (skipped_count >= 0),
    accuracy_pct numeric(7, 4) GENERATED ALWAYS AS (
        CASE WHEN state = 'completed' THEN 100.0 * passed_count / planned_count END
    ) STORED,
    gate_result text CHECK (gate_result IN ('pass', 'fail')),
    gate_details jsonb_object,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    duration_ms nonnegative_bigint,
    CHECK (passed_count + failed_count + error_count + skipped_count <= planned_count),
    CHECK (state <> 'completed' OR (finished_at IS NOT NULL AND
        passed_count + failed_count + error_count + skipped_count = planned_count)),
    CHECK (gate_result IS NULL OR state = 'completed')
);

CREATE TABLE conversations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    eval_run_id uuid REFERENCES eval_runs(id),
    project_key text NOT NULL,
    environment text NOT NULL,
    purpose text NOT NULL CHECK (purpose IN ('application', 'eval')),
    subject_ref text,
    state text NOT NULL,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    duration_ms nonnegative_bigint,
    metadata jsonb_object NOT NULL DEFAULT '{}',
    UNIQUE (id, eval_run_id),
    CHECK ((purpose = 'eval') = (eval_run_id IS NOT NULL))
);

CREATE TABLE turns (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid NOT NULL REFERENCES conversations(id),
    turn_no integer NOT NULL CHECK (turn_no >= 1),
    trigger_key text NOT NULL,
    trace_id uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    trigger_kind text NOT NULL,
    state text NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    duration_ms nonnegative_bigint,
    queue_ms nonnegative_bigint,
    first_visible_output_ms nonnegative_bigint,
    stop_reason text,
    error jsonb,
    events jsonb_array NOT NULL DEFAULT '[]',
    UNIQUE (conversation_id, turn_no),
    UNIQUE (conversation_id, trigger_key),
    UNIQUE (id, conversation_id)
);

CREATE TABLE messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid NOT NULL REFERENCES conversations(id),
    turn_id uuid,
    message_no integer NOT NULL CHECK (message_no >= 1),
    role text NOT NULL CHECK (role IN ('system', 'developer', 'user', 'assistant', 'tool')),
    visibility text NOT NULL CHECK (visibility IN ('user', 'internal')),
    content jsonb,
    redaction_version text NOT NULL,
    expires_at timestamptz,
    purged_at timestamptz,
    provider_message_id text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conversation_id, message_no),
    FOREIGN KEY (turn_id, conversation_id) REFERENCES turns(id, conversation_id),
    CHECK (purged_at IS NULL OR content IS NULL)
);

CREATE TABLE agent_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    turn_id uuid NOT NULL REFERENCES turns(id),
    parent_run_id uuid,
    llm_id bigint NOT NULL REFERENCES llm(id),
    role text NOT NULL CHECK (role IN ('subject', 'judge', 'setup', 'helper')),
    app_commit text NOT NULL,
    state text NOT NULL,
    effective_config jsonb_object NOT NULL,
    context_decisions jsonb_object NOT NULL DEFAULT '{}',
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    duration_ms nonnegative_bigint,
    stop_reason text,
    error jsonb,
    UNIQUE (id, turn_id),
    FOREIGN KEY (parent_run_id, turn_id) REFERENCES agent_runs(id, turn_id),
    CHECK (parent_run_id IS DISTINCT FROM id)
);

CREATE TABLE llm_attempts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_run_id uuid NOT NULL REFERENCES agent_runs(id),
    call_id uuid NOT NULL,
    attempt_no integer NOT NULL CHECK (attempt_no >= 1),
    retry_reason text,
    state text NOT NULL,
    endpoint text NOT NULL,
    adapter_version text NOT NULL,
    requested_model text NOT NULL,
    served_model text,
    provider text,
    routing jsonb_object NOT NULL DEFAULT '{}',
    stream boolean NOT NULL,
    openrouter_request_id text,
    generation_id text,
    response_id text,
    upstream_id text,
    accounted_by_attempt_id uuid,
    request jsonb,
    response jsonb,
    error jsonb,
    payload_redaction_version text NOT NULL,
    payload_expires_at timestamptz,
    payload_purged_at timestamptz,
    http_status integer CHECK (http_status BETWEEN 100 AND 599),
    finish_reason text,
    queued_at timestamptz NOT NULL DEFAULT now(),
    sent_at timestamptz,
    finished_at timestamptz,
    queue_ms nonnegative_bigint,
    backoff_ms nonnegative_bigint,
    headers_ms nonnegative_bigint,
    first_output_ms nonnegative_bigint,
    duration_ms nonnegative_bigint,
    input_tokens nonnegative_bigint,
    output_tokens nonnegative_bigint,
    total_tokens nonnegative_bigint,
    reasoning_tokens nonnegative_bigint,
    cache_read_tokens nonnegative_bigint,
    cache_write_tokens nonnegative_bigint,
    estimated_input_tokens nonnegative_bigint,
    estimated_output_tokens nonnegative_bigint,
    usage_details jsonb_object NOT NULL DEFAULT '{}',
    usage_history jsonb_array NOT NULL DEFAULT '[]',
    cost_usd money_amount,
    cost_quality text NOT NULL DEFAULT 'unknown'
        CHECK (cost_quality IN ('reported', 'reconciled', 'estimated', 'no_charge', 'unknown')),
    fx_rate_id bigint REFERENCES fx_rates(id),
    cost_details jsonb_object NOT NULL DEFAULT '{}',
    cost_history jsonb_array NOT NULL DEFAULT '[]',
    reserved_usd money_amount CHECK (reserved_usd >= 0),
    reservation_released_at timestamptz,
    UNIQUE (agent_run_id, call_id, attempt_no),
    UNIQUE (id, generation_id),
    FOREIGN KEY (accounted_by_attempt_id, generation_id) REFERENCES llm_attempts(id, generation_id),
    CHECK (accounted_by_attempt_id IS NULL OR (generation_id IS NOT NULL AND accounted_by_attempt_id <> id)),
    CHECK ((cost_quality = 'unknown') = (cost_usd IS NULL)),
    CHECK (cost_quality <> 'no_charge' OR cost_usd = 0),
    CHECK (payload_purged_at IS NULL OR (request IS NULL AND response IS NULL AND error IS NULL))
);
CREATE UNIQUE INDEX llm_attempts_one_owner_per_generation ON llm_attempts(generation_id)
    WHERE generation_id IS NOT NULL AND accounted_by_attempt_id IS NULL;

CREATE TABLE tool_executions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_run_id uuid NOT NULL REFERENCES agent_runs(id),
    source_attempt_id uuid REFERENCES llm_attempts(id),
    invocation_key text NOT NULL,
    provider_tool_call_id text,
    attempt_no integer NOT NULL CHECK (attempt_no >= 1),
    idempotency_key text NOT NULL,
    tool_name text NOT NULL,
    tool_version text NOT NULL,
    origin text NOT NULL CHECK (origin IN ('model', 'agent', 'system', 'provider')),
    state text NOT NULL,
    policy_decision text,
    policy_reason text,
    arguments jsonb,
    result jsonb,
    error jsonb,
    payload_redaction_version text NOT NULL,
    payload_expires_at timestamptz,
    payload_purged_at timestamptz,
    external_request_id text,
    queued_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    queue_ms nonnegative_bigint,
    backoff_ms nonnegative_bigint,
    duration_ms nonnegative_bigint,
    cost_usd money_amount,
    cost_quality text NOT NULL DEFAULT 'unknown'
        CHECK (cost_quality IN ('reported', 'reconciled', 'estimated', 'no_charge', 'unknown')),
    fx_rate_id bigint REFERENCES fx_rates(id),
    cost_details jsonb_object NOT NULL DEFAULT '{}',
    cost_history jsonb_array NOT NULL DEFAULT '[]',
    reserved_usd money_amount CHECK (reserved_usd >= 0),
    reservation_released_at timestamptz,
    UNIQUE (agent_run_id, invocation_key, attempt_no),
    CHECK ((cost_quality = 'unknown') = (cost_usd IS NULL)),
    CHECK (cost_quality <> 'no_charge' OR cost_usd = 0),
    CHECK (payload_purged_at IS NULL OR (arguments IS NULL AND result IS NULL AND error IS NULL))
);

CREATE TABLE eval_trials (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    eval_run_id uuid NOT NULL REFERENCES eval_runs(id),
    case_key text NOT NULL,
    fixture_sha256 sha256_hex NOT NULL,
    trial_no integer NOT NULL CHECK (trial_no >= 1),
    conversation_id uuid UNIQUE,
    seed bigint,
    outcome text NOT NULL CHECK (outcome IN ('queued', 'running', 'passed', 'failed', 'error', 'skipped')),
    input jsonb,
    expected jsonb,
    actual jsonb,
    scores jsonb_array NOT NULL DEFAULT '[]',
    diagnostics jsonb,
    redaction_version text NOT NULL,
    payload_expires_at timestamptz,
    payload_purged_at timestamptz,
    reason_code text,
    started_at timestamptz,
    finished_at timestamptz,
    duration_ms nonnegative_bigint,
    UNIQUE (eval_run_id, case_key, trial_no),
    FOREIGN KEY (conversation_id, eval_run_id) REFERENCES conversations(id, eval_run_id),
    CHECK (payload_purged_at IS NULL OR (input IS NULL AND expected IS NULL AND actual IS NULL AND diagnostics IS NULL))
);

CREATE INDEX turns_conversation_idx ON turns(conversation_id);
CREATE INDEX agent_runs_turn_idx ON agent_runs(turn_id);
CREATE INDEX llm_attempts_run_idx ON llm_attempts(agent_run_id);
CREATE INDEX llm_attempts_sent_idx ON llm_attempts(sent_at);
CREATE INDEX tool_executions_run_idx ON tool_executions(agent_run_id);
CREATE INDEX conversations_eval_run_idx ON conversations(eval_run_id);
CREATE INDEX eval_runs_card_idx ON eval_runs(llm_id, created_at);

CREATE VIEW execution_cost_facts AS
SELECT r.turn_id, r.role AS agent_role, a.id AS execution_id, 'openrouter' AS kind,
       a.cost_quality, a.cost_usd,
       CASE WHEN a.cost_usd = 0 THEN 0::numeric ELSE a.cost_usd * f.gbp_per_usd END AS cost_gbp
FROM llm_attempts a JOIN agent_runs r ON r.id = a.agent_run_id
LEFT JOIN fx_rates f ON f.id = a.fx_rate_id
WHERE a.sent_at IS NOT NULL AND a.accounted_by_attempt_id IS NULL
UNION ALL
SELECT r.turn_id, r.role, e.id, 'tool', e.cost_quality, e.cost_usd,
       CASE WHEN e.cost_usd = 0 THEN 0::numeric ELSE e.cost_usd * f.gbp_per_usd END
FROM tool_executions e JOIN agent_runs r ON r.id = e.agent_run_id
LEFT JOIN fx_rates f ON f.id = e.fx_rate_id WHERE e.started_at IS NOT NULL;

CREATE VIEW turn_costs AS
SELECT t.id AS turn_id, t.conversation_id,
       sum(f.cost_usd) FILTER (WHERE f.kind = 'openrouter' AND f.cost_quality <> 'estimated') AS api_usd,
       sum(f.cost_gbp) FILTER (WHERE f.kind = 'openrouter' AND f.cost_quality <> 'estimated') AS api_gbp,
       sum(f.cost_usd) FILTER (WHERE f.kind = 'tool' AND f.cost_quality <> 'estimated') AS tool_usd,
       sum(f.cost_gbp) FILTER (WHERE f.kind = 'tool' AND f.cost_quality <> 'estimated') AS tool_gbp,
       sum(f.cost_usd) FILTER (WHERE f.cost_quality <> 'estimated') AS known_usd,
       sum(f.cost_gbp) FILTER (WHERE f.cost_quality <> 'estimated') AS known_gbp,
       sum(f.cost_usd) FILTER (WHERE f.cost_quality = 'estimated') AS estimated_usd,
       sum(f.cost_gbp) FILTER (WHERE f.cost_quality = 'estimated') AS estimated_gbp,
       count(f.execution_id) FILTER (WHERE f.cost_usd IS NULL) AS unknown_cost_count,
       count(f.execution_id) FILTER (WHERE f.cost_usd IS NOT NULL AND f.cost_gbp IS NULL) AS missing_fx_count,
       count(f.execution_id) FILTER (WHERE f.cost_quality = 'estimated') AS estimated_count
FROM turns t LEFT JOIN execution_cost_facts f ON f.turn_id = t.id
GROUP BY t.id, t.conversation_id;

CREATE VIEW conversation_costs AS
SELECT c.id AS conversation_id, c.eval_run_id, count(t.turn_id) AS turn_count,
       sum(t.api_usd) AS api_usd, sum(t.api_gbp) AS api_gbp,
       sum(t.tool_usd) AS tool_usd, sum(t.tool_gbp) AS tool_gbp,
       sum(t.known_usd) AS known_usd, sum(t.known_gbp) AS known_gbp,
       sum(t.estimated_usd) AS estimated_usd, sum(t.estimated_gbp) AS estimated_gbp,
       coalesce(sum(t.unknown_cost_count), 0) AS unknown_cost_count,
       coalesce(sum(t.missing_fx_count), 0) AS missing_fx_count,
       coalesce(sum(t.estimated_count), 0) AS estimated_count
FROM conversations c LEFT JOIN turn_costs t ON t.conversation_id = c.id
GROUP BY c.id, c.eval_run_id;

CREATE VIEW eval_run_costs AS
SELECT e.id AS eval_run_id, e.llm_id, e.suite_id, e.started_at, e.finished_at,
       e.planned_count, e.passed_count, e.failed_count, e.error_count, e.skipped_count,
       e.accuracy_pct, e.gate_result,
       sum(c.api_usd) AS api_usd, sum(c.api_gbp) AS api_gbp,
       sum(c.tool_usd) AS tool_usd, sum(c.tool_gbp) AS tool_gbp,
       sum(c.known_usd) AS known_usd, sum(c.known_gbp) AS known_gbp,
       sum(c.estimated_usd) AS estimated_usd, sum(c.estimated_gbp) AS estimated_gbp,
       coalesce(sum(c.unknown_cost_count), 0) AS unknown_cost_count,
       coalesce(sum(c.missing_fx_count), 0) AS missing_fx_count,
       coalesce(sum(c.estimated_count), 0) AS estimated_count
FROM eval_runs e LEFT JOIN conversation_costs c ON c.eval_run_id = e.id
GROUP BY e.id;

RESET search_path;
