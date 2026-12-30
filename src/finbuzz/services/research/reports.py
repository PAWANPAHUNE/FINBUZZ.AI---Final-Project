"""The yearly figures of one company as they were known on a day, ready for the formulas."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap, Figure, Instrument
from finbuzz.services.kit import CannotDo, Context, Given, Table
from finbuzz.services.priced import priced
from finbuzz.services.research import filed, typed
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.unknown import pointed

_FINANCE = ("financ", "bank", "insur", "nbfc", "lending", "broker", "capital markets")
_NAMED = re.compile(r"\bbank\b|financ|insur|fincorp|finserv|finvest|\bcapital\b", re.I)
SAME_MONEY = 0.9
"""From this share of the figures on, one in another currency is a slip of the source."""
NOT_FINANCE = "Not finance"
"""The name of the box in the form."""
CURRENCY = {"IN": "INR", "US": "USD"}
OLD_DAYS = 460
"""A year's report that ended longer ago than this has a newer one that is due."""
PRICE_DAYS = 14


Own = Annotated[str, Field(max_length=4000, description=typed.HELP)]


class CompanyInput(Given):
    symbol: Symbol = Field(description="Exchange symbol of the company, such as INFY")
    market: Literal["IN", "US"] = Field("IN", description="IN for India, US for the United States")
    known_on: date | None = Field(
        None, description="Only what was public on this day. Empty: today"
    )


class WithOwn(CompanyInput):
    figures: Own = ""
    year_ends: int = Field(3, ge=1, le=12, description="Last month of its financial year")
    not_finance: bool = Field(
        False, description="You know that it is no bank, insurer or lender. Used only when no "
        "source names the business",
    )  # fmt: skip


@dataclass
class Reports:
    symbol: str
    market: str
    company: Instrument | None
    day: date
    years: dict[date, dict[str, float]]
    """By the last day of the year, oldest first."""
    currency: str
    guessed: bool = False
    """The day of publication of at least one figure is a safe late guess."""
    own: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    split: bool | None = None
    """The newest balance sheet tells short-term from long-term money. None: there is none."""

    beside: list[Table] = field(default_factory=list)
    """Where the results pages of the company and the data differ."""
    not_finance: bool = False
    """The person says so. It counts only where no source names the business."""

    @property
    def finance(self) -> bool | None:
        """A bank, insurer or lender. None: nothing shows it either way."""
        known = is_finance(self.company)
        return known if known is not None else self._guess[0]

    @property
    def _guess(self) -> tuple[bool | None, str]:
        """From what the person says, from the name, and from the form of the accounts."""
        if self.not_finance:
            return False, ""
        if self.company and _NAMED.search(self.company.name):
            return True, "its name looks like that of a bank, insurer or finance company"
        # In India only the form of accounts for other companies asks for this split.
        if self.market == "IN" and self.split is not None:
            return not self.split, ("its accounts are laid out like those of a bank, insurer or "
                                    "lender")  # fmt: skip
        return None, "its accounts do not show it"

    @property
    def why_finance(self) -> str:
        """Why the formulas for makers and traders do not fit, and what the person can do."""
        if is_finance(self.company):
            return "it is a bank, insurer or other finance company"
        return f"no source names its business, and {self._guess[1]}"

    @property
    def taken(self) -> list[str]:
        """Says where the kind of business comes from, when only the accounts show it."""
        if is_finance(self.company) is not None or self.finance is not False:
            return []
        if self.not_finance:
            return ["That this is no bank, insurer or lender is your word."]
        return ["No source names the business. The accounts tell short-term from long-term money, "
                "which banks, insurers and nearly all lenders in India do not, so this is taken "
                "as no finance company. If it is one, do not use this result."]  # fmt: skip

    @property
    def ends(self) -> list[date]:
        return list(self.years)

    def back(self, count: int) -> dict[str, float]:
        """The year that ended `count` years before the newest. Empty when there is none."""
        if not self.years:
            return {}
        wanted = self.ends[-1]
        for end, held in self.years.items():
            if abs((wanted - end).days - 365.25 * count) <= 15:
                return held
        return {}

    @property
    def old(self) -> bool:
        return bool(self.years) and (self.day - self.ends[-1]).days > OLD_DAYS


