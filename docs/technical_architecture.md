# 4. Technical Architecture — TaskPilot AI

![TaskPilot architecture](architecture.png)

## 4.1 System overview
TaskPilot AI separates the Streamlit interface, core agent, tool dispatcher and SQLite storage. The Python application and database run locally; the language model is accessed via Google's cloud API using `google-genai` and the configured model `gemini-3.5-flash-lite`. The provider's internal numerical precision is not disclosed in our configuration and is not assumed. API credentials are loaded from environment variables and excluded from version control.

## 4.2 Agent and planning
`agent/core.py` receives natural-language requests via `run_agent(request)`. It supplies the model with registered JSON function schemas and retains model content and tool responses for subsequent planning iterations. Automatic tool execution is disabled. Calls are dispatched individually, including independent calls returned in one model response (not concurrent Python execution). Dependent calls use earlier tool results. Each workflow is bounded to 10 model planning iterations and 25 tool calls.

## 4.3 Tools and data
`ToolDispatcher` validates arguments and executes nine registered tools: `list_tasks`, `search_tasks`, `get_task`, `calculate_total_hours`, `propose_schedule`, `create_task`, `update_task`, `delete_task`, and `save_schedule`. The first five are read-only application operations; the last four require approval. SQLite stores task and schedule records. Tool results use the `ok`, `data`, `error` envelope.

## 4.4 Human approval and session state
Each Streamlit session retains an `AgentSession` and its dispatcher in `st.session_state`. A proposed write pauses the workflow and returns a pending action, validated arguments and a preview when available. The trusted UI calls `resolve_approval(action_id, approved)` on a human decision. The dispatcher binds approval to the original operation and arguments, enforces a 15-minute expiry and prevents replay. An approved operation resumes the model loop; rejection cancels the remaining workflow. Invalid IDs preserve the original pending action. Session isolation here concerns approvals, not separate per-user databases.

## 4.5 Reliability and monitoring
Transient model-request errors trigger at most three application-level attempts, with 1- and 2-second backoff and client recreation. Only model requests are retried, not already executed tools. If the workflow fails after approved operations, the fallback identifies those operations and advises checking database state. Structured traces include sanitized arguments, result summaries, statuses and tool execution times; they do not expose private model reasoning. Token counts are collected from API usage metadata where available. Tool execution time is not equivalent to end-to-end latency.

## 4.6 Verification and limitations
Manual live tests exercised reads, filtering, totals, sequential search/retrieve, schedule generation, create/update/delete, save schedule, approval/rejection, invalid IDs, replay protection and missing tasks. Independent database reads verified task creation, update, rejected deletion and approved deletion. The initial nine mocked core-agent tests passed in 0.124 seconds. After merging the tools branch and replacing the obsolete scaffold test, the local combined suite displayed 50 successful test cases in 2.806 seconds (9 agent unit tests, 38 tools tests, 3 interface tests). These are development checks, not the application benchmark success rate. The new live functional test script is intended for reproducibility and must be run before claiming its results. Full merged Streamlit rerun behavior remains to be verified. Transient API failures were observed during development; the retry mechanism was tested using simulated failures and recovery.

## References and AI disclosure
- [Google Gen AI SDK](https://github.com/googleapis/python-genai)
- [Gemini function calling](https://ai.google.dev/gemini-api/docs/function-calling)
- [Streamlit session state](https://docs.streamlit.io/develop/api-reference/caching-and-state/st.session_state)
- ChatGPT assisted code generation, debugging, testing, diagram creation and documentation; verification used manual live tests, database state checks and automated unit tests. Contributor: Nazlı Şahinoğlu.
