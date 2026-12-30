"""Questions to made-up filings whose right page is known, for the trials of the search.

Written before any search was run on it. Filings are hard in one way: the same section of another
company or another year has nearly the same words. So each of five companies speaks of the same nine
subjects in two years, and only one of the ten pages on a subject answers a question. A third of the
questions use the words of the page, a third use other words, a third are Hindi in Latin letters or
name no company at all and ask for a thing that only one company has.
"""

from __future__ import annotations

COMPANIES = {
    "SAHCEM": "Sahyadri Cements Limited", "KAVBNK": "Kaveri Bank Limited",
    "MALFOOD": "Malabar Foods Limited", "NILSOFT": "Nilgiri Software Limited",
    "GANPHR": "Ganga Pharma Limited",
}  # fmt: skip
YEARS = ("FY2024", "FY2025")
SAID: dict[str, dict[str, tuple[str, str]]] = {
    "customers": {
        "SAHCEM": ("No dealer brings more than 4% of sales. The ten largest dealers bring 19%.",
                   "Government road contracts brought 23% of sales, against 15% a year ago."),
        "KAVBNK": ("The twenty largest borrowers hold 9.4% of all advances.",
                   "The twenty largest borrowers hold 12.8% of all advances."),
        "MALFOOD": ("One supermarket chain brings 31% of revenue.",
                    "One supermarket chain brings 38% of revenue, and may leave with 90 days' "
                    "notice."),
        "NILSOFT": ("A bank in the United States brings 27% of revenue.",
                    "The largest client ended its contract in March. It had brought 24% of "
                    "revenue."),
        "GANPHR": ("Three distributors in Europe bring 44% of exports.",
                   "Three distributors in Europe bring 41% of exports."),
    },
    "debt": {
        "SAHCEM": ("Long-term borrowings rose to 2,150 crore for the new grinding unit.",
                   "Long-term borrowings fell to 1,720 crore after two instalments were paid."),
        "KAVBNK": ("The capital adequacy ratio is 15.1%.",
                   "The capital adequacy ratio fell to 13.2%, which is above the rule of 11.5%."),
        "MALFOOD": ("The company has working capital loans of 310 crore and no other loans.",
                    "A lender may ask for early payment, because the interest cover fell below "
                    "2 times."),
        "NILSOFT": ("The company has no borrowings.", "The company has no borrowings. It pledged a "
                    "deposit of 40 crore for a guarantee."),
        "GANPHR": ("Loans in dollars of 95 million are not hedged.",
                   "Loans in dollars of 60 million are fully hedged with forward contracts."),
    },
    "auditor": {
        "SAHCEM": ("The auditor's opinion is unmodified.",
                   "The auditor draws attention to a dispute over limestone royalty of 214 crore."),
        "KAVBNK": ("The auditor's opinion is unmodified.", "The regulator found that bad loans were "
                   "reported 6% too low, and the bank corrected this."),
        "MALFOOD": ("The auditor resigned in October, after the board refused a longer audit.",
                    "The new auditor could not count the stock of two warehouses."),
        "NILSOFT": ("The auditor's opinion is unmodified.",
                    "Unbilled revenue of 180 crore was a key audit matter."),
        "GANPHR": ("The auditor reports a weakness in the control of product returns.",
                   "The weakness in the control of product returns was put right."),
    },
    "related": {
        "SAHCEM": ("Coal of 88 crore was bought from a firm of the promoter.",
                   "Coal of 141 crore was bought from a firm of the promoter."),
        "KAVBNK": ("Loans to relatives of directors are nil.",
                   "Loans to relatives of directors are nil."),
        "MALFOOD": ("Rent of 12 crore was paid to the chairman's family for the head office.",
                    "A loan of 65 crore was given to a company owned by the chairman's son."),
        "NILSOFT": ("Subsidiaries were paid 210 crore for work done abroad.",
                    "Subsidiaries were paid 240 crore for work done abroad."),
        "GANPHR": ("There were no related party transactions outside the ordinary course.",
                   "A plant was sold to the promoter for 33 crore, below its book value."),
    },
    "capacity": {
        "SAHCEM": ("Kilns ran at 74% of capacity.", "Kilns ran at 83% of capacity."),
        "KAVBNK": ("The bank has 1,240 branches.", "The bank closed 60 branches and has 1,180."),
        "MALFOOD": ("The spice plant at Kochi ran in two shifts.",
                    "A fire stopped the spice plant at Kochi for eleven weeks."),
        "NILSOFT": ("The company employs 41,000 people. 14% of them left during the year.",
                    "The company employs 38,500 people. 21% of them left during the year."),
        "GANPHR": ("The plant at Baddi passed the inspection of the United States regulator.",
                   "The United States regulator sent a warning letter for the plant at Baddi."),
    },
    "tax": {
        "SAHCEM": ("The tax department claims 76 crore for transfer of power between units.",
                   "The claim of 76 crore for transfer of power was dropped."),
        "KAVBNK": ("Deferred tax assets are 640 crore.", "Deferred tax assets are 910 crore, which "
                   "count only partly as capital."),
        "MALFOOD": ("GST on ready mixes is disputed: 18% instead of 5%, together 52 crore.",
                    "The tribunal decided for the company on GST for ready mixes."),
        "NILSOFT": ("Units in special zones paid a lower tax rate of 17%.",
                    "The tax holiday of the special zones ended, and the rate rose to 25%."),
        "GANPHR": ("A tax credit for research of 38 crore was used.",
                   "The tax credit for research was refused, and 38 crore are in dispute."),
    },
    "dividend": {
        "SAHCEM": ("The board proposes a dividend of 3.50 rupees a share.",
                   "The board proposes no dividend, to keep money for the new kiln."),
        "KAVBNK": ("The board proposes a dividend of 1.20 rupees a share.",
                   "The board proposes a dividend of 0.80 rupees a share."),
        "MALFOOD": ("The board proposes a dividend of 9 rupees a share.",
                    "The dividend is cut to 2 rupees a share."),
        "NILSOFT": ("Shares of 1,500 crore were bought back at 640 rupees each.",
                    "The board proposes a special dividend of 18 rupees a share."),
        "GANPHR": ("The board proposes a dividend of 5 rupees a share.",
                   "The board proposes a bonus of one share for each share held."),
    },
    "outlook": {
        "SAHCEM": ("Demand should grow by 7% with public works.",
                   "Prices are under pressure, as two rivals add 11 million tonnes in the south."),
        "KAVBNK": ("The bank wants to grow its lending by 15%.",
                   "Small loans without security will be reduced, because more of them fail."),
        "MALFOOD": ("Twelve new products are planned.",
                    "The company will leave the market for frozen meals."),
        "NILSOFT": ("Clients spend less on new projects.",
                    "Clients ask for lower prices, as programs now write part of the code."),
        "GANPHR": ("Four new medicines wait for approval in Europe.",
                   "The patent on the best-selling tablet for blood pressure ends in 2027."),
    },
    "pledge": {
        "SAHCEM": ("The promoters have pledged 28% of their shares.",
                   "The promoters have pledged 41% of their shares."),
        "KAVBNK": ("The bank has no promoter.", "The bank has no promoter."),
        "MALFOOD": ("None of the promoters' shares are pledged.",
                    "The promoters have pledged 9% of their shares for a private loan."),
        "NILSOFT": ("None of the promoters' shares are pledged.",
                    "None of the promoters' shares are pledged."),
        "GANPHR": ("The promoters sold 4% of the company in the market.",
                   "A foreign fund bought 6% of the company from the promoters."),
    },
}
SECTIONS = {
    "customers": "Concentration", "debt": "Borrowings and capital", "auditor": "Auditor's report",
    "related": "Related party transactions", "capacity": "Operations", "tax": "Taxes",
    "dividend": "Dividend and shares", "outlook": "Outlook", "pledge": "Shareholding",
}  # fmt: skip
BEFORE = "This part of the report is read together with the accounts and their notes. "

