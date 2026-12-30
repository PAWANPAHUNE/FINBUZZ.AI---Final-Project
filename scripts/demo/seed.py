"""Fills the account of `app.py` with a made-up person's holdings, limits, trades and one report.

    python scripts/demo/seed.py FOLDER --port 8011

Everything goes through the same doors a person uses. Holdings, trades and the company in the report
are invented and say so; the prices are real ones, because Finbuzz checks them.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import httpx

EMAIL = "try@finbuzz.local"
MARK = "Example"
WAIT_SECONDS = 60
OPEN = {"queued", "running", "paused"}

# Bought at the real closing prices of 1 June 2026.
HOLDINGS = [
    ("INFY", 40, 1202.5), ("HDFCBANK", 60, 742.7), ("ICICIBANK", 35, 1239.7),
    ("RELIANCE", 30, 1320), ("ITC", 150, 279.65), ("SUNPHARMA", 20, 1796.5),
    ("LT", 10, 4010.8), ("BHARTIARTL", 18, 1810.6),
]  # fmt: skip
LIMITS = {
    "account": 800000, "risk_per_trade": 1, "daily_loss": 2, "weekly_loss": 4, "monthly_loss": 8,
    "most_position": 20, "losing_streak": 3, "event_days": 3,
}  # fmt: skip
# Bought and sold at the real closing prices of those days.
# symbol, idea, kind, entry, stop, target, shares, bought, sold at, sold on, why
TRADES = [
    ("ITC", "Bounce from the 200-day line", "pullback", 287, 275, 310, 200, "2026-08-03",
     266.6, "2026-09-01", "stop"),
    ("INFY", "Turned up after a long fall", "pullback", 1035, 985, 1170, 60, "2026-10-01",
     1176.7, "2026-12-01", "target"),
    ("ICICIBANK", "Higher low above its base", "pullback", 1310.6, 1255, 1400, 40, "2026-10-01",
     1387.4, "2026-11-02", "target"),
    ("HDFCBANK", "Base of four months", "breakout", 700, 672, 800, 90, "2026-11-02",
     868.05, "2026-12-01", "target"),
    ("RELIANCE", "New high of the quarter", "breakout", 1369.1, 1310, 1480, 40, "2026-12-01",
     1228.8, "2026-12-24", "stop"),
]  # fmt: skip
COMPANY = "Example Textiles Limited"
UNIT = "(Rs in crore)"
YEARS = ("Particulars", "FY2026", "FY2025", "FY2024")
REPORT = [
    (f"{COMPANY} - Annual report FY2026", [
        "This company does not exist. The report was invented to try out Finbuzz.",
        "Revenue grew by 14.3 percent. Cash from operations fell because customers paid later.",
    ], ("Statement of profit and loss", [
        ("Revenue from operations", "1,248.6", "1,092.3", "968.4"),
        ("Finance costs", "52.4", "38.6", "31.2"),
        ("Profit before tax", "129.8", "136.2", "118.5"),
        ("Profit after tax", "96.4", "101.7", "88.1"),
    ])),
    ("Cash flow and balance sheet", [
        "Two customers gave 46 percent of revenue in FY2026.",
        "Promoters have pledged 18 percent of their holding.",
    ], ("Cash flow and balance sheet", [
        ("Net cash from operating activities", "38.2", "88.9", "91.6"),
        ("Trade receivables", "412.5", "268.1", "214.7"),
        ("Total borrowings", "540.0", "465.0", "402.0"),
        ("Total equity", "712.3", "640.9", "561.8"),
    ])),
]  # fmt: skip


class Finbuzz:
    def __init__(self, folder: Path, port: int) -> None:
        base = f"http://127.0.0.1:{port}"
        self.http = httpx.Client(base_url=base, headers={"origin": base}, timeout=60)
        password = (folder / "try.pw").read_text()
        reply = self.http.post("/sign-in", data={"email": EMAIL, "password": password})
        if reply.status_code != httpx.codes.SEE_OTHER:
            raise SystemExit(f"sign-in failed: {reply.status_code}")

    def use(self, capability: str, given: dict) -> dict:
        """Runs one service as a person would, and gives its result back. Stops at any failure."""
        reply = self.http.post(f"/api/capabilities/{capability}/runs", json={"given": given})
        if reply.status_code != httpx.codes.CREATED:
            raise SystemExit(f"{capability}: {reply.status_code} {reply.text[:400]}")
        until = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < until:
            run = self.http.get(f"/api/runs/{reply.json()['id']}").json()
            if run["status"] not in OPEN:
                break
            self._say_yes(run["id"])
            time.sleep(0.3)
        result = run.get("result") or {}
        if result.get("status") not in ("ok", "partial"):
            raise SystemExit(f"{capability}: {run['status']} {run['reason']}")
        print("done:", capability)
        return result["payload"]["data"]

    def _say_yes(self, run_id: str) -> None:
        for asked in self.http.get("/api/approvals").json()["waiting"]:
            if asked["run_id"] == run_id:
                print("yes to:", asked["says"])
                self.http.post(f"/api/approvals/{asked['id']}", json={"yes": True})

    def upload(self, name: str, content: bytes) -> str:
        # The report is invented, so a hosted model may read it.
        reply = self.http.post(
            "/api/files", files={"file": (name, content)}, data={"model_may_read": "on"}
        )
        if reply.status_code != httpx.codes.CREATED:
            raise SystemExit(f"upload: {reply.status_code} {reply.text[:400]}")
        print("done: upload")
        return reply.json()["id"]


def report() -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    for title, lines, (heading, rows) in REPORT:
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 15)
        pdf.multi_cell(0, 9, title, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", size=11)
        for line in lines:
            pdf.multi_cell(0, 8, line, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)
        pdf.multi_cell(0, 8, f"{heading} {UNIT}", new_x="LMARGIN", new_y="NEXT")
        with pdf.table(col_widths=(46, 18, 18, 18), text_align=("LEFT", *["RIGHT"] * 3)) as table:
            for row in (YEARS, *rows):
                table.row(row)
    return bytes(pdf.output())


def seed(app: Finbuzz) -> None:
    app.use("risk.set_limits", LIMITS)
    held = [{"symbol": s, "quantity": q, "average_cost": c} for s, q, c in HOLDINGS]
    app.use("portfolio.save", {"name": MARK, "holdings": held})
    for symbol, why, kind, entry, stop, target, shares, bought, price, sold, reason in TRADES:
        idea = app.use("journal.new_idea", {
            "symbol": symbol, "statement": f"{why} ({MARK.lower()})", "kind": kind,
            "planned_entry": entry, "stop": stop, "target": target,
        })["id"]  # fmt: skip
        first = {"quantity": shares, "price": entry, "day": bought, "charges": 118}
        last = {"quantity": shares, "price": price, "day": sold, "charges": 131}
        app.use("journal.entry", {"idea": idea, "deal": first})
        app.use("journal.exit", {"idea": idea, "deal": last, "reason": reason})
    app.use(
        "risk.set_rule", {"rule_id": "no-averaging-down", "text": "I never add to a losing trade"}
    )
    app.upload("example-textiles-fy2026.pdf", report())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--port", type=int, default=8011)
    args = parser.parse_args()
    seed(Finbuzz(args.folder, args.port))
    return 0


if __name__ == "__main__":
    sys.exit(main())
