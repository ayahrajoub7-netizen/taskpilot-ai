"""TaskPilot AI - Streamlit user interface.

Owner: Frontend / UI & Human-Approval (branch: feature/frontend).

Follows the Agent / UI contract in docs/interfaces.md:
    run_agent(request)                    -> {status, message, trace, pending_action}
    resolve_approval(action_id, approved) -> same shape, continues the same workflow

status is one of: completed, awaiting_approval, error (not_implemented while scaffolding).
When status is awaiting_approval, pending_action = {action_id, tool, arguments}
and the user must press Approve or Reject before anything is written.
"""
import json
import os
import time
from datetime import datetime

import streamlit as st

from config import API_KEY, MODEL_NAME  # importing config also loads .env

# TASKPILOT_UI_DEMO=1 swaps in a clearly labeled fake agent so the UI can be
# tested before the real agent is ready. It must stay OFF for evaluation and the video.
DEMO_MODE = os.getenv("TASKPILOT_UI_DEMO", "0") == "1"

if DEMO_MODE:
    import frontend.demo_agent as agent_module
else:
    import agent.core as agent_module

run_agent = agent_module.run_agent
resolve_approval = agent_module.resolve_approval
# The agent keeps its own session (history, pending approval, tool dispatcher) in
# st.session_state under this key. "Clear session" must remove it as well.
AGENT_SESSION_KEY = getattr(agent_module, "SESSION_KEY", None)


EXAMPLE_TASKS = [
    ("List my tasks", "Show my pending tasks ordered by deadline."),
    ("Total hours", "How many hours do I need for all my high-priority tasks?"),
    ("Add a task (needs approval)",
     "Add a task: Finish SWE015 report, deadline 2026-12-06, high priority, 5 hours."),
    ("Delete a task (needs approval)", "Delete the task 'Prepare presentation'."),
    ("Plan my week (difficult)",
     "Plan my week so I finish all pending tasks before Sunday, then save the schedule."),
]

# Final status of the whole request -> (icon, label, Streamlit box)
STATUS_STYLE = {
    "completed": ("✅", "Completed", st.success),
    "awaiting_approval": ("⏸️", "Waiting for your approval", st.warning),
    "error": ("❌", "Error", st.error),
    "not_implemented": ("🚧", "Not implemented yet", st.info),
}

# Status of a single tool call in the trace -> icon
EVENT_ICONS = {
    "ok": "✅", "success": "✅", "completed": "✅",
    "error": "❌", "failed": "❌",
    "awaiting_approval": "⏸️", "pending": "⏸️",
    "approved": "👍", "rejected": "🚫",
    "skipped": "⏭️", "fallback": "🔁",
}


# ---------------------------------------------------------------- helpers
def redact(text) -> str:
    """Never show the API key on screen, even inside an error message."""
    text = str(text)
    if API_KEY:
        text = text.replace(API_KEY, "***")
    return text