def load(ctx: Context, given: CompanyInput) -> Reports:
    try:
        own = typed.read(given.figures, given.year_ends) if isinstance(given, WithOwn) else []
    except ValueError as unclear:
        raise CannotDo(str(unclear), "figures") from None
    day = min(given.known_on or local_day(given.market), local_day(given.market))
    try:
        company = ctx.data.instrument(given.symbol, given.market)
    except DataGap:
        company = None
    pages = filed.of_years(ctx, given.symbol, given.market, day) if given.market == "IN" else []
    try:
        rows = ctx.data.figures(given.symbol, market=given.market, known_on=day)
    except DataGap as gap:
        if not own and not pages:
            raise pointed(gap) from None
        rows = []
    yearly = [f for f in rows if f.period == "year"]
    if not yearly and not own and not pages:
        raise DataGap("no_figures", f"no yearly figures of {given.symbol} were known on that day")
    yearly, slips = _one_currency(yearly)
    years: dict[date, dict[str, float]] = {}
    for f in sorted(yearly, key=lambda f: f.period_end):
        years.setdefault(f.period_end, {})[f.name] = f.value
    reports = Reports(given.symbol, given.market, company, day, years, _currency(yearly),
                      any(f.known_on_guessed for f in yearly), notes=slips,
                      split=_split(years),
                      not_finance=isinstance(given, WithOwn) and given.not_finance)  # fmt: skip
    _add_filed(reports, pages)
    _add_own(ctx, reports, own)
    _corrected_shares(ctx, reports)
    if reports.guessed:
        reports.notes.append(
            "The source gives no day of publication. The last day the law allows is taken, so a "
            "figure can be used some weeks late, never early."
        )
    if reports.old:
        reports.notes.append(f"The newest year ended on {reports.ends[-1]:%d %b %Y}. A newer "
                             "report should exist and is not in the data.")  # fmt: skip
    return reports


def _is_money(f: Figure) -> bool:
    return f.name not in ("shares", "eps") and len(f.unit) == 3


def _currency(rows: Sequence[Figure]) -> str:
    return next((f.unit for f in rows if _is_money(f)), "")


def _one_currency(rows: list[Figure]) -> tuple[list[Figure], list[str]]:
    """Without the few figures that a source gives in another currency than all the others."""
    units = Counter(f.unit for f in rows if _is_money(f))
    if len(units) < 2:
        return rows, []
    main, count = units.most_common(1)[0]
    if count < SAME_MONEY * units.total():
        raise DataGap("two_currencies", "the figures are in more than one currency")
    out = [f for f in rows if _is_money(f) and f.unit != main]
    named = ", ".join(f"{f.name.replace('_', ' ')} of {f.period_end:%b %Y}" for f in out[:5])
    return [f for f in rows if f not in out], [
        f"Left out, because the source gives it in {out[0].unit} and all the rest in {main}: "
        f"{named}."
    ]


def _split(years: dict[date, dict[str, float]]) -> bool | None:
    if not years or "total_assets" not in (newest := years[max(years)]):
        return None
    return {"current_assets", "current_liabilities"} <= newest.keys()


def in_money(ctx: Context, held: Reports, currency: str) -> Reports:
    """The accounts in the currency of the price. All years at one rate, so growth stays as the
    company reports it."""
    if held.currency in ("", currency):
        return held
    if currency != "INR":
        raise CannotDo(f"the accounts are in {held.currency} and the price in {currency}. The two "
                       "cannot be put side by side", "two_currencies")  # fmt: skip
    try:
        rates = ctx.data.series(f"fx.{held.currency.lower()}inr", known_on=held.day)
    except DataGap as gap:
        raise DataGap(gap.reason_code, f"the accounts are in {held.currency} and the price in "
                      f"{currency}, and there is no exchange rate: "
                      f"{gap.reason}") from None  # fmt: skip
    rate = max(rates, key=lambda r: r.period_end)
    if (held.day - rate.period_end).days > PRICE_DAYS:
        raise DataGap("old_rate", f"the accounts are in {held.currency}, and the newest exchange "
                      f"rate is of {rate.period_end:%d %b %Y}")  # fmt: skip
    years = {end: {n: v if n == "shares" else v * rate.value for n, v in year.items() if n != "eps"}
             for end, year in held.years.items()}  # fmt: skip
    return replace(held, years=years, currency=currency, notes=[
        *held.notes,
        f"The accounts are in {held.currency}. To set them against the price, all years are turned "
        f"into {currency} at the rate of {rate.period_end:%d %b %Y}, {rate.value:g}, so growth is "
        f"the growth in {held.currency}.",
    ])  # fmt: skip


