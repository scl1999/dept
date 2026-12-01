CREATE FUNCTION llm_audit.reject_registry_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Registered model cards and evaluation suites are immutable';
END;
$$;
CREATE TRIGGER immutable_llm BEFORE UPDATE OR DELETE ON llm_audit.llm
FOR EACH ROW EXECUTE FUNCTION llm_audit.reject_registry_mutation();
CREATE TRIGGER immutable_eval_suite BEFORE UPDATE OR DELETE ON llm_audit.eval_suites
FOR EACH ROW EXECUTE FUNCTION llm_audit.reject_registry_mutation();

ALTER TABLE llm_audit.llm_attempts ADD CONSTRAINT attempt_with_run UNIQUE(id, agent_run_id);
ALTER TABLE llm_audit.tool_executions ADD CONSTRAINT tool_same_run_attempt
    FOREIGN KEY (source_attempt_id, agent_run_id) REFERENCES llm_audit.llm_attempts(id, agent_run_id);

CREATE VIEW visibility.scan_spend AS
SELECT c.scan_id, count(*) AS dispatched,
       count(*) FILTER (WHERE a.attempt_no > 1) AS retries,
       count(*) FILTER (WHERE a.cost_usd IS NULL AND a.accounted_by_attempt_id IS NULL) AS missing_cost,
       count(*) FILTER (WHERE a.cost_usd > 0 AND a.fx_rate_id IS NULL AND a.accounted_by_attempt_id IS NULL) AS missing_fx,
       sum(a.cost_usd) FILTER (WHERE a.cost_quality IN ('reported','reconciled','no_charge')
                                AND a.accounted_by_attempt_id IS NULL) AS confirmed_usd,
       sum(a.cost_usd * f.gbp_per_usd) FILTER (WHERE a.cost_quality IN ('reported','reconciled')
                                             AND a.accounted_by_attempt_id IS NULL) AS confirmed_gbp,
       sum(a.cost_usd) FILTER (WHERE a.cost_quality = 'estimated' AND a.accounted_by_attempt_id IS NULL) AS estimated_usd,
       sum(a.input_tokens) AS input_tokens, sum(a.output_tokens) AS output_tokens,
       count(a.duration_ms) AS latency_samples,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY a.duration_ms) AS p50_ms,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY a.duration_ms) AS p95_ms
FROM visibility.cell c JOIN llm_audit.agent_runs r ON r.turn_id = c.turn_id
JOIN llm_audit.llm_attempts a ON a.agent_run_id = r.id AND a.sent_at IS NOT NULL
LEFT JOIN llm_audit.fx_rates f ON f.id = a.fx_rate_id
GROUP BY c.scan_id;
