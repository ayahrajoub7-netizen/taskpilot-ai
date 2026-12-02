# Report Section 5 — Implementation and Results

## Tools and data

TaskPilot AI exposes nine Python tools for listing, retrieving, searching, creating, updating and deleting tasks, calculating estimated work, proposing schedules and saving schedules. The tool layer validates structured arguments and returns `ok`, `data` and `error` for the agent to consume. Each task has an ID, title, deadline, priority, estimated hours and status. The database stores effort as integer minutes for exact arithmetic and presents hours at the tool boundary. SQLite provides persistent data, parameterized queries and transactions without a separate server or additional Python dependencies.

The startup dataset is `data/sample_tasks.json` in the TaskPilot AI repository. It contains six synthetic records based on student project activities and dates. It uses no external or personal data. The application loads these rows once into a fresh database, and subsequent openings preserve edits and deletions. Search uses literal Unicode case-folded title matching and combines it with inclusive date, priority and status filters.

The scheduler allocates unfinished tasks by earliest deadline, then highest priority, then task ID. It splits work when necessary, stays within daily capacity and reports work placed after its deadline and work that does not fit. It uses consecutive calendar days and has no calendar, time-of-day or dependency inputs. Approved schedules persist as snapshots.

Every application write first returns a pending action. The dispatcher retains the exact arguments and a one-use token tied to its session for up to 15 minutes. The trusted human callback can approve or reject. Rejection preserves the records. Before an approved write, the dispatcher checks the task revision or the exact schedule preview for intervening changes. The local prototype shares one task dataset. The frontend supplies the genuine human decision and the agent pauses and resumes the workflow.

### Component verification

The Role 4 suite passed 38 of 38 tests on Python 3.14.2 and Python 3.9.6. Full discovery passed 39 of 39 on both, including the original scaffold test. Tests use fresh temporary SQLite files and cover persisted CRUD and saved schedules, input validation, initialization and rollback, approval decisions and expiry, conflicts, and JSON-serializable results. One deterministic test checks per-task minute conservation, capacity and lateness across 60 generated schedules. Reproduce with `python -m unittest discover -s tests -v`. The agent and UI in the inspected checkout use scaffold code. The team evaluation must supply measured end-to-end task success, latency and cost.

### AI usage entries for the team statement

| Tool | What it was used for | Part of project | Team member | How output was checked |
|---|---|---|---|---|
| ChatGPT | Drafted the supplied SQLite tools, validation, approval logic, sample data, tests and documentation | Role 4 — Tools & Database | Role 4 engineer | Codex compared the patch, ZIP and checkout, read the assignment and interfaces, and ran the supplied suite before editing. |
| OpenAI Codex | Audited and corrected the tool layer, added regression checks and revised the documentation and demo instructions | Role 4 — Tools & Database | Role 4 engineer | Codex independently executed full discovery under two Python versions, inspected persisted and rejected operations, ran the CLI rehearsal and reviewed the Git diff. Student review and walkthrough are pending. |

### Tools and data demo contribution

Rehearse from the repository root with `python -m tools.role4_demo`. In the fresh seeded run, the pending filter returned 480 estimated minutes. A two-day plan at three hours per day allocated 360 minutes and reported 210 unallocated minutes among all unfinished tasks. The rehearsal rejected deletion of task 1 and retrieved it in its original state. It then approved an update and showed an invalid calendar date error.

For the team’s live recording, start with fresh sample data and use the integrated UI with new user input. Ask “Starting December 3, 2026, plan my unfinished tasks for two days with three hours per day.” Show the tool trace and highlight the unallocated work. For the difficult case, ask “Delete Review lecture notes,” reject the confirmation, then retrieve that task and show that it remains pending. Say “The tools read and write SQLite. The scheduler allocates work in minutes and reports anything it cannot fit. The deletion remains a proposal until a human approves it.”
