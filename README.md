# TaskPilot AI: Gemini Baseline

A plain Gemini chatbot used as the **baseline** for comparing a normal AI chatbot with the TaskPilot agent.
It has no tools, no task database and no approval step on purpose.
For every prompt it records the **answer, response time, input/output/thinking tokens and estimated cost**.

## Setup

1. Install Python 3.9+ and the packages:
   ```
   pip install -r requirements.txt
   ```
2. Set the project's API key variable `LLM_API_KEY` (free key: https://aistudio.google.com/apikey), either:
   - in a `.env` file (copy `.env.example` to `.env` and fill it in; `.env` is git-ignored), or
   - as an environment variable: `set LLM_API_KEY=...` (Windows cmd), `$env:LLM_API_KEY="..."` (PowerShell), `export LLM_API_KEY=...` (macOS/Linux).

   Optional: `LLM_MODEL` sets the default model (default `gemini-3.5-flash-lite`).

## Run the group test set

```
# Main comparison run: Gemini 3.5 Flash-Lite (the project's model)
python gemini_baseline.py --testset data/TaskPilot_Test_Set_FOR_GROUP.xlsx

# Additional comparison run: Gemini 3.5 Flash
python gemini_baseline.py --testset data/TaskPilot_Test_Set_FOR_GROUP.xlsx -m gemini-3.5-flash
```

- The 18 prompts are read from the "Prompt (copy exactly)" column and sent **exactly as written**, in order.
- Each answer is printed with its response time and token counts, then a summary (median/average time, total tokens, estimated cost).
- Results are saved **per model**, so the two runs stay separate:
  ```
  results/gemini-3.5-flash-lite/baseline_gemini-3.5-flash-lite_<timestamp>.xlsx  (+ .csv, .json)
  results/gemini-3.5-flash/baseline_gemini-3.5-flash_<timestamp>.xlsx            (+ .csv, .json)
  ```
  The Excel file has a **Results** sheet (prompt, answer, time, tokens, cost, follow-up, empty Pass?/Notes columns) and a **Summary** sheet (median/average time, token totals, cost).

### Tokens and cost
Token counts come from the API's `usage_metadata`: `input_tokens` (prompt, including the earlier chat history that is re-sent each turn), `output_tokens` and `thinking_tokens`.
Estimated cost uses paid-tier list prices (USD per 1M tokens, checked 4 Dec 2026; thinking is billed as output):

| Model | Input | Output |
|---|---|---|
| gemini-3.5-flash-lite | $0.30 | $2.50 |
| gemini-3.5-flash | $1.50 | $9.00 |

Free-tier runs are not billed; the cost shows what the same traffic would cost on the paid tier. Prices are in `PRICES` at the top of the script.

### If the free quota runs out mid-run
The free tier allows about 5 requests per minute and ~20 per day per model (reset at midnight Pacific time, 11:00 Turkey time). The script waits 13 s between prompts. If the daily limit is hit, finish later with:
```
python gemini_baseline.py --resume results/<model>/<file>.json
```
Resume re-sends only the missing prompts and follow-ups, with the same model, the same "today" date and the earlier conversation as history.

## Test conditions
See `TEST_CONDITIONS.md` for the conditions shared with the agent run (same prompts, order, model, temperature, date, approval decisions, timing and token rules).

## Other modes

| Mode | Command |
|---|---|
| Interactive chat | `python gemini_baseline.py` |
| One question | `python gemini_baseline.py -q "How many hours is 2h + 45min?"` |
| Text file, one prompt per line | `python gemini_baseline.py -f my_prompts.txt` |
| Each prompt in a fresh chat | add `--independent` |
| No approve/reject follow-ups | add `--no-approval-followup` |