def pretty_json(value) -> str:
    try:
        return redact(json.dumps(value, indent=2, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        return redact(repr(value))


def field(event: dict, *names, default=None):
    """Read a trace field; accepts a few common key names (e.g. tool / tool_name)."""
    for name in names:
        if event.get(name) not in (None, ""):
            return event[name]
    return default


def normalize(result) -> dict:
    """Make sure the agent's answer has the shape the contract promises."""
    if not isinstance(result, dict):
        result = {"status": "error",
                  "message": f"Agent returned {type(result).__name__}, expected a dict."}
    trace = result.get("trace") or []
    if not isinstance(trace, list):
        trace = [trace]
    trace = [event if isinstance(event, dict) else {"tool": str(event)} for event in trace]
    return {
        "status": str(result.get("status") or "error").lower(),
        "message": redact(result.get("message") or ""),
        "trace": trace,
        "pending_action": result.get("pending_action") or None,
        "preview": result.get("preview"),   # current data that the pending action would change
        "usage": result.get("usage") or {}, # token counts for this request (cumulative)
        "plan": result.get("plan") or [],  # optional: high-level steps, if the agent sends them
    }


def call_agent(fn, *args):
    """Call run_agent / resolve_approval, measure the time, and never crash the page."""
    start = time.perf_counter()
    try:
        result = normalize(fn(*args))
    except NotImplementedError as exc:
        result = normalize({"status": "not_implemented",
                            "message": f"{fn.__name__}() is not implemented yet: {exc}"})
    except Exception as exc:  # show the problem instead of a red Streamlit crash
        result = normalize({"status": "error", "message": f"{type(exc).__name__}: {exc}"})
    return result, time.perf_counter() - start


def only_new_events(seen: list, trace: list) -> list:
    """resolve_approval may return the full trace or only the new steps; show each step once."""
    if seen and len(trace) >= len(seen) and trace[:len(seen)] == seen:
        return trace[len(seen):]
    return trace


def is_waiting(workflow) -> bool:
    return bool(workflow
                and workflow["last"]["status"] == "awaiting_approval"
                and workflow["last"]["pending_action"])


# ---------------------------------------------------------------- state
def init_state():
    st.session_state.setdefault("workflow", None)   # the request currently shown
    st.session_state.setdefault("history", [])      # summaries of finished requests
    st.session_state.setdefault("request_input", "")


def set_request(text: str):
    st.session_state.request_input = text


def clear_session():
    """Reset the UI *and* the agent session, so no old pending approval stays active."""
    st.session_state.workflow = None
    st.session_state.history = []
    st.session_state.request_input = ""
    if AGENT_SESSION_KEY:
        # Dropping the agent session also drops its tool dispatcher, which makes any
        # pending approval token invalid. The next request starts a fresh session.
        st.session_state.pop(AGENT_SESSION_KEY, None)


def add_result(workflow: dict, result: dict, seconds: float):
    new_events = only_new_events(workflow["seen"], result["trace"])
    workflow["seen"].extend(new_events)
    workflow["segments"].append(
        {"kind": "agent", "events": new_events, "plan": result["plan"], "seconds": seconds})
    workflow["agent_seconds"] += seconds
    workflow["last"] = result
    if not is_waiting(workflow):
        finish(workflow)


def total_tokens(result: dict):
    usage = result.get("usage") or {}
    return usage.get("total_tokens")


def finish(workflow: dict):
    decisions = [s for s in workflow["segments"] if s["kind"] == "decision"]
    st.session_state.history.insert(0, {
        "time": workflow["started"],
        "request": workflow["request"],
        "status": workflow["last"]["status"],
        "tool calls": len(workflow["seen"]),
        "agent time (s)": round(workflow["agent_seconds"], 2),
        "tokens": total_tokens(workflow["last"]),
        "approved": sum(1 for d in decisions if d["approved"]),
        "rejected": sum(1 for d in decisions if not d["approved"]),
    })


def start_workflow(request: str):
    workflow = {
        "request": request,
        "started": datetime.now().strftime("%H:%M:%S"),
        "segments": [],
        "seen": [],
        "agent_seconds": 0.0,
        "last": None,
    }
    st.session_state.workflow = workflow
    result, seconds = call_agent(run_agent, request)
    add_result(workflow, result, seconds)


def decide(approved: bool):
    """Human-approval step: send the user's decision back to the agent."""
    workflow = st.session_state.workflow
    if not is_waiting(workflow):
        return  # already decided: an approval can only be used once
    pending = workflow["last"]["pending_action"]
    workflow["segments"].append({
        "kind": "decision",
        "approved": approved,
        "tool": pending.get("tool", "unknown tool"),
        "time": datetime.now().strftime("%H:%M:%S"),
    })
    result, seconds = call_agent(resolve_approval, pending.get("action_id"), approved)
    add_result(workflow, result, seconds)


# ---------------------------------------------------------------- rendering
def render_event(number: int, event: dict):
    tool = field(event, "tool", "tool_name", "name", default="unknown tool")
    status = str(field(event, "status", default="")).lower()
    elapsed = field(event, "elapsed_ms")
    header = f"**Step {number} · `{tool}`** &nbsp; {EVENT_ICONS.get(status, '🔹')} {status}"
    if elapsed is not None:
        header += f" · {elapsed} ms"

    with st.container(border=True):
        st.markdown(header)
        args_col, result_col = st.columns(2)
        with args_col:
            st.caption("Arguments")
            st.code(pretty_json(field(event, "arguments", "args", "input", default={})),
                    language="json")
        with result_col:
            st.caption("Result")
            summary = field(event, "result_summary", "summary", "result", "output")
            if summary is None:
                st.write("—")
            elif isinstance(summary, (dict, list)):
                st.code(pretty_json(summary), language="json")
            else:
                st.write(redact(summary))
            error = field(event, "error")
            if error:
                st.error(redact(error))


def render_approval(pending: dict, preview=None):
    tool = pending.get("tool", "unknown tool")
    action_id = pending.get("action_id", "")
    with st.container(border=True):
        st.warning(f"⚠️ **Approval required.** The agent wants to run `{tool}`. "
                   "This changes your data, so nothing happens until you decide.")
        args_col, preview_col = st.columns(2)
        with args_col:
            st.caption("What the agent wants to do")
            st.code(pretty_json(pending.get("arguments", {})), language="json")
        with preview_col:
            if preview is not None:
                st.caption("Current data that will change")
                text = pretty_json(preview)
                if len(text) > 1500:  # long schedules: keep the buttons visible
                    with st.expander("Show preview"):
                        st.code(text, language="json")
                else:
                    st.code(text, language="json")
        approve_col, reject_col, _ = st.columns([1, 1, 6])
        if approve_col.button("✅ Approve", key=f"approve_{action_id}", type="primary"):
            with st.spinner("Running the approved action..."):
                decide(True)
            st.rerun()
        if reject_col.button("🚫 Reject", key=f"reject_{action_id}"):
            with st.spinner("Cancelling the action..."):
                decide(False)
            st.rerun()


def render_workflow(workflow: dict):
    st.subheader("Agent steps")
    st.markdown(f"**Task:** {workflow['request']}")

    step = 1
    for segment in workflow["segments"]:
        if segment["kind"] == "agent":
            if segment["plan"]:
                with st.expander("Agent plan", expanded=True):
                    for i, item in enumerate(segment["plan"], start=1):
                        st.markdown(f"{i}. {item}")
            for event in segment["events"]:
                render_event(step, event)
                step += 1
        elif segment["approved"]:
            st.success(f"👤 You **approved** `{segment['tool']}` at {segment['time']}.")
        else:
            st.info(f"👤 You **rejected** `{segment['tool']}` at {segment['time']}. "
                    "The action must not be executed.")
    if step == 1:
        st.caption("The agent did not call any tools.")

    last = workflow["last"]
    icon, label, box = STATUS_STYLE.get(last["status"], ("ℹ️", last["status"], st.info))
    box(f"{icon} **{label}**")
    if last["message"]:
        st.markdown(last["message"])

    if last["status"] == "awaiting_approval":
        if last["pending_action"]:
            render_approval(last["pending_action"], last["preview"])
        else:
            st.error("The agent is waiting for approval but did not send a pending_action.")

    decisions = sum(1 for s in workflow["segments"] if s["kind"] == "decision")
    tokens = total_tokens(last)
    columns = st.columns(4 if tokens is not None else 3)
    columns[0].metric("Tool calls", len(workflow["seen"]))
    columns[1].metric("Agent time", f"{workflow['agent_seconds']:.2f} s")
    columns[2].metric("Human decisions", decisions)
    if tokens is not None:
        columns[3].metric("Tokens used", f"{tokens:,}" if isinstance(tokens, int) else str(tokens))


# ---------------------------------------------------------------- page
st.set_page_config(page_title="TaskPilot AI", page_icon="🤖", layout="wide")
init_state()
waiting = is_waiting(st.session_state.workflow)

with st.sidebar:
    st.header("TaskPilot AI")
    st.caption(f"Model: `{MODEL_NAME}`")
    st.caption("API key: " + ("set ✅" if API_KEY else "missing ❌ (add it to .env)"))
    if DEMO_MODE:
        st.error("DEMO MODE: fake agent for UI testing only. "
                 "Never use these results in the report or the video.")
    st.divider()
    st.subheader("Example tasks")
    for label, text in EXAMPLE_TASKS:
        st.button(label, key=f"example_{label}", on_click=set_request, args=(text,),
                  disabled=waiting)
    st.divider()
    st.button("🗑️ Clear session", key="clear_session", on_click=clear_session)

st.title("🤖 TaskPilot AI")
st.caption("A tool-using LLM agent for student task management. "
           "Every step and tool call is shown below, and any change to your data "
           "waits for your approval.")
if DEMO_MODE:
    st.warning("🧪 Demo mode is ON: answers come from a fake agent (frontend/demo_agent.py), "
               "not from the LLM.")

request = st.text_area("What would you like to accomplish?", key="request_input", height=100,
                       placeholder="e.g. Add a task: Finish SWE015 report, deadline 2026-12-06",
                       disabled=waiting)
if waiting:
    st.caption("Approve or reject the pending action below before starting a new task.")

if st.button("▶️ Run agent", key="run_button", type="primary", disabled=waiting):
    if not request.strip():
        st.warning("Please type a task first.")
    else:
        with st.spinner("The agent is working..."):
            start_workflow(request.strip())
        st.rerun()

if st.session_state.workflow:
    st.divider()
    render_workflow(st.session_state.workflow)

if st.session_state.history:
    with st.expander(f"Session history ({len(st.session_state.history)})"):
        st.dataframe(st.session_state.history, hide_index=True)
