"""Shares, funds and indices: finding one, and what an index held on a day."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import suppress
from datetime import UTC, date, datetime, timedelta

from finbuzz.core.contracts import SourceRef
from finbuzz.core.db import Database
from finbuzz.data import reading
from finbuzz.data.adapters.money import COINS, FX
from finbuzz.data.asking import Desk, Reply, Want, as_gap
from finbuzz.data.contracts import DataGap, Instrument, Market
from finbuzz.data.order import PRICES
from finbuzz.data.price_book import together
from finbuzz.data.renames import Renames
from finbuzz.data.rulebook import RIGHTS
from finbuzz.data.symbols import GLOBAL, INDICES, WORLD_INDICES

MOST = 20
SEARCH_EVERY = timedelta(days=7)
HISTORY_EVERY = timedelta(days=7)
RENAMES_EVERY = timedelta(days=30)
# How long after its last day a member list may still be called the present one.
LIST_LASTS = timedelta(45)
FUND_WORDS = frozenset({
    "fund", "growth", "direct", "scheme", "elss", "idcw", "flexi", "cap", "liquid", "gilt",
    "hybrid", "overnight",
})  # fmt: skip
OURS = SourceRef(
    provider="finbuzz", dataset="names of indices", licence_id="finbuzz-notes", rights=RIGHTS,
    retrieved_at=datetime(2026, 12, 24, tzinfo=UTC),
)  # fmt: skip


class Names:
    def __init__(self, db: Database, desk: Desk, ref: Callable[..., SourceRef]) -> None:
        self._db, self._desk, self._ref = db, desk, ref

    def find(self, text: str, market: Market | None) -> list[Instrument]:
        words = " ".join(text.split())[:80]
        if not words:
            raise DataGap("not_found", "type a name or a symbol")
        since = datetime.now(UTC) - SEARCH_EVERY
        shares, funds = (Want(s, "search", "", words) for s in ("yahoo", "mfapi"))
        may_be_fund = market in (None, "IN")
        replies = self._desk.get(dict.fromkeys(
            [shares, funds] if _fund_like(words) and may_be_fund else [shares], since))  # fmt: skip
        if may_be_fund and funds not in replies and not replies[shares].names:
            replies |= self._desk.get({funds: since})
        if funds in replies and not replies[funds].names:
            replies |= self._desk.get({funds._replace(source="amfi"): since})
        with self._db.shared() as conn:
            held = reading.look_up(conn, words, market, MOST)
        keys = dict.fromkeys(k for k in [*held, *_named(replies)] if market in (None, k[0]))
        found = _indices(words, market) + self._many(list(keys)[:MOST])
        if not found:
            failed = {w.source: r if not r.ok else "nothing found" for w, r in replies.items()}
            raise as_gap(f"nothing is called {words}", failed)
        return found[:MOST]

    def find_here(self, text: str, market: Market | None) -> list[Instrument]:
        """Asks for whole lists only, never for the words: the Nifty 500 and AMFI's schemes."""
        words = " ".join(text.split())[:80]
        if not words:
            raise DataGap("not_found", "type a name or a symbol")
        now, wants = datetime.now(UTC), {}
        if market in (None, "IN"):
            wants[Want("index_history", "members", "IN", "NIFTY500")] = now - HISTORY_EVERY
            if _fund_like(words):
                wants[Want("amfi", "search", "", words)] = now - SEARCH_EVERY
        replies = self._desk.get(wants)
        with self._db.shared() as conn:
            held = reading.look_up(conn, words, market, MOST)
        keys = dict.fromkeys([*held, *_named(replies)])
        found = _indices(words, market) + self._many(list(keys)[:MOST])
        if not found:
            failed = {w.source: r for w, r in replies.items() if not r.ok and r.code != "not_found"}
            raise as_gap(f"{words} is not in the lists on this computer", failed,
                         "" if failed else "not_here")  # fmt: skip
        return found[:MOST]

    def known(self, symbols: set[str], market: Market) -> set[str]:
        """What a list on this computer names, or a source has answered for before."""
        found = {s for s in symbols if _index(s, market)}
        if market == "FX":
            found |= {s for s in symbols if s[:3] in FX and s[3:] in ("", *FX, "INR")}
        if market == "CRYPTO":
            found |= symbols & {c for coin in COINS for c in (coin, coin.split("-")[0])}
        with self._db.shared() as conn:
            found |= reading.known(conn, PRICES[market], market, symbols - found)
        for code in {s for s in symbols - found if s.isdigit()} if market == "IN" else ():
            with suppress(DataGap):
                found |= {i.symbol for i in self.find_here(code, market) if i.symbol == code}
        return found

    def one(self, symbol: str, market: Market) -> Instrument:
        if made := _index(symbol, market):
            return made
        if found := self._many([(market, symbol)]):
            return found[0]
        # A number is a fund's; the others are searched the way the source writes them.
        key, why = symbol, {}
        if not symbol.isdigit() and market == "IN" and not symbol.endswith(".BO"):
            key = f"{symbol}.NS"
        for source in ("mfapi", "amfi") if symbol.isdigit() else ("yahoo",):
            want = Want(source, "search", "", key)
            reply = self._desk.one(want, datetime.now(UTC) - SEARCH_EVERY)
            if found := self._many([(market, symbol)]):
                return found[0]
            why[source] = reply if not reply.ok else "not found"
        raise as_gap(f"{symbol} is not known in {market}", why, "not_found")

    def _many(self, keys: list[tuple[str, str]]) -> list[Instrument]:
        found: dict[tuple[str, str], Instrument] = {}
        with self._db.shared() as conn:
            for market in {m for m, _ in keys}:
                mine = [s for m, s in keys if m == market]
                for symbol, rows in reading.instruments(conn, market, mine).items():
                    found[market, symbol] = self._merged(rows)
        return [found[k] for k in keys if k in found]

    def _merged(self, rows: list[dict]) -> Instrument:
        """The best source first; the others only fill what it leaves empty, and then their
        rights count too."""
        first, refs = dict(rows[0]), [self._about(rows[0])]
        for row in rows[1:]:
            more = {
                k: row[k]
                for k in ("isin", "sector", "industry", "listed_on", "delisted_on")
                if row[k] and not first[k]
            }
            if more:
                first |= more
                refs.append(self._about(row))
        first.pop("received_at")
        return Instrument(**{**first, "source": together(refs)})

    def _about(self, row: dict) -> SourceRef:
        return self._ref(row["source"], f"instrument:{row['symbol']}", row["received_at"])

    def renamed(self, symbols: Iterable[str]) -> dict[str, str]:
        """Old Indian names and the names those shares have now."""
        symbols = list(symbols)
        if not symbols:
            return {}
        since = datetime.now(UTC) - RENAMES_EVERY
        self._desk.one(Want("index_history", "renames", "IN"), since)
        with self._db.shared() as conn:
            renames = Renames(conn, symbols)
        found = {}
        for symbol in symbols:
            try:
                found[symbol], _ = renames.today(symbol, date.today())
            except DataGap:
                continue  # Two companies had the name, so nothing is put in its place.
        return {old: new for old, new in found.items() if new != old}

    # Index members

    def members(self, index: str, on: date) -> list[Instrument]:
        """A list the user saved from the exchange counts for the days around it; for all other
        days there is the open history of index members."""
        with self._db.shared() as conn:
            source, rows = "nse_files", reading.members(conn, "nse_files", index, on)
        rows = [r for r in rows if on <= r["known_to"] + LIST_LASTS]
        reply: Reply | None = None
        if not rows:
            source = "index_history"
            want = Want(source, "members", "IN", index)
            reply = self._desk.one(want, datetime.now(UTC) - HISTORY_EVERY)
            with self._db.shared() as conn:
                rows = reading.members(conn, source, index, on)
        if not rows:
            failed = {source: reply if reply and not reply.ok else "nothing for that day"}
            raise as_gap(f"the members of {index} on {on:%d %b %Y} are not known", failed)
        known_to = max(r["known_to"] for r in rows)
        if on > known_to + LIST_LASTS:
            raise DataGap(
                "members_old",
                f"the list of {index} ends on {known_to:%d %b %Y}. Finbuzz fetches the newest "
                "lists of the Nifty 50 and Nifty 500 once a week",
            )
        listed = max(r["received_at"] for r in rows)
        about = self._ref(source, f"members:{index}", listed)
        held = {i.symbol: i for i in self._many([("IN", r["symbol"]) for r in rows])}
        return [
            held[s].model_copy(update={"source": together([about, held[s].source])})
            if s in held
            else Instrument(symbol=s, market="IN", kind="share", name=s, source=about)
            for s in (r["symbol"] for r in rows)
        ]


