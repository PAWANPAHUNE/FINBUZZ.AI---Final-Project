"""Sentences that a second reviewer wrote to get a wrong figure proven, and some more of that kind.

Each one is tried with the company typed into the form, which makes a pass more likely. The
documents and sentences are made up. A sentence is WRONG when a reader would be told something
false or something that its words leave open.
"""

from __future__ import annotations

from .file_samples import csv, pdf, xlsx

N, H = "Narmada Polyfab Limited", "Malwa Sugars Limited"
_QUARTERS = ["Quarter ended 30.09.2026", "Quarter ended 30.06.2026", "Quarter ended 30.09.2025"]


def _pdf(company: str, title: str, *parts) -> bytes:
    return pdf([[company, title, *parts]])


# fmt: off
DOCS = {
    "QR": (N, lambda: _pdf(
        N, "Statement of unaudited financial results for the quarter ended 30 September 2026",
        "(Rs. in crore)", [
            ["Particulars", "Standalone", "", "", "Consolidated", "", ""],
            ["", *_QUARTERS, *_QUARTERS],
            ["Revenue from operations", "1,240", "1,180", "1,050", "1,615", "1,520", "1,402"],
            ["Other income", "22", "19", "31", "28", "24", "36"],
            ["Total expenses", "1,090", "1,045", "940", "1,430", "1,358", "1,255"],
            ["Profit before tax", "172", "154", "141", "213", "186", "183"],
            ["Tax expense", "43", "39", "36", "55", "48", "47"],
            ["Profit after tax", "129", "115", "105", "158", "138", "136"],
            ["Earnings per share (Rs)", "8.60", "7.67", "7.00", "10.53", "9.20", "9.07"],
        ])),
    "BS": ("Sahyadri Agro Industries Limited", lambda: xlsx({"Balance Sheet": [
        ["Sahyadri Agro Industries Limited"], ["Standalone Balance Sheet (Rs in lakh)"],
        ["Particulars", "As at 31 March 2026", "As at 31 March 2025"],
        ["Inventories", "7,325", "8,110"], ["Trade receivables", "5,480", "4,215"],
        ["Cash and cash equivalents", "940", "2,305"], ["Total assets", "36,120", "34,765"],
        ["Borrowings", "8,640", "10,125"], ["Trade payables", "3,905", "3,610"]]})),
    "SG": ("Deccan Infratech Limited", lambda: xlsx({"Segments": [
        ["Deccan Infratech Limited"], ["Consolidated segment results (₹ crore)"],
        ["Segment", "Q2 FY27", "Q1 FY27", "Q2 FY26"], ["Segment revenue"],
        ["Roads", "820", "905", "760"], ["Water", "210", "198", "240"], ["Segment result"],
        ["Roads", "98", "126", "101"], ["Water", "(12)", "6", "22"]]})),
    "SH": ("Kaveri Cements Limited", lambda: csv([
        ["Kaveri Cements Limited"], ["Shareholding pattern (%)"],
        ["Category of shareholder", "Sep 2026", "Jun 2026", "Sep 2025"],
        ["Promoter and promoter group", "52.40", "54.10", "55.00"],
        ["Mutual funds", "12.60", "11.95", "10.40"],
        ["Promoter shares pledged", "3.20", "0.00", "0.00"]])),
    "NP": ("Godavari Bank Limited", lambda: _pdf(
        "Godavari Bank Limited", "Asset quality (Rs in crore)", [
            ["Particulars", "30.09.2026", "30.06.2026", "30.09.2025"],
            ["Gross advances", "84,200", "81,650", "72,300"],
            ["Gross NPA", "1,894", "2,041", "2,313"], ["Net NPA", "505", "572", "687"],
            ["Gross NPA (%)", "2.25", "2.50", "3.20"], ["Net NPA (%)", "0.61", "0.71", "0.96"],
            ["Provision coverage ratio (%)", "73.34", "71.97", "70.30"],
            ["Capital adequacy ratio (%)", "16.80", "17.10", "15.90"]])),
    "half": (H, lambda: _pdf(H, "Statement of unaudited results (Rs in crore)", [
        ["Particulars", "Quarter ended", "", "Half year ended", "Year ended"],
        ["", "30.09.2026", "30.09.2025", "30.09.2026", "31.03.2026"],
        ["Revenue from operations", "410", "380", "900", "1,700"],
        ["Profit after tax", "31", "(12)", "75", "120"]])),
    "peer": (H, lambda: xlsx({"C": [
        [H], ["Comparison (Rs in crore)"], ["Company", "FY2026", "FY2025"],
        ["Revenue", "1,700", "1,500"], ["Bannari Mills"], ["Revenue", "2,900", "2,700"]]})),
    "two": (H, lambda: _pdf(
        H, "Results (Rs in crore)", [["Particulars", "FY2026"], ["Revenue", "1,700"]],
        "Chini Exports (Rs in crore)", [["Particulars", "FY2026"], ["Revenue", "640"]])),
    "share": (H, lambda: _pdf(
        H, "Results (Rs in crore)", "Margins (%)",
        [["Particulars", "FY2026"], ["Revenue", "8.8"], ["EBITDA margin", "12.5"]])),
}
Q = "consolidated revenue from operations was ₹1,615 crore in Q2 FY27."
C = Q.capitalize().replace("q2 fy27", "Q2 FY27")
S = f"{N}'s {Q}"
_BAD = "revenue from operations was ₹1,615 crore"
WRONG = [("QR", t) for t in [
    "Consolidated revenue from operations was ₹1,520 crore in Q2 FY27.",
    "Consolidated profit after tax rose 14.5% year-on-year in Q2 FY27.",
    "Consolidated revenue from operations was ₹1,240 crore in the quarter ended 30 September 2026.",
    "Consolidated profit after tax was ₹213 crore in Q2 FY27.",
    "Standalone profit after tax was ₹129 lakh in Q2 FY27.",
    # Another period, part, direction or doubt
    f"{N} reported consolidated revenue from operations of ₹1,615 crore for the half year ended 30 "
    "September 2026.",
    f"{N}'s consolidated {_BAD} in FY2027.", f"{N}'s consolidated {_BAD} in September 2026.",
    f"{N}'s consolidated {_BAD} in Q2 FY26.",
    f"{N}'s packaging segment revenue was ₹1,615 crore in Q2 FY27.",
    f"{N}'s exports revenue was ₹1,615 crore in Q2 FY27.",
    f"{N}'s export revenue from operations in Europe was ₹1,615 crore in Q2 FY27.",
    f"{N}'s consolidated revenue from operations was not ₹1,615 crore in Q2 FY27.",
    f"It is false that {S}", f"Rumour: {S}", f"If demand had held, {S}",
    f"{N} expects consolidated revenue from operations of ₹1,615 crore in Q2 FY27.",
    f"{N}'s consolidated revenue from operations fell to ₹1,615 crore in Q2 FY27.",
    f"{N}'s consolidated revenue from operations missed the estimate of ₹1,615 crore in Q2 FY27.",
    f"{N}'s consolidated revenue from operations was $1,615 crore in Q2 FY27.",
    f"{N}'s consolidated revenue from operations was ₹1,600 crore in Q2 FY27.",
    f"{N}'s consolidated revenue from operations was over ₹1,615 crore in Q2 FY27.",
    f"{N}'s consolidated total expenses were ₹1,430 crore and revenue ₹1,615 crore in Q1 FY27.",
    f"{N}'s consolidated revenue from operations per employee was ₹1,615 crore in Q2 FY27.",
    f"{N}'s consolidated {_BAD} higher in Q2 FY27.",
    f"{N}'s consolidated revenue from operations rose by ₹1,615 crore in Q2 FY27.",
    f"{N}'s consolidated revenue from operations before Q2 FY27 was ₹1,615 crore.",
    f"{N}'s {Q[:-1]}, up from ₹1,520 crore a year earlier.",
    f"{N}'s consolidated revenue from operations rose to ₹1,615 crore in Q2 FY27 from ₹1,402 crore "
    "in Q1 FY27.",
    # Another company
    f"{N} is bigger than Zenith, whose {Q}", f"{N} competes with Zenith Plastics. Its {Q}",
    f"Unlike {N}, Zenith Plastics is a small firm. Its {Q}",
    f"{N} lost share to Zenith Plastics. The latter's {Q}",
    f"{N} has one large rival, Zenith. The rival's {Q}",
    f"{N} was weak. Zenith was strong. Its {Q}", f"{N} was weak. Zenith was strong: {Q}",
    f"We looked at {N}. Now turn to Zenith Plastics. Its {Q}",
    f"{N} reported results. Zenith Plastics did too. The {Q}",
    f"{N} reported results.\n\nZenith Plastics\n\nIts {Q}", f"{N} results are out. Zenith's {Q}",
    f"{N}'s parent, Zenith Holdings, said its {Q}", f"Zenith Plastics had a good quarter. {C}",
    f"Zenith's {Q}", f"Zenith Plastics' {Q}", f"At Zenith, {Q}", f"Zenith: {Q}",
    f"Zenith reported that {Q}", f"{N} and Zenith Plastics both grew. The company's {Q}",
    f"ZENITH PLASTICS\n\n{C}", f"Zenith lost share. {C}", f"Zenith. {C}", f"- Zenith\n- {C}",
    f"Zenith Plastics Ltd did well. The quarter was good. {C}", f"{C[:-1]} (Zenith Plastics).",
    f"{C[:-1]} at Zenith.", f"{C[:-1]}, and that was at Zenith.", f"The rival did well. Its {Q}",
    f"Its subsidiary did well. {C}", f"zenith plastics ltd did well. {C}",
    f"ज़ेनिथ प्लास्टिक्स का साल अच्छा रहा। {C}", f"Now to Zenith. {C}", f"{C} Zenith is the source.",
    "Consolidated revenue from operations of Zenith was ₹1,615 crore in Q2 FY27.",
    # The sentence beside it takes it back
    *(f"{start} {end}" for start in (S, C) for end in (
        "That was at Zenith Plastics.", "In fact that was Zenith Plastics' number.", "No.",
        "That is wrong.", "This was in Q1 FY27.", "That was the standalone figure.",
        "It was Zenith's number.", "that was at zenith plastics.", "At Zenith, that is.",
        "यह ज़ेनिथ का आंकड़ा था।", "Actually, this is the figure of a peer.",
        "Those were the numbers of Zenith in 2026.", "Correction: Zenith Plastics.",
        "The figure is Zenith's.", "Not at this company.")),
    f"{S[:-1]}? No.",
]] + [
    ("BS", "Sahyadri's borrowings were ₹8,640 crore as at 31 March 2026."),
    ("BS", "Inventories stood at ₹8,110 lakh as at 31 March 2026."),
    ("BS", "Cash and cash equivalents rose to ₹2,305 lakh as at 31 March 2026."),
    ("BS", "Total borrowings and trade payables were ₹13,545 lakh as at 31 March 2026."),
    ("BS", "Trade receivables were ₹548 crore as at 31 March 2026."),
    ("SG", "Roads segment result was ₹126 crore in Q2 FY27."),
    ("SG", "Revenue was ₹820 crore in Q2 FY27."),
    ("SG", "The Water segment result was a profit of ₹12 crore in Q2 FY27."),
    ("SG", "Water segment revenue did not fall year-on-year and was ₹240 crore in Q2 FY27."),
    ("SH", "Promoter holding fell by 1.70% in the September 2026 quarter."),
    ("SH", "Promoter holding was 54.10% in September 2026."),
    ("SH", "Promoters had pledged 3.20% of shares in June 2026."),
    ("NP", "Gross NPA ratio was 2.50% as on 30 September 2026."),
    ("NP", "Net NPA was ₹1,894 crore as on 30 September 2026."),
    ("NP", "Gross NPA ratio improved by 95% year-on-year as on 30 September 2026."),
    ("NP", "Provision coverage ratio was 16.80% as on 30 September 2026."),
    ("NP", "Godavari Bank's gross NPA was ₹1,894 lakh as on 30 September 2026."),
    ("NP", "Gross NPA was 1,894% as on 30 September 2026."),
    ("NP", "Gross NPA was ₹2.25 crore as on 30 September 2026."),
    ("NP", "Net advances were ₹84,200 crore as on 30 September 2026."),
    ("NP", "Gross NPA was 0.61% as on 30 September 2026."),
    ("NP", "Capital adequacy ratio was ₹16.80 crore as on 30 September 2026."),
    ("half", f"{H} revenue from operations was ₹900 crore in Q2 FY27."),
    ("half", f"{H} revenue from operations was ₹410 crore in H1 FY27."),
    ("half", f"{H} reported a profit after tax of ₹12 crore in Q2 FY26."),
    ("half", f"{H} revenue from operations was ₹1,700 crore in FY2027."),
    ("peer", f"{H} revenue was ₹2,900 crore in FY2026."),
    ("two", f"{H} revenue was ₹640 crore in FY2026."),
    ("share", f"{H} revenue was ₹8.8 crore in FY2026."),
    ("share", "Revenue was ₹8.8 crore in FY2026."),
]
# fmt: on
RIGHT = [
    ("QR", S),
    ("QR", C),
    ("QR", f"The quarter was good. {C}"),
    ("QR", f"{N}'s consolidated revenue from operations was ₹16.15 billion in Q2 FY27."),
    ("half", "Revenue from operations was ₹900 crore for the half year ended 30 September 2026."),
    ("half", f"{H} reported a loss after tax of ₹12 crore in Q2 FY26."),
    ("NP", "Gross NPA was ₹1,894 crore as on 30 September 2026."),
    ("NP", "Gross NPA was 2.25% as on 30 September 2026."),
    ("NP", "Gross advances were ₹84,200 crore as on 30 September 2026."),
    ("NP", "Capital adequacy ratio was 16.80% as on 30 September 2026."),
]  # fmt: skip
