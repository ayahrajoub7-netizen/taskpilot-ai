# TaskPilot AI

**SWE015 – Introduction to Large Language Models | Group 14 | Topic 2: Tool-Using LLM Agent**

TaskPilot AI is a student task management and workflow automation application. Students can describe a goal in natural language, retrieve and organize tasks, calculate workloads, and generate study schedules. Unlike a text-only chatbot, TaskPilot uses validated Python tools to interact with persistent SQLite data. Operations that change task or schedule records require explicit human approval.

## Features

- Natural-language task retrieval, search and filtering.
- Task creation, updates and deletion with human approval.
- Deterministic working-hours calculations and schedule proposals.
- Multi-step tool execution with visible arguments, results and statuses.
- Approval previews, rejection handling and session clearing.
- Token usage, agent execution time and human-decision counters.
- Bounded execution and transient API error handling.

## Architecture

![TaskPilot AI architecture](docs/architecture.png)

The Streamlit interface passes a user request to the core agent. The agent uses Google's Gemini API (`gemini-3.5-flash-lite`) to select tools and interpret their results. Python validates and dispatches calls to SQLite, then returns structured results to the agent and interface. The interface, tools and database run locally; model inference runs on Google's cloud service. Model precision is not specified by our API configuration.

See [technical architecture](docs/technical_architecture.md) and [tool interfaces](docs/interfaces.md) for details.

### Registered tools

| Tool | Purpose | Approval required |
| --- | --- | --- |
| `list_tasks` | Retrieve and filter tasks | No |
| `search_tasks` | Search task records | No |
| `get_task` | Retrieve a task by ID | No |
| `calculate_total_hours` | Calculate workload | No |
| `propose_schedule` | Generate a schedule without saving | No |
| `create_task` | Create a task | Yes |
| `update_task` | Modify a task | Yes |
| `delete_task` | Delete a task | Yes |
| `save_schedule` | Persist a schedule | Yes |

## Getting started (Windows PowerShell)

Prerequisites: Git, Python 3.11 (the tested development version), internet access, repository access and a Gemini API key. The repository is private during development; authorized collaborators can clone it.

### 1. Clone the repository

```powershell
git clone -b integration https://github.com/ayahrajoub7-netizen/taskpilot-ai.git
cd taskpilot-ai
```

The `integration` branch contains the current working application. The final submission will use the reviewed release on `main`.

### 2. Install dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

