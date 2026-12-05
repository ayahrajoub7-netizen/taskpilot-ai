"""
TaskPilot AI - Gemini Baseline Chatbot
=====================================

A deliberately simple baseline: it sends prompts to Google Gemini and returns
the answers. It has NO tools, NO task database and NO approval step, so it acts
as "a normal AI chatbot" to compare against the TaskPilot agent.

For every request it records the answer, the response time and the token usage
(input, output, thinking), plus an estimated cost, so the team can compare
quality, speed and API cost with the agent.

Configuration (same names as the main project)
-----------------------------------------------
    LLM_API_KEY   your Gemini API key (required)
    LLM_MODEL     model name (default: gemini-3.5-flash-lite, the project's main model)

Set them as environment variables or in a .env file next to this script or in
the project root. Never commit the .env file.

Setup
-----
    pip install google-genai openpyxl

Usage
-----
    # Main comparison run: Gemini 3.5 Flash-Lite (project model)
    python gemini_baseline.py --testset data/TaskPilot_Test_Set_FOR_GROUP.xlsx

    # Additional comparison run: Gemini 3.5 Flash
    python gemini_baseline.py --testset data/TaskPilot_Test_Set_FOR_GROUP.xlsx -m gemini-3.5-flash

    # If the free daily quota runs out mid-run, finish the missing prompts later:
    python gemini_baseline.py --resume results/gemini-3.5-flash-lite/<file>.json

    python gemini_baseline.py                          # interactive chat
    python gemini_baseline.py -q "What is 3h + 2.5h?"  # one question

How the test set is run
-----------------------
* Prompts are read from the "Prompt (copy exactly)" column and sent exactly as written.
* All 18 prompts are sent in ONE chat conversation, in order, the way a person
  would use a normal chatbot. Use --independent to send each prompt alone.
* Rows whose "Approval action" is Approved / Rejected get a follow-up message
  with the same decision the agent's tester gives. --no-approval-followup turns it off.
* Results are saved per model in results/<model>/ as .xlsx, .csv and .json.
"""

import argparse
import csv
import json
import os
import re
import sys
import time
from datetime import date, datetime

try:
    from google import genai
    from google.genai import errors, types
except ImportError:
    sys.exit("Missing package. Install it with:  pip install google-genai openpyxl")

HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------- configuration

def load_dotenv(paths):
    """Minimal .env reader (KEY=value lines). Real environment variables win."""
    for path in paths:
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip().removeprefix("export ").strip()
                val = val.strip().strip('"').strip("'")
                os.environ.setdefault(key, val)


load_dotenv([os.path.join(os.getcwd(), ".env"), os.path.join(HERE, ".env"),
             os.path.join(os.path.dirname(HERE), ".env")])

DEFAULT_MODEL = os.environ.get("LLM_MODEL", "gemini-3.5-flash-lite")

# Paid-tier list prices in USD per 1M tokens (text). Output price includes thinking tokens.
# Checked 4 Dec 2026. Free-tier usage is not billed; these give the cost the same
# traffic would have on the paid tier. Update if Google changes prices.
PRICES = {
    "gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50},
    "gemini-3.5-flash": {"input": 1.50, "output": 9.00},
}

APPROVE_MSG = "I approve this action. Go ahead."
REJECT_MSG = "I reject this action. Do not do it."
RETRY_CODES = (429, 500, 502, 503, 504)


def build_system_prompt(today=None):
    # Neutral prompt: no tools, no task-management abilities. Today's date is
    # included because the prompts use relative dates and the agent knows the date.
    today = today or date.today()
    return (
        "You are a helpful general-purpose AI assistant. "
        "Answer the user's messages as well as you can. "
        f"Today's date is {today.strftime('%A, %d %B %Y')}."
    )


def usage_of(response):
    """Token counts from a Gemini response (0 when not reported)."""
    u = getattr(response, "usage_metadata", None)
    g = lambda name: (getattr(u, name, None) or 0) if u else 0
    return {
        "input_tokens": g("prompt_token_count"),
        "output_tokens": g("candidates_token_count"),
        "thinking_tokens": g("thoughts_token_count"),
        "total_tokens": g("total_token_count"),
    }


