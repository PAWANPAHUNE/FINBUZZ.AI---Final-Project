"""Warning signs in the accounts, with the scores of Piotroski, Altman and Beneish."""

from __future__ import annotations

from collections.abc import Callable

from finbuzz.finance import accounts
from finbuzz.services.kit import Answer, Context, Fact, Table, capability
from finbuzz.services.research import reports
from finbuzz.services.research.common import SERVICE

UNITS = {"%": "percent", "x": "times", "shares": "shares"}
RESULT = {True: "passed", False: "not passed", None: "could not be checked"}


@capability(
    id="research.forensic", service=SERVICE, title="Forensic accounts check",
    does="Looks for warning signs in the yearly accounts and works out the scores of Piotroski, "
    "Altman and Beneish. A figure that is missing gives no result, never a good one",
    items=("N-02",), private=True, example={"symbol": "INFY"},
)  # fmt: skip
def forensic(ctx: Context, given: reports.WithOwn) -> Answer:
    held = reports.load(ctx, given)
    reports.refuse_finance(held)
    now, last, before = held.back(0), held.back(1), held.back(2)
    nine = accounts.piotroski(now, last, before)
    altman, beneish = accounts.altman(now), accounts.beneish(now, last)
    signs = accounts.signs([y for y in (before, last, now) if y])
    done = [t for t in nine if t.passed is not None]
    there = [t for t in signs if t.passed is False]
    unknown = [t for t in (*nine, *signs) if t.passed is None]
    bare = [s for s in (altman, beneish) if s.value is None]
    gaps = bool(unknown or bare)
    notes = [
        *held.notes,
        *held.taken,
        "The scores were made on American companies and are not calibrated for India. A bad "
        "score is a reason to look closer, no proof of wrongdoing. A good one is no all-clear.",
    ]
    if held.guessed is False and given.known_on is None:
        notes.append("Later corrections of old figures replace what was first reported.")
    end = held.ends[-1]
    return Answer(
        headline=f"{len(there)} warning signs, and {sum(bool(t.passed) for t in done)} of the "
        f"{len(done)} Piotroski tests that could be done are passed, for the year to {end:%b %Y}."
        + (" A newer report should exist and is not in the data." if held.old else "")
        + (f" {len(unknown) + len(bare)} checks could not be done." if gaps else ""),
        facts=[
            Fact(label="Warning signs", value=len(there)),
            Fact(label="Signs that could not be checked",
                 value=sum(t.passed is None for t in signs)),
            Fact(label="Piotroski tests passed", value=sum(bool(t.passed) for t in done)),
            Fact(label="Piotroski tests that could be done", value=len(done), how="there are 9"),
            *_score("Altman Z''", altman, accounts.zone,
                    "above 2.6 safe, below 1.1 distress, between them grey"),
            *_score("Beneish M", beneish, _likeness,
                    "above -1.78 looks like companies that dressed up their profit"),
        ],
        tables=[
            Table(title="Warning signs", 
                  columns=["Test", "Result", "This", "Against", "In", "Missing"],
                  rows=[_row(t) for t in signs]),
            Table(title="Piotroski", columns=["Test", "Result", "This year", "Last year",
                                              "In", "Missing"], rows=[_row(t) for t in nine]),
            *held.beside,
            *(Table(title=f"Parts of {name}", columns=["Part", "Adds"],
                    rows=[[n, round(v, 3)] for n, v in s.parts])
              for name, s in (("Altman", altman), ("Beneish", beneish)) if s.parts),
        ],
        notes=notes, output_class="security_opinion", as_of=end, market=given.market,
        status="stale" if held.old else "partial" if gaps else "ok",
        reason_code="old_report" if held.old else "missing_figures" if gaps else "",
        data={
            "year_end": end, "piotroski": {"passed": sum(bool(t.passed) for t in done),
                                           "done": len(done)},
            "altman": altman.value, "beneish": beneish.value,
            "signs": [t.name for t in there], "unknown": [t.name for t in unknown],
            "years": {str(k): v for k, v in held.years.items()},
        },
    )  # fmt: skip


def _likeness(value: float) -> str:
    return "above the line" if value > accounts.BENEISH_LINE else "below the line"


def _score(name: str, score: accounts.Score, says: Callable[[float], str], how: str) -> list[Fact]:
    if score.value is None:
        return [Fact(label=name, value="not scored"),
                Fact(label=f"Missing for {name}", value=", ".join(score.missing))]  # fmt: skip
    return [Fact(label=name, value=round(score.value, 2), how=how),
            Fact(label=f"{name} says", value=says(score.value))]  # fmt: skip


def _row(t: accounts.Test) -> list:
    times = 100 if t.unit == "%" else 1
    shown = ["" if v is None else round(v * times, 2) for v in (t.now, t.last)]
    return [t.name, RESULT[t.passed], *shown, UNITS[t.unit], ", ".join(t.missing)]
