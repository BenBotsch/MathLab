// Test fixtures for API responses. The server always sends the counters of these views, so the
// generated types (F-26.12) require them; a test names only the values it cares about.

import type { MetricsView, RunMetrics } from "./api";

export function metricsView(over: Partial<MetricsView> = {}): MetricsView {
  return {
    events_by_type: {},
    failures_by_code: {},
    model_calls_used: 0,
    runtime_seconds_used: 0,
    steps_proposed: 0,
    steps_rejected: 0,
    steps_verified: 0,
    ...over,
  };
}

export function runMetrics(over: Partial<RunMetrics> = {}): RunMetrics {
  return {
    agents_active: 0,
    agents_completed: 0,
    attempts_without_token_count: 0,
    calls_without_token_count: 0,
    checks: 0,
    failed_checks: 0,
    failures_by_class: {},
    open_obligations: 0,
    proof_attempts: 0,
    retries: 0,
    search_branches: 0,
    tokens_used: 0,
    usage_by_agent: {},
    verified_lemmas: 0,
    verified_proofs: 0,
    ...over,
  };
}