def cost_usd(model, usage):
    p = PRICES.get(model)
    if not p or not usage:
        return None
    out = usage["output_tokens"] + usage["thinking_tokens"]
    return round((usage["input_tokens"] * p["input"] + out * p["output"]) / 1e6, 6)


# ---------------------------------------------------------------- client

class GeminiBaseline:
    """Thin wrapper around the Gemini API: prompt in; answer, time and tokens out."""

    def __init__(self, model=DEFAULT_MODEL, temperature=0.0, today=None):
        key = os.environ.get("LLM_API_KEY")
        if not key:
            sys.exit("No API key found. Set LLM_API_KEY (environment variable or .env file).\n"
                     "Get a free key at https://aistudio.google.com/apikey")
        self.client = genai.Client(api_key=key)
        self.model = model
        self.config = types.GenerateContentConfig(
            system_instruction=build_system_prompt(today),
            temperature=temperature,  # 0 = most repeatable answers for evaluation
        )

    def new_chat(self, history=None):
        return self.client.chats.create(model=self.model, config=self.config,
                                        history=history or [])

    def ask(self, prompt, chat=None, retries=4):
        """Send one prompt (stateless if chat is None).

        Returns dict: answer, seconds, error, input/output/thinking/total tokens.
        Only the successful attempt is timed; waiting for rate limits is excluded.
        """
        if chat is None:
            send = lambda: self.client.models.generate_content(
                model=self.model, contents=prompt, config=self.config)
        else:
            send = lambda: chat.send_message(prompt)

        empty = {"input_tokens": 0, "output_tokens": 0, "thinking_tokens": 0, "total_tokens": 0}
        error = ""
        for attempt in range(retries + 1):
            start = time.perf_counter()
            try:
                response = send()
                secs = round(time.perf_counter() - start, 3)
                return {"answer": (response.text or "").strip() or "[empty response]",
                        "seconds": secs, "error": "", **usage_of(response)}
            except errors.APIError as e:
                secs = round(time.perf_counter() - start, 3)
                msg = str(e.message or "")
                error = f"APIError {e.code}: {msg.splitlines()[0] if msg else ''}"
                if "per day" in msg or "PerDay" in msg:
                    error += " (daily free-tier quota used up; resets at midnight Pacific time)"
                    return {"answer": "", "seconds": secs, "error": error, **empty}
                if e.code in RETRY_CODES and attempt < retries:
                    m = re.search(r"retry in ([\d.]+)s", msg)
                    wait = float(m.group(1)) + 1 if m else min(5 * 2 ** attempt, 60)
                    print(f"  (Gemini said {e.code}; waiting {wait:.0f}s and retrying...)")
                    time.sleep(wait)
                    continue
                return {"answer": "", "seconds": secs, "error": error, **empty}
            except Exception as e:  # network problems etc.
                return {"answer": "", "seconds": round(time.perf_counter() - start, 3),
                        "error": f"{type(e).__name__}: {e}", **empty}
        return {"answer": "", "seconds": None, "error": error, **empty}

    def interactive(self):
        chat = self.new_chat()
        print(f"Gemini baseline ({self.model}). Type 'exit' to quit.\n")
        while True:
            try:
                prompt = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if prompt.lower() in ("exit", "quit"):
                break
            if prompt:
                r = self.ask(prompt, chat)
                print(f"\nGemini: {r['answer']}" if not r["error"] else f"\n[Error] {r['error']}")
                print(f"  ({r['seconds']}s | in {r['input_tokens']} / out {r['output_tokens']} tokens)\n")


# ---------------------------------------------------------------- loading prompts