# What is asked, and the page that answers it: company, year, subject.
ASKED = {
    "same words": [
        ("How much of Kaveri Bank's advances do the twenty largest borrowers hold in FY2025?",
         ("KAVBNK", 1, "customers")),
        ("Sahyadri Cements long-term borrowings FY2024", ("SAHCEM", 0, "debt")),
        ("What did the auditor of Malabar Foods say about stock in warehouses?",
         ("MALFOOD", 1, "auditor")),
        ("Capital adequacy ratio of Kaveri Bank in FY2024", ("KAVBNK", 0, "debt")),
        ("How many people does Nilgiri Software employ in FY2025?", ("NILSOFT", 1, "capacity")),
        ("Which share of revenue does one supermarket chain bring at Malabar Foods in FY2024?",
         ("MALFOOD", 0, "customers")),
        ("Pledged shares of the promoters of Sahyadri Cements in FY2025",
         ("SAHCEM", 1, "pledge")),
        ("Ganga Pharma dividend FY2024", ("GANPHR", 0, "dividend")),
        ("Kiln capacity used at Sahyadri Cements FY2025", ("SAHCEM", 1, "capacity")),
        ("Loans in dollars of Ganga Pharma that are not hedged", ("GANPHR", 0, "debt")),
    ],
    "other words": [
        ("Did Nilgiri Software lose its biggest customer?", ("NILSOFT", 1, "customers")),
        ("Is staff turnover at Nilgiri Software getting worse in FY2025?",
         ("NILSOFT", 1, "capacity")),
        ("Did Malabar Foods lend money to the owner's family?", ("MALFOOD", 1, "related")),
        ("Could creditors demand their money back early from Malabar Foods?",
         ("MALFOOD", 1, "debt")),
        ("Why did the accounts checker of Malabar Foods step down?", ("MALFOOD", 0, "auditor")),
        ("Is Ganga Pharma in trouble with the American drug authority?",
         ("GANPHR", 1, "capacity")),
        ("When does Ganga Pharma lose protection for its top drug?", ("GANPHR", 1, "outlook")),
        ("Did Kaveri Bank hide bad debts?", ("KAVBNK", 1, "auditor")),
        ("What competition does Sahyadri Cements fear?", ("SAHCEM", 1, "outlook")),
        ("Did insiders get an asset cheaply from Ganga Pharma?", ("GANPHR", 1, "related")),
    ],
    "no name or Hinglish": [
        ("Which company was hit by a fire?", ("MALFOOD", 1, "capacity")),
        ("Which company gives a bonus share?", ("GANPHR", 1, "dividend")),
        ("Which company bought back its own shares?", ("NILSOFT", 0, "dividend")),
        ("Which bank closed branches?", ("KAVBNK", 1, "capacity")),
        ("Whose tax holiday came to an end?", ("NILSOFT", 1, "tax")),
        ("Kis company ne dividend nahi diya?", ("SAHCEM", 1, "dividend")),
        ("Malabar Foods ke promoter ne kitne share girvi rakhe?", ("MALFOOD", 1, "pledge")),
        ("Kaveri Bank kis tarah ke loan kam karega?", ("KAVBNK", 1, "outlook")),
        ("Sahyadri Cements ka limestone royalty jhagda", ("SAHCEM", 1, "auditor")),
        ("Ganga Pharma ke promoter ne share kisko beche?", ("GANPHR", 1, "pledge")),
    ],
}


def pages() -> list[dict]:
    """Ninety pages: symbol, period, section, page number and text."""
    return [
        {"id": (symbol, year, subject), "symbol": symbol, "period": YEARS[year],
         "title": f"{COMPANIES[symbol]} annual report {YEARS[year]}",
         "section": SECTIONS[subject], "page": 40 + 3 * n, "text": BEFORE + said[symbol][year]}
        for symbol in COMPANIES for year in (0, 1)
        for n, (subject, said) in enumerate(SAID.items())
    ]  # fmt: skip
