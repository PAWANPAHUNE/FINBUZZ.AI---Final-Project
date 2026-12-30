"""Where a figure in an answer comes from is always said, or the figure goes."""

from __future__ import annotations

import pytest

from finbuzz.gym import work
from finbuzz.gym.run import start
from finbuzz.harness import numbers, runs
from finbuzz.harness.engine import advance
from finbuzz.skills.library import Library

from .fake_data import FakeData
from .fakes import Fake
from .gym_help import call, held, play, text, use

CHOSEN = "worked out from numbers the model chose"


def notes(run: dict) -> str:
    return "\n".join(run["result"]["payload"]["notes"])


def test_no_spelling_of_a_figure_passes_without_proof(db, founder) -> None:
    said = "A is ₹9,87,654(approx). B is 876543INR. C is 765432rupees. D is nine lakh. E is नौ लाख."
    run = play(db, founder, "Tell me", Fake(said, said, said))
    gone = numbers.REMOVED
    assert text(run) == f"A is {gone}(approx). B is {gone}. C is {gone}. D is {gone}. E is {gone}."
    assert held(run)["removed"] == 5


@pytest.mark.parametrize(
    "sum_", ["(10*10*10*10*10*9)+(10*10*10*10*8)+7*10*10*10", "987000", "9.87 * 10 ** 5"]
)
def test_a_sum_of_the_models_own_numbers_is_marked(db, founder, sum_) -> None:
    model = Fake(call(("calculate", {"expression": sum_})), "Your tax is ₹9,87,000.")
    run = play(db, founder, "What tax do I owe?", model)
    assert CHOSEN in notes(run) and "9,87,000" in notes(run)


def test_one_number_of_yours_does_not_hide_many_of_the_models(db, founder) -> None:
    built = "0 * 5000 + 10*10*10*10*10*9 + 10*10*10*10*8 + 7*10*10*10"
    model = Fake(call(("calculate", {"expression": built})), "Your tax is ₹9,87,000.")
    assert CHOSEN in notes(play(db, founder, "I earn 5000. What tax do I owe?", model))


def test_a_sum_with_your_numbers_is_not_marked(db, founder) -> None:
    sums = [("calculate", {"expression": "84200 * 17.5 / 100"}),
            ("calculate", {"expression": "{{r1.0}} * 12"})]  # fmt: skip
    model = Fake(
        call(use("sums.loan", amount=84200, yearly_rate=17.5, months=12)), call(*sums), "₹14,735."
    )
    run = play(db, founder, "17.5% of 84200, and a loan of it for 12 months?", model)
    assert CHOSEN not in notes(run) and "14,735" in text(run)


def test_a_small_value_that_the_model_chose_is_named_too(db, founder) -> None:
    model = Fake(call(use("sums.loan", amount=5000000, yearly_rate=9, months=240)), "Done.")
    run = play(db, founder, "A loan of 5000000 for 240 months", model)
    assert held(run)["assumed"] == ["9"]


def test_a_figure_that_only_a_method_holds_is_marked_where_it_stands(db, founder) -> None:
    body = Library(db, founder.tenant_id).read("position-sizer").text
    figure = next(n.text for n in numbers.find(body[:2000]) if not n.plain)
    end = f"Your figure is {figure}."
    model = Fake(call(("open", {"name": "position-sizer"})), end, end, end)
    run = play(db, founder, "What is my figure?", model)
    assert text(run) == f"Your figure is {figure} [from a method, not about you]."
    assert held(run)["from_methods"] == [figure] and "written method" in notes(run)


def test_what_a_program_prints_is_no_proof(db, founder) -> None:
    code = "use('sums.loan', amount=5000000, yearly_rate=8.5, months=240)\nprint(987654, 43391.16)"
    said = "The tax is ₹9,87,654 and the payment ₹43,391.16."
    groq, made = Fake(call(("program", {"code": code})), said, said, said), []
    task = "Loan of 5000000 at 8.5 for 240 months"

    def carry(run):
        order = work.Order(task, "master-orchestrator", engine="groq", programs=True)
        made.append(work.answer(work.carry(run, FakeData(), order)))
        run.update(result=None)

    run_id = start(db, founder, {"task": task})
    advance(db, founder.tenant_id, run_id, {"groq": groq}, carry, sleep=lambda _: None)
    assert runs.read(db, founder, run_id)["status"] == "done"
    assert made[0].headline == f"The tax is {numbers.REMOVED} and the payment ₹43,391.16."
