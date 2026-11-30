# Shared interfaces (proposed)

- Leader (`integration`): configuration, dependencies, repository, integration and fresh setup verification; report 1 and 8.
- Frontend (`feature/frontend`): app.py, input, trace, approval controls; report 4 (UI), 7.
- Agent (`feature/agent`): agent/core.py, actual function calling, bounded tool loop, errors, fallback and architecture; report 4.
- Tools (`feature/tools`): tools/ and data/, SQLite, validated tool schemas, sample data and tests; report 5 (tools).
- Baseline (`feature/baseline`): baseline/, same-model no-tool comparison, at least five verified papers and three alternative approaches; report 2 and 3.
- Evaluation (`feature/evaluation`): evaluation/, reproducible tests, real metrics, value and AI usage; report 5 (results), 6, 9.

## Agent / UI contract
`run_agent(request: str) -> dict` returns status (completed, awaiting_approval, error), message, trace (list of structured tool events), pending_action (null or object with action_id, tool, arguments). The scaffold additionally uses not_implemented. `resolve_approval(action_id: str, approved: bool) -> dict` resumes the same workflow. The agent engineer must implement session-scoped pending actions and continuation, coordinating with frontend.

Trace events contain tool name, sanitized arguments, result summary, status and elapsed_ms; do not expose private model reasoning or secrets.

## Tool contract
Tools return dictionaries with ok, data, error. Tool schemas specify arguments and whether approval is required. The dispatcher enforces approval before all database writes, binds approval to the exact arguments and prevents replay. No writes on rejection. Use parameterized SQL.

Proposed task fields: id, title, deadline (ISO date), priority, estimated_hours, status. Finalize schemas together before parallel implementation.

## Evaluation
Use the same seeded database and equivalent task information for agent and baseline. Define success using actual outputs/state changes, not self-reported success. Record token usage, pricing assumptions and latency.

## AI disclosure
Record AI assistance, team member, component and verification method as work proceeds. This scaffold was generated with ChatGPT and requires team review.
