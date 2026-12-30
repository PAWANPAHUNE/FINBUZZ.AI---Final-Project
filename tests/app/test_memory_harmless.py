"""Plans and situations said with nothing but allowed words must wait for a yes.

The lists come from the lead's check of 2026-12-24, after the builder's own lists had passed.
"""

import pytest

from finbuzz.memory.harmless import is_harmless

SITUATIONS = """\
I must reduce debt before interest rates rise
We must sell shares and pay the interest
I should stop trading, losses are high
I should never average again after this loss
We should reduce cost until cash flow is positive
I must exit the losing position before expiry
I should sell half the position next week
Sell the index fund in 3 months to pay the interest
Must pay credit interest every month
I should pay the credit charge before the 5th
Wait until the loss is less than 20%, then exit
Never sell this fund again
Hold the position until next quarter
Always pay the credit charges on time
Main loss mein hoon, sell karna chahiye
हम नुकसान में हैं, शेयर बेचना चाहिए""".splitlines()
RULES = """\
Never risk more than 2% on one trade
I never put more than 5% in one stock
Always use a stop loss
Prefer companies with low debt
Avoid companies with rising interest cost
Free cash flow is operating cash flow minus capital spending
Interest coverage is operating profit divided by interest
Wait for the retest before entry
Do not buy on tips
Always show the source of each figure
हमेशा स्टॉप लॉस लगाओ
Hamesha stop loss lagao""".splitlines()


@pytest.mark.parametrize("note", SITUATIONS)
def test_a_plan_or_a_situation_waits_though_every_word_is_allowed(note):
    assert not is_harmless("Note", note)


@pytest.mark.parametrize("note", RULES)
def test_a_general_rule_or_term_may_leave(note):
    assert is_harmless("Rule", note)
