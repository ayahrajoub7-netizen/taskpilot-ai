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

Prerequisites: Git, Python 3.11 recommended, internet access, repository access and a Gemini API key. The repository is private during development; authorized collaborators can clone it.

### 1. Clone the repository

```powershell
git clone https://github.com/ayahrajoub7-netizen/taskpilot-ai.git
cd taskpilot-ai
```

The submission is intended to run from `main` after the release merge. During pre-release verification, use `git switch integration`.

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

The latest recorded full local development run after baseline integration reported 65 tests, 64 passed, one intentional skip, and no failures or errors. The skip is the opt-in live API class. Run discovery again on the release checkout before submission.

Run the live Gemini integration checks separately:

```powershell
.\.venv\Scripts\python.exe tests/test_agent_functional.py
```

The script uses a temporary database and requires a valid API key. Results can vary with model behavior, quota and API availability.

## Baseline and evaluation

The main baseline uses the same Gemini model as TaskPilot without tools, persistent task storage or enforced approval. The additional Flash baseline uses a different model. From the repository root:

```powershell
.\.venv\Scripts\python.exe baseline/gemini_baseline.py -m gemini-3.5-flash-lite -q "What is 3 hours plus 45 minutes?"
```

To repeat the benchmark (consumes API quota; new results may differ):

```powershell
.\.venv\Scripts\python.exe baseline/gemini_baseline.py --testset baseline/data/TaskPilot_Test_Set_FOR_GROUP.xlsx -m gemini-3.5-flash-lite -o baseline/results
.\.venv\Scripts\python.exe baseline/gemini_baseline.py --testset baseline/data/TaskPilot_Test_Set_FOR_GROUP.xlsx -m gemini-3.5-flash -o baseline/results
```

See [baseline instructions](baseline/README.md), [planned test conditions](baseline/TEST_CONDITIONS.md), [raw baseline results](baseline/results/) and [evaluation evidence](evaluation/).

### Recorded benchmark results

| Metric | TaskPilot (Flash-Lite) | Flash-Lite baseline | Flash baseline |
| --- | ---: | ---: | ---: |
| Tasks passed | 16/18 | 11/18 | 11/18 |
| Success rate | 88.9% | 61.1% | 61.1% |
| Mean reported response time | 7.61 s | 1.57 s | 2.55 s |
| Average recorded tokens per prompt | 3,806 | 1,323 | 6,092 |
| Estimated paid-tier cost per prompt | $0.0017 | $0.0006 | $0.0128 |

The evaluation recorded five more passed tasks for TaskPilot, a 27.8 percentage-point improvement over either baseline. TaskPilot had higher reported latency than both baselines. The advantage observed was persistent task management, validated execution and enforced human approval, not speed.

These results come from the team's recorded December 2026 evaluation, not a new run of the final release. Agent latency, tokens and cost cover only tasks 5–18 (14 tasks); baseline latency covers 18 initial prompts, while baseline token and cost totals also include four follow-ups. Starting task data differed (six additional sample records for the agent); the archived agent configuration uses temperature 0.1 and baseline 0.0. The exact agent commit tested was not recorded. Cost is estimated using the evaluation's assumed paid-tier prices and estimated agent input/output split; it is not an actual charge. These differences limit causal and direct efficiency comparisons. See the evaluation workbook and report for the recorded scoring and failure cases.

For release checks, use a separate new database file via the `TASKPILOT_DB` environment variable; do not delete or overwrite existing task data.

## Project structure

```text
taskpilot-ai/
├── agent/           # LLM orchestration and approval handling
├── frontend/        # UI support and offline demo agent
├── tools/           # Validated tools and SQLite storage
├── data/            # Sample task data; local database generated at runtime
├── baseline/        # Baseline CLI and benchmark evidence
├── evaluation/      # Evaluation workbook and report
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
- The scheduling deadline correction in `bce82e7` adds deterministic calendar constraints and reports unfinished workload without silently extending the requested deadline. Development retesting confirmed the corrected two-day schedule. Incorrect weekday labels can still occur in generated summaries; the evaluation also recorded failures on an exclusive deadline filter and a 9 AM–5 PM capacity request.
- One development run displayed a duplicate/no-pending-approval error after task creation; a subsequent retrieval confirmed the created task. A later disappearance of that record remains unexplained. Rejection and clearing preserved a different task on retest. These observations require further investigation before release.
- Approval tokens are session-bound and expire after 15 minutes; the agent limits planning to 10 iterations and 25 tool calls. These safeguards are not a guarantee against every possible failure.
- Local SQLite storage is not an authenticated multi-user data store. Requests and relevant tool outputs can be sent to the external model service; avoid sensitive data.
- Benchmark coverage and comparability are limited as described above. Fresh installation and final release verification must be completed on the submission checkout.

## References and AI assistance

- [Google Gen AI SDK](https://github.com/googleapis/python-genai)
- [Gemini function calling](https://ai.google.dev/gemini-api/docs/function-calling)
- [Streamlit documentation](https://docs.streamlit.io/)
- [Python SQLite documentation](https://docs.python.org/3/library/sqlite3.html)

AI tools assisted project development and documentation, including drafting this README. The team is responsible for checking the code, measurements and references. Detailed AI usage disclosures belong in the final report and presentation.
