"""Does a second look at the first pages put the right page higher? No network, no model service.

    python experiments/e10_filing_search/rerank.py experiments/e10_filing_search/found.json <folder of models>

The file holds, for each question of cases.py, the pages in the order in which the search of Finbuzz
gave them. The models are downloaded beforehand.
"""

import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import cases

FIRST = 20
MODELS = ("Xenova/ms-marco-MiniLM-L-6-v2", "jinaai/jina-reranker-v1-tiny-en")


def score(rows: list[tuple[str, tuple, list[tuple]]]) -> dict:
    """Kind to: right page first, right page among the first five, questions."""
    made = defaultdict(lambda: [0, 0, 0])
    for kind, right, ids in rows:
        for name in (kind, "all"):
            made[name][0] += ids[:1] == [right]
            made[name][1] += right in ids[:5]
            made[name][2] += 1
    return {k: tuple(v) for k, v in made.items()}


def main(found: str, models: str) -> None:
    pages = {p["id"]: p for p in cases.pages()}
    asked = json.loads(Path(found).read_text())
    for way in ("all", "words", "meaning"):
        rows = [(a["kind"], tuple(a["right"]), [tuple(i) for i in a[way]]) for a in asked]
        print("search,", way, score(rows))
    print("among the first", FIRST, sum(tuple(a["right"]) in map(tuple, a["all"][:FIRST])
                                        for a in asked), "of", len(asked))  # fmt: skip
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    for name in MODELS:
        model = TextCrossEncoder(name, cache_dir=models, threads=2, local_files_only=True)
        list(model.rerank("warm", ["up"]))
        for titled in (False, True):
            rows, took = [], []
            for a in asked:
                ids = [tuple(i) for i in a["all"][:FIRST]]
                texts = [(f"{pages[i]['title']}. " if titled else "") + pages[i]["text"]
                         for i in ids]  # fmt: skip
                start = time.perf_counter()
                points = list(model.rerank(a["ask"], texts))
                took.append(time.perf_counter() - start)
                order = sorted(range(len(ids)), key=lambda n: -points[n])
                rows.append((a["kind"], tuple(a["right"]), [ids[n] for n in order]))
            print(name, "with the title" if titled else "text only", score(rows),
                  f"slowest {max(took):.2f} s, middle {sorted(took)[len(took) // 2]:.2f} s")  # fmt: skip


if __name__ == "__main__":
    main(*sys.argv[1:3])
