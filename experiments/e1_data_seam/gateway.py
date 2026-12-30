"""Minimal FMP-shaped gateway over SYNTHETIC Indian prices. Experiment only.

The bars are generated, not market data. Symbols are invented (FINXnn.NS).
`--alias-benchmark` shows what happens if SPY is answered with an Indian index.
"""

import argparse
import json
import math
import random
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

HOLIDAYS = {date(2026, 1, 26), date(2026, 10, 2), date(2026, 12, 25)}  # illustrative subset
LAST = date(2026, 12, 11)
BENCHMARK = "NIFTY500.SYN"


def sessions(count):
    day, found = LAST, []
    while len(found) < count:
        if day.weekday() < 5 and day not in HOLIDAYS:
            found.append(day)
        day -= timedelta(days=1)
    return found[::-1]


def bars(symbol, count=300):
    """Uptrend then shrinking pullbacks for even symbols; a drift for odd ones."""
    rng = random.Random(symbol)
    vcp = symbol.startswith("FINX") and int(symbol[4:6]) % 2 == 0
    out, price = [], 400.0
    contraction = [(-0.18, 14), (0.17, 12), (-0.10, 11), (0.09, 10), (-0.05, 9), (0.04, 8)]
    moves = [m / n for m, n in contraction for _ in range(n)]
    for i, day in enumerate(sessions(count)):
        left = count - i
        if vcp:
            step = moves[len(moves) - left] if left <= len(moves) else 0.0045
            noise, quiet = 0.003, left <= 17
        else:
            step, noise, quiet = 0.0004, 0.012, False
        close = price * math.exp(step + rng.gauss(0, noise))
        high, low = max(price, close) * 1.006, min(price, close) * 0.994
        volume = int(2_000_000 * (0.45 if quiet else 1.0) * rng.uniform(0.85, 1.15))
        row = {"symbol": symbol, "date": day.isoformat(), "open": price, "high": high, "low": low}
        out.append({k: round(v, 2) if isinstance(v, float) else v for k, v in row.items()}
                   | {"close": round(close, 2), "volume": volume})
        price = close
    return out


def quote(asked_as, served):
    rows = bars(served)
    last, year = rows[-1], rows[-252:]
    return {
        "symbol": asked_as, "name": f"Synthetic {served}", "price": last["close"],
        "volume": last["volume"], "avgVolume": 2_000_000, "exchange": "NSE",
        "yearHigh": max(r["high"] for r in year), "yearLow": min(r["low"] for r in year),
        "marketCap": 900_000_000_000, "currency": "INR",
    }


class Handler(BaseHTTPRequestHandler):
    alias = False
    known = set()
    log = []

    def log_message(self, *args):
        pass

    def reply(self, body, status=200):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        asked = query.get("symbol", url.path.rsplit("/", 1)[-1]).split(",")
        if url.path == "/_log":
            return self.reply(type(self).log)
        type(self).log.append({"path": url.path, "symbol": ",".join(asked), "keys": sorted(query)})
        found = {a: self.resolve(a) for a in asked}
        found = {a: s for a, s in found.items() if s in self.known | {BENCHMARK}}
        if not found:
            return self.reply({"Error Message": f"not entitled or unknown: {asked}"}, 404)
        if url.path.endswith("/quote") or "/v3/quote/" in url.path:
            return self.reply([quote(asked_as, served) for asked_as, served in found.items()])
        if "historical-price" in url.path:
            asked_as, served = next(iter(found.items()))
            low, high = query.get("from", "0"), query.get("to", "9")
            rows = [r | {"symbol": asked_as} for r in bars(served)[::-1]]
            return self.reply([r for r in rows if low <= r["date"] <= high])
        return self.reply({"Error Message": f"unsupported endpoint {url.path}"}, 404)

    def resolve(self, symbol):
        return BENCHMARK if symbol == "SPY" and self.alias else symbol


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--alias-benchmark", action="store_true")
    parser.add_argument("--symbols", nargs="+", required=True)
    args = parser.parse_args()
    Handler.alias, Handler.known = args.alias_benchmark, set(args.symbols)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
