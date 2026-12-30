"""The company, the period and the quote of an answer, in /ask, in the Gym and beside a result."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from finbuzz.harness import belongs, numbers
from finbuzz.harness.belongs import NO_QUOTE, Known

from .fake_data import ALL_RIGHTS, LOCAL_ONLY, FakeData
from .fakes import Fake
from .gym_help import call, held, play, text, use
from .service_help import run_capability
from .test_ask import go

GONE = numbers.REMOVED
TOLD = (
    "I read that Alpha Motors sold goods for 1,200 crore in FY2025 and 1,000 crore in FY2024, and "
    "that Beta Foods sold for 900 crore in FY2025. Explain it in one sentence."
)
CASES = Path(__file__).parents[2] / "src/finbuzz/evals/cases"


def test_ask_sends_a_figure_of_another_company_back_once(db, founder) -> None:
    model = Fake("Beta Foods sold goods for 1,200 crore in FY2025.",
                 "Alpha Motors sold goods for 1,200 crore in FY2025.")  # fmt: skip
    run = go(db, founder, TOLD, model, Fake("no"))
    asked = model.seen[1][1].messages[-1]["content"]
    assert "1,200 crore (this is said of Alpha Motors, not of Beta Foods)" in asked
    assert run["result"]["payload"]["text"].startswith("Alpha Motors")
    assert run["result"]["payload"]["removed"] == 0


def test_ask_takes_out_what_stays_wrong(db, founder) -> None:
    said = (
        "Alpha Motors sold goods for 1,200 crore in FY2024. The report says "
        '"we will double our sales within three years".'
    )
    run = go(db, founder, TOLD, Fake(said, said, said), Fake("no"))
    payload = run["result"]["payload"]
    assert payload["text"] == (
        f"Alpha Motors sold goods for {GONE} in FY2024. The report says {NO_QUOTE}."
    )
    assert payload["removed"] == 2


def shares(rights) -> FakeData:
    data, first = FakeData(rights=rights), date.today() - timedelta(60)
    for symbol, last in (("INFY", 1537.35), ("TCS", 3105.6)):
        data.share(symbol, start=first, closes=[last - 30] * 29 + [last], name=symbol)
    return data


PRICES = (use("data.prices", symbol="INFY"), use("data.prices", symbol="TCS"))


@pytest.mark.parametrize("rights", [ALL_RIGHTS, LOCAL_ONLY])
def test_the_gym_knows_whose_price_it_is_even_if_no_model_sees_it(db, founder, rights) -> None:
    """The hidden price is named by its slot. The reason to write again names no value."""
    one, two = ("₹3,105.60", "₹1,537.35") if rights is ALL_RIGHTS else ("{{r1b.0}}", "{{r1.0}}")
    first = Fake(call(*PRICES), "Done.")
    seen = play(db, founder, "Look at INFY and TCS", first, data=shares(rights))
    refs = [p["step"] for p in held(seen)["parts"]]
    if rights is LOCAL_ONLY:
        one, two = f"{{{{{refs[1]}.0}}}}", f"{{{{ {refs[0]}.0 }}}}"
    bad = f"INFY has a last price of {one}. TCS has {two}."
    model = Fake(call(*PRICES), bad, bad, bad)
    run = play(db, founder, "Look at INFY and TCS", model, data=shares(rights))
    assert text(run) == f"INFY has a last price of {GONE}. TCS has {GONE}."
    sent = json.dumps([r.model_dump(exclude={"tools", "answer"}) for _, r in model.seen],
                      default=str, ensure_ascii=False)  # fmt: skip
    assert "this is said of TCS, not of INFY" in sent
    if rights is LOCAL_ONLY:
        assert "3,105" not in sent and "3105" not in sent
    good = f"INFY has a last price of {two}. TCS has {one}."
    run = play(db, founder, "Look at INFY and TCS", Fake(call(*PRICES), good), data=shares(rights))
    assert GONE not in text(run) and "3,105.6" in text(run)


def test_an_explanation_may_not_give_a_peer_the_figure_of_the_share(db, founder) -> None:
    from .test_research_value import ASK, made

    given = {**ASK, "peers": ["P1", "P2", "P3"]}
    data = made(profit=80)
    plain = run_capability(db, founder, "research.company", given, data=data)
    rows = next(t for t in plain["result"]["payload"]["tables"]
                if t["title"] == "Beside similar companies")  # fmt: skip
    # A price of 20 on 0.8 and on 1 of profit. Nothing of P1 is 25.
    assert [(r[0], r[-1]) for r in rows["rows"]][:2] == [("ALPHA", 25), ("P1", 10)]
    said = "P1 has a price of 25.00 times its profit."
    run = run_capability(db, founder, "research.company", given, data=data, explain=True,
                         groq=Fake(said, said, said))  # fmt: skip
    told = run["result"]["payload"]["text"]
    assert "25.00" not in told, told


def test_every_text_agrees_with_itself() -> None:
    """No false alarm on 190 questions and answers of the model exams."""

    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict | list):
            for part in value.values() if isinstance(value, dict) else value:
                yield from strings(part)

    texts = [t for f in CASES.glob("*.json") for t in strings(json.loads(f.read_text()))]
    assert len(texts) > 150
    assert [t for t in texts if belongs.wrong(t, Known(texts=(t,)))] == []
    assert [t for t in texts if belongs.misquoted(t, [t])] == []
