"""DEMO ONLY: a fake agent for testing the UI before the real agent is ready.

It follows the same contract as agent/core.py (docs/interfaces.md), but it does NOT
call any LLM and does NOT write anything to the database. app.py uses it only when
TASKPILOT_UI_DEMO=1. Never use its output in the evaluation, the report or the video.
"""
import json
import time
import uuid
from pathlib import Path

import streamlit as st

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "sample_tasks.json"
# Like the real agent, keep the session (here: waiting actions) in st.session_state,
# so app.py's "Clear session" resets it the same way.
SESSION_KEY = "_taskpilot_demo_agent"


def _pending() -> dict:
    """action_id -> waiting action; removed when used, so it cannot be replayed."""
    return st.session_state.setdefault(SESSION_KEY, {})


def _load_tasks() -> list:
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _event(tool, arguments, result_summary, started, status="ok", error=None) -> dict:
    event = {
        "tool": tool,
        "arguments": arguments,
        "result_summary": result_summary,
        "status": status,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
    }
    if error:
        event["error"] = error
    return event


def _result(status, message, trace, pending_action=None, plan=None) -> dict:
    result = {"status": status, "message": "[DEMO] " + message, "trace": trace,
              "pending_action": pending_action}
    if plan:
        result["plan"] = plan
    return result


def _ask_approval(trace, tool, arguments, done_message, plan=None) -> dict:
    action_id = uuid.uuid4().hex
    _pending()[action_id] = {"tool": tool, "arguments": arguments, "done_message": done_message}
    trace.append({"tool": tool, "arguments": arguments,
                  "result_summary": "Not executed yet: waiting for human approval",
                  "status": "awaiting_approval", "elapsed_ms": 0})
    return _result("awaiting_approval", f"`{tool}` would change your data.", trace,
                   {"action_id": action_id, "tool": tool, "arguments": arguments}, plan)


def _title_from(request: str) -> str:
    # "Add a task: Finish SWE015 report, deadline ..." -> "Finish SWE015 report"
    return request.split(":", 1)[-1].split(",")[0].strip(" .'\"") or "New task"


def run_agent(request: str) -> dict:
    text = request.lower()
    tasks = _load_tasks()
    pending = [task for task in tasks if task.get("status") == "pending"]

    started = time.perf_counter()
    trace = [_event("list_tasks", {"status": "pending"}, f"{len(pending)} task(s) found", started)]

    if "fail" in text or "error" in text:  # lets you see how a tool failure looks
        started = time.perf_counter()
        trace.append(_event("calculate_total_hours", {"task_ids": "not-a-list"}, None, started,
                            status="error", error="task_ids must be a list of integers"))
        return _result("error", "A tool failed, so the task could not be finished.", trace)

    if "add" in text or "create" in text:
        arguments = {"title": _title_from(request), "deadline": "2026-12-06",
                     "priority": "high", "estimated_hours": 5}
        return _ask_approval(trace, "create_task", arguments, "Task created.")

    if "delete" in text or "remove" in text:
        target = next((t for t in tasks if t["title"].lower() in text), tasks[-1] if tasks else None)
        if target is None:
            return _result("error", "There is no task to delete.", trace)
        return _ask_approval(trace, "delete_task", {"task_id": target["id"]},
                             f"Task '{target['title']}' deleted.")

    if "plan" in text or "schedule" in text:
        plan = ["List pending tasks", "Calculate the total hours", "Propose a schedule",
                "Save the schedule (needs approval)"]
        started = time.perf_counter()
        hours = sum(task["estimated_hours"] for task in pending)
        trace.append(_event("calculate_total_hours", {"task_ids": [t["id"] for t in pending]},
                            f"{hours} hours", started))
        started = time.perf_counter()
        schedule = [{"task_id": t["id"], "day": t["deadline"], "hours": t["estimated_hours"]}
                    for t in sorted(pending, key=lambda t: t["deadline"])]
        trace.append(_event("propose_schedule", {"task_ids": [t["id"] for t in pending]},
                            schedule, started))
        return _ask_approval(trace, "save_schedule", {"schedule": schedule}, "Schedule saved.", plan)

    if "hour" in text or "total" in text:
        chosen = [t for t in pending if "high" not in text or t["priority"] == "high"]
        started = time.perf_counter()
        hours = sum(task["estimated_hours"] for task in chosen)
        trace.append(_event("calculate_total_hours", {"task_ids": [t["id"] for t in chosen]},
                            f"{hours} hours", started))
        return _result("completed", f"You need **{hours} hours** for these tasks.", trace)

    lines = "\n".join(f"- **{t['title']}**: due {t['deadline']}, {t['priority']} priority, "
                      f"{t['estimated_hours']} h"
                      for t in sorted(pending, key=lambda t: t["deadline"]))
    return _result("completed", "Your pending tasks:\n\n" + lines, trace)


def resolve_approval(action_id: str, approved: bool) -> dict:
    action = _pending().pop(action_id, None)
    if action is None:
        return _result("error", "Unknown or already used approval.", [])
    if not approved:
        return _result("completed", f"You rejected `{action['tool']}`. Nothing was changed.",
                       [{"tool": action["tool"], "arguments": action["arguments"],
                         "result_summary": "Rejected by the user, not executed",
                         "status": "rejected", "elapsed_ms": 0}])
    started = time.perf_counter()
    return _result("completed", action["done_message"] + " (demo: nothing was really written)",
                   [_event(action["tool"], action["arguments"], "Done (demo, no real write)", started)])