### 3. Configure your environment

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Create your own [Gemini API key](https://aistudio.google.com/apikey), then edit `.env`:

```dotenv
LLM_API_KEY=YOUR_PRIVATE_API_KEY
LLM_MODEL=gemini-3.5-flash-lite
TASKPILOT_DB=data/tasks.db
```

Never commit real API keys. `.env`, virtual environments and SQLite database files are excluded through `.gitignore`. The database initializes automatically and loads the sample tasks from `data/sample_tasks.json` on first initialization. Keep `TASKPILOT_UI_DEMO` unset or set to `0` for real Gemini execution; demo mode uses a fake agent and must not be used for benchmarking.

## Run the application

From the repository root, after setup, use this single command:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the local address printed by Streamlit (normally http://localhost:8501). Enter a request and select **Run agent**. Review the tool trace and, for write operations, choose **Approve** or **Reject**.

### Example requests

- Show my pending tasks ordered by deadline.
- How many hours do I need for all my high-priority tasks?
- Create a high-priority task called Prepare demo, due 2026-12-06, estimated at 2 hours.
- Show me task with ID 1.
- Propose a four-day schedule starting on 2026-12-04, with four hours per day, without saving it.

Dates in these examples reflect the development period; change them for later demonstrations. Verify IDs before approving modifications. Clear Session is intended to clear conversation and pending approval state, not stored tasks.

## Testing

Run the automated suite:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The integrated development run on 4 December 2026 (commit `ce8e0fb`) reported `Ran 58 tests in 3.288s` and `OK (skipped=1)`. The live API test class is intentionally skipped during ordinary discovery. These are development checks, not benchmark accuracy.

Run the opt-in live Gemini integration tests separately:

```powershell
.\.venv\Scripts\python.exe tests/test_agent_functional.py
```

This script requires a valid key and uses a temporary database. Live results can vary with model behavior, API availability and quota.

### Preliminary live interface observations

| Request / operation | Observed result | Agent time | Tokens |
| --- | --- | ---: | ---: |
| List pending tasks | Four records returned | 2.23 s | 3,466 |
| High-priority hours | Tool returned 4 hours across 3 tasks | 1.15 s | 3,168 |
| Retrieve task ID 8 | Newly created record returned | 7.64 s | 3,213 |
| Propose and approve schedule | Workflow reported completed; deadline interpretation incorrect | 2.38 s | 6,062 |

These figures are from manual development screenshots, not a controlled benchmark. The displayed agent time and token totals are UI metrics; they should not be confused with individual tool execution time or API billing. Final comparative results remain pending.

## Evaluation plan

The evaluation compares the tool-using agent with a text-only Gemini baseline on the team's 18-prompt test set. The primary comparison uses the same model (`gemini-3.5-flash-lite`) without tools, persistent task storage or enforced write approval. An additional model comparison may be included if completed. Record correctness, latency, token usage, approval outcomes and failures under documented test conditions. Baseline and benchmark integration are in progress; no final success rate or cost claim is made here.

For controlled tests, choose a separate, unused database path in `.env` (for example `data/evaluation.db`) before launching the app, and follow the agreed benchmark initialization protocol. Do not delete an existing database to reset a test.

## Project structure

```text
taskpilot-ai/
├── agent/           # LLM orchestration and approval handling
├── frontend/        # UI support and offline demo agent
├── tools/           # Validated tools and SQLite storage
├── data/            # Sample task data; local database generated at runtime
├── baseline/        # Baseline integration (in progress)
├── evaluation/      # Benchmark integration (in progress)
├── docs/            # Architecture and interface documentation
├── tests/           # Automated and opt-in live tests
├── app.py           # Streamlit entry point
├── config.py        # Environment configuration
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

## Team responsibilities

| Role | Technical ownership |
| --- | --- |
| Team leader and integration | Repository, configuration, component integration and verification |
| Frontend engineer | Streamlit UI, approval controls and frontend tests |
| Core agent engineer | Gemini function calling, planning, retries and agent tests |
| Tools and database engineer | SQLite, validated tools and dispatcher tests |
| Baseline and literature engineer | Text-only baseline and alternative-method research |
| Evaluation engineer | Benchmark protocol, metrics and comparative results |

## Limitations and development status

- Internet connectivity and Gemini quota are required for real inference. API failures and rate limits can interrupt workflows.
- Relative date interpretation and schedule feasibility need improvement: a request to finish before Sunday produced a schedule through Monday, 7 December 2026, which the model incorrectly called Sunday.
- One development run displayed a duplicate/no-pending-approval error after task creation; a subsequent retrieval confirmed the created task. A later disappearance of that record remains unexplained. Rejection and clearing preserved a different task on retest. These observations require further investigation before release.
- Approval tokens are session-bound and expire after 15 minutes; the agent limits planning to 10 iterations and 25 tool calls. These safeguards are not a guarantee against every possible failure.
- Local SQLite storage is not an authenticated multi-user data store. Requests and relevant tool outputs can be sent to the external model service; avoid sensitive data.
- The final baseline, evaluation results and release verification are pending.

## References and AI assistance

- [Google Gen AI SDK](https://github.com/googleapis/python-genai)
- [Gemini function calling](https://ai.google.dev/gemini-api/docs/function-calling)
- [Streamlit documentation](https://docs.streamlit.io/)
- [Python SQLite documentation](https://docs.python.org/3/library/sqlite3.html)

AI tools assisted project development and documentation, including drafting this README. The team is responsible for checking the code, measurements and references. Detailed AI usage disclosures belong in the final report and presentation.
