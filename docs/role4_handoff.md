# Role 4 — Tools & Database integration handoff

The tool dispatcher implements the `docs/interfaces.md` contract for SQLite, validated tool schemas, `ok/data/error` responses and approval before application writes. Role 4 uses the Python standard library. The names and defaults below are the concrete Role 4 interface for team sign-off.

## Agent and frontend

Create a `ToolDispatcher` in trusted application setup and retain one instance per UI session across requests, reruns and human callbacks. Use `get_tool_schemas()` for independent copies of the model-facing declarations. `TOOLS` records each declaration’s `description`, `parameters` and server-side `requires_approval` flag. Treat this registry as read-only. With Google Gen AI, adapt each declaration using `FunctionDeclaration(name=..., description=..., parameters_json_schema=...)` and route model calls through `dispatch()` in the agent’s own tool loop. The application owns prompt/trace sanitization, provider calls and continuation. [Google Gen AI SDK function declarations](https://github.com/googleapis/python-genai#manually-declare-and-invoke-a-function-for-function-calling)

```python
from tools.registry import ToolDispatcher, get_tool_schemas

# During trusted session initialization
session_tools = ToolDispatcher()
model_schemas = get_tool_schemas()

# When the model proposes an operation
reply = session_tools.dispatch('delete_task', {'task_id': 1})
if reply['ok'] and reply['data']['status'] == 'awaiting_approval':
    pending = reply['data']['pending_action']
    preview = reply['data']['preview']
    # Retain pending and preview for the frontend and pause the loop here.

# From the trusted button callback with the session's retained action ID
# reply = session_tools.resolve_approval(action_id, user_clicked_approve)
```

The pending object contains `action_id`, `tool` and validated `arguments`. Pass that object to the shared agent/UI contract. Retain `preview` in trusted session state for display beside the arguments. It shows the current task for update/delete, the exact schedule for save, and is `None` for create. Route only a genuine human decision to `resolve_approval(action_id, approved)`, with a boolean supplied by the callback. Keep the resolver and the low-level database class out of the model-facing tool list. The callback supplies the action ID only, so displayed argument edits require a new request. Retain the instance that issued the ID. The module-level wrappers serve a single-session CLI and their first dispatch performs database setup if needed.

| Tool result | What the caller does |
|---|---|
| `ok=True`, read data, `error=None` | Add a sanitized result summary to the trace and continue the tool loop. |
| `ok=True`, `data.status='awaiting_approval'` | Pause and return the shared agent status `awaiting_approval` with `pending_action`. |
| `ok=True`, `data.status='completed'` after approval | Use `data.result` as the tool outcome and resume the workflow. |
| `ok=True`, `data.status='rejected'` | Record the rejection and report it in the resumed workflow. Task and schedule state stay unchanged. |
| `ok=False`, `data=None`, `error={code, message}` | Surface a safe error and choose a fallback or the shared terminal `error` status. A failed write or stale/expired approval needs a new request. |

## Tools

| Tool | Arguments | Successful data | Approval |
|---|---|---|---|
| `list_tasks`, `search_tasks` | Optional `query`, `priority`, `status`, `deadline_before`, `deadline_after` | Array of tasks | No |
| `get_task` | `task_id` | Task | No |
| `calculate_total_hours` | Same filters as `list_tasks` | `total_hours`, `total_minutes`, `task_count` | No |
| `propose_schedule` | `start_date`, optional `daily_hours=4`, `days=7` | `start_date`, `days`, `daily_hours`, daily `schedule`, `late_task_ids`, `unallocated`, `scheduled_minutes` | No |
| `create_task` | `title`, `deadline`, `priority`, `estimated_hours`, optional `status=pending` | Pending action, then created task | Yes |
| `update_task` | `task_id`, nonempty `changes` object of mutable task fields | Pending action, then updated task | Yes |
| `delete_task` | `task_id` | Pending action, then `deleted_task_id` | Yes |
| `save_schedule` | Same arguments as `propose_schedule` | Pending action, then `schedule_id` and saved schedule | Yes |

A task contains `id`, `title`, `deadline`, `priority`, `estimated_hours` and `status`. Use exact `YYYY-MM-DD` calendar dates. Priority is `high`, `medium` or `low`. Status is `pending`, `in_progress` or `completed`. IDs are positive integers. Integral floats from JSON decoders are accepted within the exact integer range of binary64. Titles and queries are trimmed after checking input lengths. Title search is a literal Unicode case-folded substring, with inclusive deadline bounds and combined filters. Totals include all statuses unless filtered. Estimated effort ranges from one minute to 168 hours in whole-minute increments. Use an hour value such as `1.25` for 75 minutes. Runtime validation checks calendar dates, whole minutes, combined bounds and valid text.

Scheduling sorts unfinished tasks by deadline, then priority, then ID. It fills 1–365 consecutive calendar days at a capacity of one minute to 24 hours per day and may split a task. The result shows allocated minutes after the deadline separately from minutes that did not fit in the horizon. Saved plans are snapshots. The calendar date and per-day allocation are the only time slots. A different `save_schedule` preview can result if tasks change after `propose_schedule`. Display the exact save preview. If the recomputed schedule differs at approval, the dispatcher rejects the write as `stale_approval`.

## Storage, approval and evaluation

The unset `TASKPILOT_DB` default is `data/tasks.db` under the repository. An explicit path or `TASKPILOT_DB` overrides it. Use a fresh temporary file for every independent benchmark case and the same initial records for the agent and baseline. `data/sample_tasks.json` supplies six synthetic student tasks dated around the project deadline. Seed rows load once per file as an administrative transaction. `ToolDispatcher(path, seed=False)` initializes an empty file-backed DB and `[]` is a valid empty seed. The dataset contains synthetic titles and estimates. The repository’s existing ignore rules cover the default database and SQLite sidecars.

The session token is single-use and expires after 15 minutes or when its dispatcher is lost on reset/restart. The callback must re-request approval on expiry. Revisions detect intervening task changes, and the schedule preview is compared inside the write transaction. Parallel decisions are protected by the session lock and SQLite transaction. Public tools use a single shared task dataset. Session scoping protects approval decisions, and the prototype assumes local trusted callers and does not implement user authentication or per-user records. Handle `OSError`, `ValueError` or `sqlite3.Error` from explicit construction in application setup. Operational failures from the dispatcher return `database_error`.

## Component tests and demonstration

Run from the repository root with `python -m unittest discover -s tests -p 'test_role4_tools.py' -v`. Use `python -m unittest discover -s tests -v` to include the existing agent scaffold test. `python -m tools.role4_demo` runs a rehearsal on a fresh temporary SQLite file. It filters priorities, totals pending work, generates a constrained plan, rejects a deletion and reads the unchanged task, approves an update, and handles an invalid date. Its approval decisions are scripted. See `docs/role4_report.md` for the report contribution, live-demo inputs and AI disclosures.
