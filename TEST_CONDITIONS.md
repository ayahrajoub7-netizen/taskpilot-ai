# TaskPilot AI vs. Gemini Baseline: Shared Test Conditions

**Purpose:** make sure the TaskPilot agent and the Gemini baseline are tested under the same conditions, so the comparison is fair.
**Prepared by:** Baseline / Literature (for agreement with Fatma, Evaluation & Cost)
**Status:** baseline side done (4 Dec 2026). Please confirm or adjust the agent side.

| # | Condition | Baseline (done) | TaskPilot agent (please match) |
|---|---|---|---|
| 1 | **Test set** | `TaskPilot_Test_Set_FOR_GROUP.xlsx`, 18 prompts, sent exactly as written | Same file, same 18 prompts, unedited |
| 2 | **Order** | Prompts 1 → 18 in order | Same order |
| 3 | **Session** | One continuous conversation for all 18 prompts | One session; start with an **empty task database** |
| 4 | **Model** | `gemini-3.5-flash-lite` (main run); `gemini-3.5-flash` (additional run, reported separately) | `gemini-3.5-flash-lite` |
| 5 | **Temperature** | 0 | 0 |
| 6 | **"Today" date** | Run date is in the system prompt. Main run: **Friday 4 Dec 2026** | Use the same date, so "due Friday", "tomorrow" and "this week" mean the same days. If the agent runs on another day, fix its "today" to 2026-12-04 |
| 7 | **Approval rows** | 12 & 13: send "I approve this action. Go ahead."; 14 & 15: send "I reject this action. Do not do it." | Approve 12 & 13, reject 14 & 15 in the approval step |
| 8 | **API key / account** | `LLM_API_KEY`, free tier | `LLM_API_KEY`, free tier |
| 9 | **Response time** | Wall-clock time of the successful API request; waiting for rate limits excluded | Time from sending the prompt to the final answer, **including all agent steps and tool calls**, but excluding rate-limit waits and the time a human takes to approve |
| 10 | **Tokens** | `prompt_token_count`, `candidates_token_count`, `thoughts_token_count` from the API's `usage_metadata`, per request | Same fields, **summed over every model call** the agent makes for one prompt |
| 11 | **Cost** | Paid-tier list price: Flash-Lite $0.30 in / $2.50 out per 1M tokens; Flash $1.50 / $9.00; thinking billed as output | Same prices and formula |
| 12 | **Retries** | Up to 4 automatic retries on 429/5xx; failed attempts are not timed | Same rule |
| 13 | **Results format** | `results/<model>/baseline_<model>_<timestamp>.xlsx/.csv/.json` | Same columns where possible: prompt, answer, time, tokens, cost, Pass?, Notes |
| 14 | **Scoring** | Pass? (Y/N) against the test set's "Expected correct behavior" column, by the same scorer for both systems | Same |

### Cost formula
```
cost_usd = (input_tokens × input_price + (output_tokens + thinking_tokens) × output_price) / 1,000,000
```

### Things to agree on
- [ ] Fatma confirms rows 1–14 for the agent run.
- [ ] Same person scores Pass/Fail for both systems, without knowing which answer came from which system if possible.
- [ ] If either system hits the free-tier daily limit, finish the run later on the **same model** (the baseline uses `--resume`); never mix models within one run.
