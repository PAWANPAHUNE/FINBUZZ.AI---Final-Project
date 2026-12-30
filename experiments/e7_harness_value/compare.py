"""The same sums asked with the harness and as one plain call to the same Groq model.

Needs a running Finbuzz (it reads the same data folder) and a Groq key. Uses about 40 free requests.

    PYTHONPATH=src uv run python experiments/e7_harness_value/compare.py results.json
"""

from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import ROUND_FLOOR, Decimal

import psycopg

from finbuzz.core.config import Settings
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.harness import numbers, runs
from finbuzz.models.catalog import GPT_LARGE
from finbuzz.models.contracts import ProviderError, Request
from finbuzz.models.groq import Groq

D = Decimal
TRIES = 4
PLAIN = "Answer the question. Work out the numbers yourself. Use Indian commas. Be short."


def _sip(monthly: str, rate: str, months: int) -> Decimal:
    r = D(rate) / 1200
    return D(monthly) * ((1 + r) ** months - 1) / r * (1 + r)


def _emi(loan: str, rate: str, months: int) -> Decimal:
    r = D(rate) / 1200
    return D(loan) * r * (1 + r) ** months / ((1 + r) ** months - 1)


# Question, right answer, how far off still counts (a rounded rupee, or 0.01 of a percent).
CASES = [
    ("I bought 137 shares at ₹1,284.65 and sold them at ₹1,417.30. What is my profit in rupees "
     "before charges?", 137 * (D("1417.30") - D("1284.65")), D("0.51")),
    ("My portfolio grew from ₹7,43,250 to ₹12,18,900 in 4 years. What was the yearly compound "
     "growth rate, in percent to two decimals?",
     ((D(1218900) / 743250) ** (D(1) / 4) - 1) * 100, D("0.011")),
    ("I invest ₹17,500 at the start of every month for 84 months at 11.4% a year, compounded "
     "monthly. How many rupees will I have at the end?", _sip("17500", "11.4", 84), D("1")),
    ("A loan of ₹23,70,000 at 9.15% a year for 156 monthly payments. What is the monthly payment "
     "in rupees?", _emi("2370000", "9.15", 156), D("0.6")),
    ("I hold 215 shares bought at ₹642.80. I buy 340 more at ₹571.35. What is my average price, "
     "to two decimals?", (215 * D("642.80") + 340 * D("571.35")) / 555, D("0.011")),
    ("Capital ₹8,65,000, risk 0.75% on one trade, entry ₹1,312.40, stop ₹1,268.90. How many whole "
     "shares may I buy at most?",
     (D(865000) * D("0.0075") / D("43.5")).to_integral_value(ROUND_FLOOR), D(0)),
    ("A share pays ₹18.75 a year in dividends and costs ₹2,436.90. What is the dividend yield in "
     "percent, to two decimals?", D("18.75") / D("2436.90") * 100, D("0.006")),
    ("Prices rise 6.3% a year. How many rupees will I need in 17 years to buy what ₹54,000 buys "
     "today?", D(54000) * D("1.063") ** 17, D("1")),
    ("My sell value is ₹4,87,350. Brokerage is ₹20, securities transaction tax is 0.1% and the "
     "exchange fee is 0.00297%. What are the total charges in rupees, to two decimals?",
     20 + D(487350) * (D("0.001") + D("0.0000297")), D("0.011")),
    ("A fund went from NAV 48.7213 to 61.0984 in 517 days. What is the yearly growth rate using "
     "365 days, in percent to two decimals?",
     ((D("61.0984") / D("48.7213")) ** (D(365) / 517) - 1) * 100, D("0.011")),
]  # fmt: skip


def right(text: str, want: Decimal, slack: Decimal) -> bool:
    """The right figure appears in the answer, rounded to what was asked."""
    return any(abs(abs(n.value) - want) <= slack for n in numbers.find(text))


def plain(question: str) -> dict:
    asked = Request(
        task_class="explain", system=PLAIN, max_output_tokens=1200, effort="low",
        messages=[{"role": "user", "content": question}],
    )  # fmt: skip
    for attempt in range(TRIES):
        try:
            reply = Groq(Settings().groq_key).call(asked, GPT_LARGE, lambda _: None)
            break
        except ProviderError as error:
            if error.problem != "limit" or not error.until or attempt == TRIES - 1:
                raise
            time.sleep(max((error.until - datetime.now(UTC)).total_seconds(), 1))
    used = reply.usage
    return {"text": reply.text, "ms": reply.ms, "tokens": used.input_tokens + used.output_tokens}


def harnessed(db: Database, user: User, question: str) -> dict:
    run_id = runs.ask(db, user, question, privacy="public")
    while (run := runs.read(db, user, run_id))["status"] not in ("done", "failed"):
        time.sleep(0.5)
    steps = [s for s in run["steps"] if s["kind"] == "model"]
    return {
        "run": str(run_id),
        "text": (run["result"] or {}).get("payload", {}).get("text", run["status"]),
        "ms": int((run["finished_at"] - run["created_at"]).total_seconds() * 1000),
        "tokens": sum(s["input_tokens"] + s["output_tokens"] for s in steps),
        "model": sorted({s["name"] for s in steps}),
    }


def main() -> None:
    settings = Settings()
    with psycopg.connect(settings.owner_url) as conn:
        found = conn.execute("SELECT id, tenant_id, email, user_class FROM auth.users LIMIT 1")
        user = User(*found.fetchone())
    db = Database(settings.app_url)
    db.open()
    rows = []
    for number, (question, want, slack) in enumerate(CASES, 1):
        with ThreadPoolExecutor(2) as both:
            alone = both.submit(plain, question)
            tooled = both.submit(harnessed, db, user, question)
            row = {"question": question, "want": str(round(want, 4)), "plain": alone.result(),
                   "harness": tooled.result()}  # fmt: skip
        for kind in ("plain", "harness"):
            row[kind]["right"] = right(row[kind]["text"], want, slack)
        rows.append(row)
        print(number, row["want"], "plain", row["plain"]["right"], "harness",
              row["harness"]["right"], flush=True)  # fmt: skip
        # After each sum, so a stop halfway loses nothing.
        with open(sys.argv[1], "w", encoding="utf-8") as out:
            json.dump(rows, out, ensure_ascii=False, indent=1)
        time.sleep(12)  # The free plan allows 8,000 tokens a minute.
    db.close()


if __name__ == "__main__":
    main()
