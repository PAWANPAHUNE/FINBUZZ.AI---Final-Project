"""The story of a run: one shape for every kind, and nothing in it that was not saved."""

from __future__ import annotations

import json
import re
from pathlib import Path

from finbuzz.web.story.shape import View

from .conftest import HOME

PAGE = Path(__file__).parents[2] / "docs/architecture/harness-view.md"
FROM = {"Origin": HOME}


def test_the_examples_of_the_page_have_the_shape_that_is_sent():
    named = re.findall(r"\]\((harness-view/[a-z-]+\.json)\)", PAGE.read_text(encoding="utf-8"))
    assert len(named) == 4
    assert {PAGE.parent / one for one in named} == set((PAGE.parent / "harness-view").iterdir())
    for one in named:
        saved = json.loads((PAGE.parent / one).read_text(encoding="utf-8"))
        assert View.model_validate(saved).model_dump(mode="json") == saved, one


def test_only_the_owner_reads_the_story(asha, ravi, client):
    given = {"amount": 5000000, "yearly_rate": 8.5, "months": 240}
    made = asha.post("/api/capabilities/sums.loan/runs", headers=FROM, json={"given": given})
    where = f"/api/runs/{made.json()['id']}/harness"
    assert asha.get(where).json()["run"]["title"] == "Loan payment"
    assert ravi.get(where).status_code == 404
    assert client.get(where).status_code == 401