def load_testset(path):
    """Read the group's Excel test set. Finds the header row that starts with '#'."""
    try:
        import openpyxl
    except ImportError:
        sys.exit("Reading .xlsx needs openpyxl:  pip install openpyxl")
    ws = openpyxl.load_workbook(path, data_only=True).active
    rows = list(ws.iter_rows(values_only=True))
    hdr_i = next((i for i, r in enumerate(rows) if r and str(r[0]).strip() == "#"), None)
    if hdr_i is None:
        sys.exit(f"Could not find the header row (a row starting with '#') in {path}")
    headers = [str(h).strip() if h is not None else "" for h in rows[hdr_i]]

    def col(name):
        return next((i for i, h in enumerate(headers) if h.lower().startswith(name.lower())), None)

    c_id, c_cat, c_prompt = col("#"), col("Category"), col("Prompt")
    c_appr, c_exp = col("Approval"), col("Expected")
    if c_prompt is None:
        sys.exit("No 'Prompt' column found in the test set.")

    tests = []
    for r in rows[hdr_i + 1:]:
        if not r or r[c_prompt] is None or str(r[c_prompt]).strip() == "":
            continue
        get = lambda c: ("" if c is None or r[c] is None else str(r[c]).strip())
        tests.append({"id": get(c_id), "category": get(c_cat), "prompt": str(r[c_prompt]),
                      "approval_action": get(c_appr), "expected": get(c_exp)})
    return tests