def _add_filed(reports: Reports, pages: Sequence[filed.FromPages]) -> None:
    """Fills what the data lacks from saved results pages of the exchange, and names every figure
    that differs. The company alone and its whole group are never mixed in one table."""
    alone = not reports.years  # The data has nothing at all.
    for page in pages:
        what = f"“{page.title}”" + ("" if page.audited else ", which is not audited")
        table, compared, differ = filed.beside(page, reports.years, typed.TITLES)
        if reports.currency not in ("", "INR"):
            reports.notes.append(f"The figures of {what} are in INR and those of the data in "
                                 f"{reports.currency}, so they were not compared.")  # fmt: skip
            continue
        same_group = page.basis == "consolidated"
        put = []
        if same_group or alone:
            for end, year in page.years.items():
                held = reports.years.setdefault(end, {})
                new = {n: v for n, v in year.items() if n not in held}
                held.update(new)
                put += [f"{typed.TITLES.get(n, n).replace('_', ' ')} of {end:%b %Y}" for n in new]
            alone = False
            reports.years = dict(sorted(reports.years.items()))
            reports.currency = reports.currency or "INR"
            reports.split = _split(reports.years)
        if put:
            reports.notes.append(f"From {what}, because the data does not have them: "
                                 f"{', '.join(put)}.")  # fmt: skip
        if compared:
            reports.notes.append(
                f"{compared} yearly figures were compared with {what}: {differ or 'none'} differ "
                "by more than 1%." + ("" if same_group or not differ else " That page is of the "
                "company alone and the data of its whole group, so they must differ, and the page "
                "was not put into the accounts.")
            )  # fmt: skip
        if table:
            reports.beside.append(table)


def _add_own(ctx: Context, reports: Reports, own: Sequence[tuple[str, date, Decimal]]) -> None:
    clash = []
    money = CURRENCY[reports.market]
    if reports.currency not in ("", money) and any(name != "shares" for name, *_ in own):
        raise CannotDo(f"the accounts of {reports.symbol} are in {reports.currency}, and what you "
                       f"typed counts as {money}. The two cannot stand in one table, so leave your "
                       "figures out", "figures")  # fmt: skip
    for name, end, value in own:
        if end > reports.day:
            raise CannotDo("a figure of yours is from a year that is not over", "figures")
        held, title = reports.years.setdefault(end, {}), typed.TITLES[name]
        if name in held:
            clash.append(f"{title} of {end:%b %Y}")
            continue
        held[name] = float(value)
        reports.own.append(f"{title} of {end:%b %Y}")
    reports.years = dict(sorted(reports.years.items()))
    if own:
        ctx.own("figures you entered")
    if clash:
        reports.notes.append(f"The data already has {', '.join(clash)}. Yours was not used there.")
    if reports.own:
        reports.notes.append(f"From you, not from the data: {', '.join(reports.own)}.")


def _corrected_shares(ctx: Context, reports: Reports) -> None:
    """All share counts as if every split and bonus up to the day had already happened."""
    if not any("shares" in y for y in reports.years.values()):
        return
    try:
        actions = ctx.data.actions(reports.symbol, market=reports.market, known_on=reports.day)
    except DataGap as gap:
        for year in reports.years.values():
            year.pop("shares", None)
        reports.notes.append(f"Share counts are not used, because splits and bonuses are not "
                             f"known: {gap.reason}.")  # fmt: skip
        return
    reports.notes += actions.notes
    for end, year in reports.years.items():
        for a in actions:
            if "shares" in year and a.kind in ("split", "bonus") and a.ex_day > end:
                year["shares"] *= a.value


def is_finance(company: Instrument | None) -> bool | None:
    """None: nobody says what the company does."""
    if company is None or not (company.sector or company.industry):
        return None
    words = f"{company.sector} {company.industry}".lower()
    return any(w in words for w in _FINANCE)


def refuse_finance(held: Reports) -> None:
    """These formulas mean nothing for a bank, so it gets no score at all."""
    if is_finance(held.company):
        raise CannotDo(
            "this is a bank, insurer or other finance company. Its debt is its raw material, so "
            "these formulas give a wrong picture and no score is shown", "finance_company",
        )  # fmt: skip
    if held.finance is not False:
        raise CannotDo(
            f"{held.why_finance}. For finance companies these formulas are wrong. If you know that "
            f"it is none, tick “{NOT_FINANCE}”", "unknown_business",
        )  # fmt: skip


def price_on(ctx: Context, reports: Reports) -> tuple[float, date, str]:
    """The last real price of that day, its day and its currency."""
    try:
        bars = priced(ctx.data.bars(
            reports.symbol, reports.day - timedelta(PRICE_DAYS), reports.day,
            market=reports.market, adjusted=False, known_on=reports.day,
        ))  # fmt: skip
    except DataGap as gap:
        raise pointed(gap) from None
    return bars.last.close, bars.last.day, bars.currency
