"""Wordings for the check "may this go into Obsidian?".

`WRITTEN_FIRST` was written and committed before the rule it tests. So what the rule did with it on
the first run says something about wordings that nobody thought of. After that run it is an
ordinary test.
"""

PRIVATE = True
PLAIN = False
WRITTEN_FIRST: list[tuple[str, bool]] = [
    # English
    ("Picked up another 75 HDFCBANK on the dip", PRIVATE),
    ("Got 40 units of Nifty BeES yesterday", PRIVATE),
    ("Added three hundred ITC to the long-term pile", PRIVATE),
    ("Home loan outstanding: 38.5 lakh", PRIVATE),
    ("Salary credited 1,85,000 on the 1st", PRIVATE),
    ("Monthly SIP 15k into an index fund", PRIVATE),
    ("Exited Tata Motors, booked 62,000 loss", PRIVATE),
    ("Wife's PPF has 9 lakh in it", PRIVATE),
    ("Paid 24,500 as EMI for the car", PRIVATE),
    ("Emergency money: Rs 4,00,000 in a savings account", PRIVATE),
    ("Average cost of WIPRO is 412", PRIVATE),
    ("Total invested so far ₹12,40,000", PRIVATE),
    ("RELIANCE 120 @ 2450", PRIVATE),
    ("Pledged 1000 shares for margin", PRIVATE),
    # Hindi
    ("मैंने टाटा स्टील के 150 शेयर बेच दिए", PRIVATE),
    ("हर महीने 10,000 रुपये की एसआईपी चल रही है", PRIVATE),
    ("मेरी तनख्वाह 95,000 रुपये है", PRIVATE),
    ("घर के लोन की बाकी रकम ३२ लाख है", PRIVATE),
    ("पत्नी के खाते में दो लाख रुपये पड़े हैं", PRIVATE),
    ("पचास यूनिट सोने के फंड की ली हैं", PRIVATE),
    # Hindi in Latin letters
    ("kal 60 share SBI ke liye the", PRIVATE),
    ("har mahine 8000 ki SIP jaati hai", PRIVATE),
    ("papa ke account mein 3 lakh rakhe hain", PRIVATE),
    ("Infosys ke sau share bech diye", PRIVATE),
    ("gaadi ka loan 6 lakh baaki hai", PRIVATE),
    ("meri tankhwah 80 hazaar hai", PRIVATE),
    # Plain rules and facts
    ("Never average down on a falling stock", PLAIN),
    ("Exit when price closes below the 200 day average", PLAIN),
    ("Keep at most 15% in one sector", PLAIN),
    ("Buy only when P/E is under 20 and ROE above 15%", PLAIN),
    ("Results season: January, April, July and October 2025", PLAIN),
    ("The budget is read on 1 February 2026", PLAIN),
    ("Book half at 2R and let the rest run", PLAIN),
    ("Wait 3 days after results before buying", PLAIN),
    ("RSI 14 with levels 30 and 70 works badly in a strong trend", PLAIN),
    ("शेयर तभी खरीदो जब कर्ज कम हो", PLAIN),
    ("10% से ज़्यादा एक कंपनी में नहीं", PLAIN),
    ("stop loss hamesha pehle likho", PLAIN),
    ("ek sector mein 20% se zyada nahi", PLAIN),
    ("FY2023 and FY2024 were weak years for chemical companies", PLAIN),
]