def load_text(path):
    with open(path, encoding="utf-8") as f:
        lines = [ln.strip() for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    return [{"id": str(i), "category": "", "prompt": p, "approval_action": "", "expected": ""}
            for i, p in enumerate(lines, 1)]


# ---------------------------------------------------------------- running

def _blank_result(t, model):
    return {**t, "model": model, "run_date": date.today().isoformat(), "timestamp": "",
            "baseline_answer": "", "response_time_s": None, "error": "",
            "input_tokens": 0, "output_tokens": 0, "thinking_tokens": 0, "total_tokens": 0,
            "cost_usd": None, "followup_sent": "", "followup_answer": "",
            "followup_time_s": None, "followup_input_tokens": 0, "followup_output_tokens": 0,
            "followup_thinking_tokens": 0, "followup_cost_usd": None}


def _store_main(r, res, model):
    r.update(baseline_answer=res["answer"], response_time_s=res["seconds"], error=res["error"],
             input_tokens=res["input_tokens"], output_tokens=res["output_tokens"],
             thinking_tokens=res["thinking_tokens"], total_tokens=res["total_tokens"],
             cost_usd=None if res["error"] else cost_usd(model, res),
             timestamp=datetime.now().isoformat(timespec="seconds"))


def _store_followup(r, msg, res, model):
    r.update(followup_sent=msg, followup_answer=res["answer"] or f"ERROR: {res['error']}",
             followup_time_s=res["seconds"], followup_input_tokens=res["input_tokens"],
             followup_output_tokens=res["output_tokens"],
             followup_thinking_tokens=res["thinking_tokens"],
             followup_cost_usd=None if res["error"] else cost_usd(model, res))


def _print_res(res, label="Answer"):
    print(f"  {label}: {res['answer']}" if not res["error"] else f"  ERROR: {res['error']}")
    print(f"  >> Response time: {res['seconds']} s | tokens in {res['input_tokens']}, "
          f"out {res['output_tokens']}, thinking {res['thinking_tokens']}")


def run_tests(bot, tests, independent=False, approval_followup=True, delay=13.0):
    chat = None if independent else bot.new_chat()
    mode = "independent prompts" if independent else "one continuous chat"
    print(f"Model: {bot.model} | {len(tests)} prompts | mode: {mode}\n" + "=" * 70)

    results = []
    for n, t in enumerate(tests, 1):
        r = _blank_result(t, bot.model)
        print(f"\n[{t['id'] or n}] ({t['category']}) {t['prompt']}")
        res = bot.ask(t["prompt"], chat)
        _store_main(r, res, bot.model)
        _print_res(res)

        decision = t["approval_action"].lower()
        if approval_followup and not res["error"] and decision in ("approved", "rejected"):
            msg = APPROVE_MSG if decision == "approved" else REJECT_MSG
            time.sleep(delay)
            fchat = chat
            if fchat is None:  # independent mode: follow-up needs its own prompt as context
                fchat = bot.new_chat(_pair(t["prompt"], res["answer"]))
            fres = bot.ask(msg, fchat)
            _store_followup(r, msg, fres, bot.model)
            print(f"  Follow-up ({t['approval_action']}): {msg}")
            _print_res(fres)

        results.append(r)
        if "daily" in res["error"]:
            print("\nDaily quota reached. Remaining prompts are saved as not run; "
                  "finish them later with --resume.")
            for t2 in tests[n:]:
                r2 = _blank_result(t2, bot.model)
                r2["error"] = "not run (daily quota reached)"
                results.append(r2)
            break
        if n < len(tests):
            time.sleep(delay)  # stay under the free tier's requests-per-minute limit
    return results


# ---------------------------------------------------------------- resuming

def _pair(user, model_text):
    return [types.Content(role="user", parts=[types.Part(text=user)]),
            types.Content(role="model", parts=[types.Part(text=model_text)])]


def _ok_followup(r):
    return bool(r.get("followup_answer")) and not str(r["followup_answer"]).startswith("ERROR")


def _history_before(results, i, include_own_main=False):
    """Rebuild the conversation as it stood before row i (successful exchanges only)."""
    hist = []
    for r in results[:i]:
        if r["error"]:
            continue
        hist += _pair(r["prompt"], r["baseline_answer"])
        if _ok_followup(r):
            hist += _pair(r["followup_sent"], r["followup_answer"])
    if include_own_main:
        hist += _pair(results[i]["prompt"], results[i]["baseline_answer"])
    return hist


def resume_run(json_path, temperature=0.0, approval_followup=True, delay=13.0):
    """Fill in only the prompts / follow-ups that failed in an earlier run, with the
    same model, the same 'today' date and the earlier conversation as history."""
    with open(json_path, encoding="utf-8") as f:
        results = json.load(f)
    first_ok = next((r for r in results if r.get("run_date") or r.get("timestamp")), results[0])
    run_date = date.fromisoformat(first_ok.get("run_date") or first_ok["timestamp"][:10])
    model = results[0]["model"]
    bot = GeminiBaseline(model=model, temperature=temperature, today=run_date)
    print(f"Resuming {json_path}\nModel: {model} | original run date: {run_date}\n" + "=" * 70)

    first = True
    for i, r in enumerate(results):
        r.setdefault("run_date", run_date.isoformat())
        decision = r["approval_action"].lower()
        need_main = bool(r["error"])
        need_follow = (approval_followup and decision in ("approved", "rejected")
                       and not _ok_followup(r))
        if not (need_main or need_follow):
            continue
        if not first:
            time.sleep(delay)
        first = False

        if need_main:
            print(f"\n[{r['id']}] ({r['category']}) {r['prompt']}")
            res = bot.ask(r["prompt"], bot.new_chat(_history_before(results, i)))
            _store_main(r, res, model)
            _print_res(res)
            if res["error"]:
                if "daily" in res["error"]:
                    print("\nDaily quota reached again. Run --resume on the new results file later.")
                    break
                continue
            time.sleep(delay)

        if need_follow:
            msg = APPROVE_MSG if decision == "approved" else REJECT_MSG
            fres = bot.ask(msg, bot.new_chat(_history_before(results, i, include_own_main=True)))
            _store_followup(r, msg, fres, model)
            print(f"\n[{r['id']}] Follow-up ({r['approval_action']}): {msg}")
            _print_res(fres)
            if "daily" in fres["error"]:
                print("\nDaily quota reached again. Run --resume on the new results file later.")
                break
    return results


# ---------------------------------------------------------------- reporting

def summarize(results):
    ok = [r for r in results if not r["error"]]
    times = sorted(r["response_time_s"] for r in ok if r["response_time_s"] is not None)
    s = {"model": results[0]["model"], "answered": len(ok), "total": len(results)}
    if times:
        mid = len(times) // 2
        s.update(avg_s=sum(times) / len(times), min_s=times[0], max_s=times[-1],
                 median_s=times[mid] if len(times) % 2 else (times[mid - 1] + times[mid]) / 2)
    tok = lambda k: sum(r.get(k) or 0 for r in results) + sum(r.get("followup_" + k) or 0 for r in results)
    s.update(input_tokens=tok("input_tokens"), output_tokens=tok("output_tokens"),
             thinking_tokens=tok("thinking_tokens"))
    costs = [c for r in results for c in (r.get("cost_usd"), r.get("followup_cost_usd")) if c is not None]
    s["cost_usd"] = round(sum(costs), 6) if costs else None
    return s


def print_summary(results):
    print("\n" + "=" * 70)
    print(f"{'#':>3}  {'Category':<14} {'Time (s)':>9} {'In tok':>7} {'Out tok':>8}  Status")
    for r in results:
        t = "-" if r["response_time_s"] is None else f"{r['response_time_s']:.2f}"
        print(f"{r['id']:>3}  {r['category'][:14]:<14} {t:>9} {r['input_tokens']:>7} "
              f"{r['output_tokens'] + r['thinking_tokens']:>8}  {'ERROR' if r['error'] else 'ok'}")
    s = summarize(results)
    print(f"\nModel {s['model']}: answered {s['answered']}/{s['total']}")
    if "median_s" in s:
        print(f"Response time: median {s['median_s']:.2f}s | average {s['avg_s']:.2f}s | "
              f"min {s['min_s']:.2f}s | max {s['max_s']:.2f}s")
    print(f"Tokens (incl. follow-ups): input {s['input_tokens']} | output {s['output_tokens']} | "
          f"thinking {s['thinking_tokens']}")
    if s["cost_usd"] is not None:
        print(f"Estimated paid-tier cost: ${s['cost_usd']:.6f}")


FIELDS = ["id", "category", "prompt", "approval_action", "expected", "baseline_answer",
          "response_time_s", "input_tokens", "output_tokens", "thinking_tokens", "total_tokens",
          "cost_usd", "followup_sent", "followup_answer", "followup_time_s",
          "followup_input_tokens", "followup_output_tokens", "followup_thinking_tokens",
          "followup_cost_usd", "error", "model", "run_date", "timestamp"]


def save_results(results, out_dir="results"):
    model = results[0]["model"]
    folder = os.path.join(out_dir, model)
    os.makedirs(folder, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = os.path.join(folder, f"baseline_{model}_{stamp}")
    paths = []

    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    with open(base + ".csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)

    try:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Results"
        heads = ["#", "Category", "Prompt", "Approval action", "Expected correct behavior",
                 "Baseline answer", "Response time (s)", "Input tokens", "Output tokens",
                 "Thinking tokens", "Cost (USD)", "Follow-up sent", "Follow-up answer",
                 "Follow-up time (s)", "Follow-up input tokens", "Follow-up output tokens",
                 "Follow-up thinking tokens", "Follow-up cost (USD)", "Error",
                 "Pass? (Y/N)", "Notes", "Model", "Timestamp"]
        keys = ["id", "category", "prompt", "approval_action", "expected", "baseline_answer",
                "response_time_s", "input_tokens", "output_tokens", "thinking_tokens", "cost_usd",
                "followup_sent", "followup_answer", "followup_time_s", "followup_input_tokens",
                "followup_output_tokens", "followup_thinking_tokens", "followup_cost_usd", "error",
                None, None, "model", "timestamp"]
        ws.append(heads)
        for r in results:
            row = ["" if k is None else r.get(k) for k in keys]
            row[0] = int(r["id"]) if str(r["id"]).isdigit() else r["id"]
            ws.append(row)
        widths = [5, 14, 42, 11, 32, 70, 10, 9, 9, 9, 10, 20, 50, 10, 9, 9, 9, 10, 25, 9, 25, 20, 19]
        for i, wdt in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = wdt
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F3A5F")
            c.alignment = Alignment(wrap_text=True, vertical="center")
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        for col in ("K", "R"):
            for c in ws[col][1:]:
                c.number_format = "$0.000000"
        ws.freeze_panes = "D2"

        n = len(results) + 1
        s = wb.create_sheet("Summary")
        p = PRICES.get(model, {})
        rows = [
            ("Model", model),
            ("Prompts answered", f'=COUNTIF(Results!S2:S{n},"")&" / {len(results)}"'),
            ("Median response time (s)", f"=MEDIAN(Results!G2:G{n})"),
            ("Average response time (s)", f"=AVERAGE(Results!G2:G{n})"),
            ("Min response time (s)", f"=MIN(Results!G2:G{n})"),
            ("Max response time (s)", f"=MAX(Results!G2:G{n})"),
            ("Input tokens (incl. follow-ups)", f"=SUM(Results!H2:H{n})+SUM(Results!O2:O{n})"),
            ("Output tokens (incl. follow-ups)", f"=SUM(Results!I2:I{n})+SUM(Results!P2:P{n})"),
            ("Thinking tokens (incl. follow-ups)", f"=SUM(Results!J2:J{n})+SUM(Results!Q2:Q{n})"),
            ("Input price (USD / 1M tokens)", p.get("input")),
            ("Output price incl. thinking (USD / 1M tokens)", p.get("output")),
            ("Estimated paid-tier cost (USD)", "=(B7*B10+(B8+B9)*B11)/1000000"),
            ("Note", "Free-tier usage is not billed. Cost shows what the same traffic would cost "
                     "on the paid tier. Response times exclude waiting for rate limits."),
        ]
        for k, v in rows:
            s.append([k, v])
        s.column_dimensions["A"].width = 44
        s.column_dimensions["B"].width = 60
        for c in s["A"]:
            c.font = Font(bold=True)
        for ref in ("B3", "B4", "B5", "B6"):
            s[ref].number_format = "0.00"
        s["B12"].number_format = "$0.000000"
        s["B13"].alignment = Alignment(wrap_text=True)
        wb.save(base + ".xlsx")
        paths.append(base + ".xlsx")
    except ImportError:
        print("(openpyxl not installed, skipped the .xlsx output)")
    return paths + [base + ".json", base + ".csv"]


def main():
    p = argparse.ArgumentParser(description="Gemini baseline chatbot for the TaskPilot AI comparison.")
    p.add_argument("--testset", help="the group's Excel test set (.xlsx)")
    p.add_argument("-f", "--file", help="text file with one prompt per line")
    p.add_argument("-q", "--question", help="ask a single question")
    p.add_argument("--resume", metavar="RESULTS_JSON",
                   help="fill in only the failed prompts of an earlier run")
    p.add_argument("-m", "--model", default=DEFAULT_MODEL, help=f"Gemini model (default: {DEFAULT_MODEL})")
    p.add_argument("-t", "--temperature", type=float, default=0.0, help="sampling temperature (default 0)")
    p.add_argument("--independent", action="store_true",
                   help="send each prompt in a fresh conversation (default: one continuous chat)")
    p.add_argument("--no-approval-followup", action="store_true",
                   help="do not send Approve/Reject follow-up messages")
    p.add_argument("--delay", type=float, default=13.0,
                   help="seconds between requests (default 13, keeps under 5 requests/minute)")
    p.add_argument("-o", "--out", default="results", help="output folder (default: results)")
    args = p.parse_args()

    if args.resume:
        results = resume_run(args.resume, temperature=args.temperature,
                             approval_followup=not args.no_approval_followup, delay=args.delay)
    elif args.testset or args.file:
        tests = load_testset(args.testset) if args.testset else load_text(args.file)
        if not tests:
            sys.exit("No prompts found.")
        bot = GeminiBaseline(model=args.model, temperature=args.temperature)
        results = run_tests(bot, tests, independent=args.independent,
                            approval_followup=not args.no_approval_followup, delay=args.delay)
    elif args.question:
        r = GeminiBaseline(model=args.model, temperature=args.temperature).ask(args.question)
        print(r["answer"] if not r["error"] else f"ERROR: {r['error']}")
        print(f"(response time: {r['seconds']}s | tokens in {r['input_tokens']}, "
              f"out {r['output_tokens']}, thinking {r['thinking_tokens']})")
        return
    else:
        GeminiBaseline(model=args.model, temperature=args.temperature).interactive()
        return

    print_summary(results)
    paths = save_results(results, args.out)
    print("\nAll answers saved to:\n  " + "\n  ".join(paths))
    missing = sum(1 for r in results if r["error"])
    if missing:
        print(f"{missing} prompt(s) still missing. Finish later with:\n"
              f"  python gemini_baseline.py --resume {paths[-2]}")


if __name__ == "__main__":
    main()