def _fund_like(words: str) -> bool:
    return bool(FUND_WORDS & set(words.lower().split())) or words.isdigit()


def _named(replies: dict[Want, Reply]) -> list[tuple[str, ...]]:
    return [tuple(n.split(":", 1)) for r in replies.values() for n in r.names]


def _index(symbol: str, market: str) -> Instrument | None:
    if symbol in INDICES and INDICES[symbol][2] == market:
        money = "INR" if market == "IN" else "USD"
        return Instrument(symbol=symbol, market=market, kind="index", name=INDICES[symbol][0],
                          currency=money, source=OURS)  # fmt: skip
    if symbol in GLOBAL and market == "GLOBAL":
        return Instrument(symbol=symbol, market="GLOBAL",
                          kind="index" if symbol in WORLD_INDICES else "future",
                          name=GLOBAL[symbol][0], currency=WORLD_INDICES.get(symbol, "USD"),
                          source=OURS)  # fmt: skip
    return None


def _indices(words: str, market: str | None) -> list[Instrument]:
    want = words.lower().split()
    named = [(s, m, n) for s, (n, _, m) in INDICES.items()]
    named += [(s, "GLOBAL", n) for s, (n, _) in GLOBAL.items()]
    return [
        _index(symbol, where) for symbol, where, name in named
        if market in (None, where) and all(w in f"{symbol} {name}".lower() for w in want)
    ]  # fmt: skip
