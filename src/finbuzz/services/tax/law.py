"""The dated rules that a result used, and what its reader must know about them."""

from __future__ import annotations

from datetime import date

from finbuzz.data.contracts import DataGap, Rule
from finbuzz.services.kit import Context, Table
from finbuzz.services.rule_text import figure

FOR_REVIEW = "For review by a tax professional. This is a calculation and not tax advice."


TITLES = {
    "tax.cess": "Health and education cess",
    "tax.dividend_deducted": "Tax taken off dividends before you get them",
    "tax.dividend_deducted_above": "Dividends of one company free of that",
    "tax.equity.long_term": "Long gains on shares and share funds",
    "tax.equity.short_term": "Short gains on shares and share funds",
    "tax.equity.long_term_after": "Shares and share funds: long after",
    "tax.equity.long_term_free": "Long gains on shares free each year",
    "tax.gold.long_term_after": "Gold: long after",
    "tax.listed.long_term_after": "Listed units and bonds: long after",
    "tax.unlisted.long_term_after": "Units that are not listed: long after",
    "tax.other.long_term": "Other long gains",
    "tax.inflation_index": "Cost inflation index",
    "tax.specified_fund": "Funds that are always taxed like income",
    "tax.loss_carried": "Years a loss is carried on",
    "tax.bonus_stripping.shares": "Loss on shares bought shortly before a bonus",
    "tax.bonus_stripping.shares_perhaps": "The same, as other pages say it",
    "tax.bonus_stripping.units": "Loss on units bought shortly before a bonus",
    "sgb.redemption_tax_free": "Gold bonds given back to the RBI",
}
FIRST = {
    "tax": "Tax", "sgb": "Gold bond", "ppf": "PPF", "epf": "EPF", "nps": "NPS", "ssy": "SSY",
    "scss": "SCSS", "nsc": "NSC", "kvp": "KVP", "stt": "Transaction tax", "gst": "GST",
    "fo": "Futures and options", "lot": "Lot size",
}  # fmt: skip


def title(name: str) -> str:
    """The name of a rule as a reader knows it."""
    if name in TITLES:
        return TITLES[name]
    first, *rest = name.split(".")
    said = [FIRST.get(first, first.replace("_", " ").capitalize()), *rest]
    return ": ".join([said[0], " ".join(said[1:]).replace("_", " ")]).rstrip(": ")


class Law:
    """Asks the rule book and remembers each rule that was used."""

    def __init__(self, ctx: Context) -> None:
        self._data = ctx.data
        self.used: dict[tuple[str, date | None], Rule] = {}

    def __call__(self, name: str, on: date) -> object:
        rule = self._data.rule(name, on)
        self.used[rule.name, rule.start] = rule
        return rule.value

    def quiet(self, name: str, on: date) -> object:
        """The value of a rule that only helps to choose words. None when there is none."""
        try:
            return self._data.rule(name, on).value
        except DataGap:
            return None

    @property
    def unverified(self) -> list[str]:
        return sorted({r.name for r in self.used.values() if not r.verified})

    def notes(self) -> list[str]:
        names = ", ".join(title(n) for n in self.unverified)
        unsure = [f"Not verified against the official page: {names}."]
        return [FOR_REVIEW, *(unsure if self.unverified else [])]

    def table(self) -> Table:
        rules = sorted(self.used.values(), key=lambda r: (r.name, r.start or date.min))
        return Table(
            title="Rules that were used",
            columns=["Rule", "Value", "Unit", "From", "Verified", "Page"],
            rows=[
                [title(r.name), figure(r.value), r.unit, r.start, r.verified, r.link] for r in rules
            ],
        )
