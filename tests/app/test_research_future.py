"""Which places of a long filing are read for promises. Made-up sentences."""

from __future__ import annotations

from finbuzz.services.research import future


def piece(number: int, text: str, section: str = "Management discussion") -> dict:
    return {"number": number, "page": number, "section": section, "text": text}


def test_the_clearest_undertaking_comes_first_and_formal_parts_are_left_out():
    vague = piece(1, "Demand will depend on the weather.")
    clear = piece(2, "Rain was good. We will open 40 stores by FY2027 for \u20b9 300 crore.")
    vote = piece(3, "The remote e-voting will begin at 9 am.", "Notice of the 12th meeting")
    note = piece(4, "The plan assets will be valued yearly.", "Notes to the accounts")
    past = piece(5, "Sales rose by 12% in the year.")
    found, formal = future.places([vague, clear, vote, note, past])
    assert [p["number"] for p in found] == [2, 1] and formal == 2


def test_when_only_formal_parts_speak_of_it_they_are_read():
    vote = piece(3, "The remote e-voting will begin at 9 am.", "Notice of the 12th meeting")
    assert future.places([vote]) == ([vote], 0)
