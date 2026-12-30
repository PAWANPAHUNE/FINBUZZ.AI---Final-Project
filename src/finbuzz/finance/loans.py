"""Loans with equal monthly payments."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Payment:
    month: int
    payment: float
    interest: float
    principal: float
    balance: float


def monthly_payment(amount: float, yearly_rate: float, months: int) -> float:
    rate = yearly_rate / 12
    if rate == 0:
        return amount / months
    grown = (1 + rate) ** months
    return amount * rate * grown / (grown - 1)


def schedule(amount: float, yearly_rate: float, months: int) -> list[Payment]:
    """Payments rounded to paise, as banks do. The last one clears what is left."""
    fixed, balance, made = round(monthly_payment(amount, yearly_rate, months), 2), amount, []
    for month in range(1, months + 1):
        interest = round(balance * yearly_rate / 12, 2)
        payment = round(balance + interest, 2) if month == months else fixed
        principal = round(payment - interest, 2)
        balance = round(balance - principal, 2)
        made.append(Payment(month, payment, interest, principal, balance))
    return made
