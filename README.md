# TaskPilot AI
SWE015 final project — Group 14 — Topic 2: Tool-Using LLM Agent.

Proposed domain: student task management and workflow automation. This is a starter scaffold, not a completed LLM application.

## Setup (Windows PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```
Set the agreed model and API key locally in `.env`; never commit it. Provider SDK will be added when the team chooses a provider.

## Run
```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## Tests
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```
The initial test covers only the scaffold, not LLM behavior.

## Collaboration
See docs/interfaces.md. Work on separate branches; open pull requests to main. Team leader reviews integration.
