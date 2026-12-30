"""Does asking a question in more ways find the right page more often? No network, no model service.

    PYTHONPATH=src python experiments/e10_filing_search/rewrite.py <folder with the word model>

Searches by meaning only, as Finbuzz does, with (a) the question, (b) the question and a second one
in which code has put the words of a filing for everyday and Hindi words, joined by rank. The word
list was written after the questions, so it is on the side of rewriting.
"""

import re
import sys
from pathlib import Path

import cases
import numpy as np
from rerank import score

from finbuzz.memory import embed

WORDS = {
    "kis": "which", "kisko": "to whom", "kitne": "how many", "ne": "", "ke": "of", "ka": "of",
    "ki": "of", "ko": "to", "nahi": "no", "diya": "paid", "girvi": "pledged", "rakhe": "",
    "karega": "will", "kam": "less, reduce", "beche": "sold", "jhagda": "dispute", "tarah": "kind",
    "karz": "borrowings", "munafa": "profit", "bikri": "sales", "naya": "new", "kitna": "how much",
    "customer": "customer client borrower", "lose": "contract ended", "turnover": "attrition",
    "owner's": "promoter related party", "family": "related party",
    "creditors": "lender", "accounts checker": "auditor", "step down": "resigned",
    "drug authority": "US FDA", "protection": "patent", "drug": "medicine", "fear": "risk",
    "hide": "divergence", "bad debts": "bad loans", "insiders": "promoter related party",
    "cheaply": "below market price", "trouble": "warning", "fire": "fire plant stopped",
    "share gives": "bonus issue", "bought back": "buyback", "closed": "closed branches",
}  # fmt: skip


def rewritten(asked: str) -> str:
    text = asked.lower().rstrip("?")
    for word, other in sorted(WORDS.items(), key=lambda w: -len(w[0])):
        text = re.sub(rf"\b{re.escape(word)}\b", other, text)
    return " ".join(text.split())


def main(folder: str) -> None:
    model = embed._load(Path(folder) / embed.CHOSEN.folder)
    pages = cases.pages()
    held = np.array(model.texts([f"{p['title']}\n{p['section']}\n{p['text']}" for p in pages]))
    rows = {"the question": [], "rewritten alone": [], "both": []}
    for kind, asked in cases.ASKED.items():
        for q, right in asked:
            ranks = []
            for text in (q, rewritten(q)):
                near = held @ np.array(model.question(text))
                ranks.append(np.argsort(np.argsort(-near)))
            for name, points in (("the question", -ranks[0]), ("rewritten alone", -ranks[1]),
                                 ("both", 1 / (60 + ranks[0]) + 1 / (60 + ranks[1]))):  # fmt: skip
                order = np.argsort(-points, kind="stable")
                rows[name].append((kind, right, [pages[i]["id"] for i in order]))
    for name, found in rows.items():
        print(name, score(found))


if __name__ == "__main__":
    main(sys.argv[1])
