"""The funds you hold: worth, gain, and which of them pay a commission."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from finbuzz.data.contracts import DataGap
from finbuzz.finance import funds
from finbuzz.services import held
from finbuzz.services.funds.common import SERVICE, Fund
from finbuzz.services.held import HOLDINGS, Held
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.priced import priced
from finbuzz.services.saving import local_day
from finbuzz.services.words import show

MOST = 60
RECENT = 10


class MineInput(Given):
    holdings: HOLDINGS = held.typed(
        ". A fund is entered by its AMFI number, as: 122639, 250.123, 60.5"
    )
    file: UUID | None = held.statement()


@dataclass(frozen=True)
class _Line:
    held: Held
    fund: Fund
    value: Decimal
    day: date

    @property
    def worth(self) -> Decimal:
        return self.held.quantity * self.value

    @property
    def gain(self) -> Decimal | None:
        if self.held.average_cost is None:
            return None
        return self.worth - self.held.quantity * self.held.average_cost


@capability(
    id="funds.mine", service=SERVICE, title="Your funds",
    does="What your funds are worth, what they gained, which ones take a commission and which you "
    "hold twice", items=("X-AF-9",), private=True, slow=True,
    example={"holdings": "122639, 250.123, 60.5\n122640, 100, 55"},
)  # fmt: skip
def mine(ctx: Context, given: MineInput) -> Answer:
    today = local_day("IN")
    rows, notes = held.read(ctx, given.holdings, given.file)
    asked = [h for h in rows if h.symbol.isdigit()]
    if others := len(rows) - len(asked):
        notes.append(f"{others} holdings are no funds with an AMFI number and are left out.")
    if not asked:
        raise CannotDo("none of these is a fund. Enter the AMFI number of each", "no_fund")
    if len(asked) > MOST:
        raise CannotDo(f"{len(asked)} funds are too many at once. Take at most {MOST}")
    lines, missing = _look_up(ctx, asked, today)
    if not lines:
        raise CannotDo("no value of these funds is known. " + "; ".join(
            f"{s}: {w}" for s, w in missing.items()), "no_value")  # fmt: skip
    total = sum(x.worth for x in lines)
    gains = [x.gain for x in lines]
    commission = sum((x.worth for x in lines if x.fund.commission), Decimal(0))
    twice = _twice(lines)
    return Answer(
        headline=f"Your funds are worth {show(_two(total), 'INR')}. "
        f"{show(_two(commission / total * 100), '%')} of it is in plans that take a commission."
        + (f" Not in it, because no value is known: {', '.join(missing)}." if missing else ""),
        facts=[
            Fact(label="Worth in all", value=_two(total), unit="INR", how="units x last value"),
            Fact(label="Gain", value=None if None in gains else _two(sum(gains)), unit="INR",
                 how="worth - units x average cost, before tax"),
            Fact(label="In commission plans", value=_two(commission), unit="INR"),
            Fact(label="Funds", value=len(lines)),
        ],
        tables=[
            Table(title="One by one",
                  columns=["Fund", "Units", "Value", "Worth", "Part", "Gain", "Plan", "Option",
                           "Value of"],
                  units=["", "", "INR", "INR", "%", "INR", "", "", ""],
                  rows=[[x.fund.name, float(x.held.quantity), float(x.value), _two(x.worth),
                         _two(x.worth / total * 100), _two(x.gain),
                         "ETF" if x.fund.etf else "commission" if x.fund.commission else "direct",
                         x.fund.said.option or "not said", x.day]
                        for x in sorted(lines, key=lambda x: -x.worth)]),
            Table(title="Held twice", columns=["Fund", "Plans"], rows=twice),
            Table(title="Not counted", columns=["Fund", "Why"],
                  rows=[[s, w] for s, w in missing.items()]),
        ],
        charts=[Chart(title="Worth by fund", kind="bar", x=[x.fund.number for x in lines],
                      unit="INR", series={"Worth": [_two(x.worth) for x in lines]})],
        notes=[
            "A plan counts as one with commission when its name does not say direct. An ETF has no "
            "such plans.",
            "For the return a year of a fund open 'What a fund really gave'; what a commission "
            "cost you is in 'Direct against regular plan'.", *notes,
        ],
        data={"worth": _two(total), "commission": _two(commission), "missing": missing,
              "funds": {x.fund.number: _two(x.worth) for x in lines}},
        status="partial" if missing else "ok", reason_code="not_all_known" if missing else "",
        as_of=min(x.day for x in lines), market="IN",
    )  # fmt: skip


def _look_up(
    ctx: Context, asked: list[Held], today: date
) -> tuple[list[_Line], dict[str, str]]:  # fmt: skip
    lines, missing = [], {}
    for n, h in enumerate(asked, 1):
        ctx.progress(f"Reading fund {n} of {len(asked)}")
        try:
            last = priced(ctx.data.nav(h.symbol, today - timedelta(RECENT), today)).last
            name = ctx.data.instrument(h.symbol).name
        except DataGap as gap:
            missing[h.symbol] = gap.reason
            continue
        found = Fund(h.symbol, name, funds.read_name(name))
        lines.append(_Line(h, found, Decimal(str(last.close)), last.day))
    return lines, missing


def _twice(lines: list[_Line]) -> list[list]:
    by_fund: dict[str, list[_Line]] = {}
    for x in lines:
        by_fund.setdefault(x.fund.said.base, []).append(x)
    return [[xs[0].fund.name, ", ".join(x.fund.number for x in xs)]
            for xs in by_fund.values() if len(xs) > 1]  # fmt: skip


def _two(value: Decimal | None) -> float | None:
    return None if value is None else float(round(value, 2))
