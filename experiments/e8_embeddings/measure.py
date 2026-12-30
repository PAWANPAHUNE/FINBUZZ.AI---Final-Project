"""E8: which small model finds the right passage, and what it costs on this Mac.

Each model runs in a process of its own, so the memory numbers do not mix. Meaning search only:
the whole search is measured by the app itself (`memory.quality`).

  python experiments/e8_embeddings/measure.py FOLDER_WITH_MODELS
"""

from __future__ import annotations

import json
import os
import resource
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "src"))

from finbuzz.memory import embed  # noqa: E402

CASES = HERE.parents[2] / "src/finbuzz/memory/cases/search.json"
MODELS = {
    "minilm": embed.ModelFile(
        id="paraphrase-multilingual-MiniLM-L12-v2", repo="", revision="faf4aa42", files={},
        onnx="model_optimized.onnx",
        known_as="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    ),
    "bge": embed.ModelFile(
        id="bge-small-en-v1.5", repo="", revision="aa8f8b06", files={},
        onnx="model_optimized.onnx", known_as="BAAI/bge-small-en-v1.5",
        before_question="Represent this sentence for searching relevant passages: ",
    ),
    "e5": embed.ModelFile(
        id="multilingual-e5-small-int8", repo="Xenova/multilingual-e5-small", revision="761b726d",
        files={}, onnx="model_int8.onnx", before_question="query: ", before_text="passage: ",
    ),
    "minilm-int8": embed.ModelFile(
        id="paraphrase-multilingual-MiniLM-L12-v2-int8", revision="2c4055b1", files={},
        repo="Xenova/paraphrase-multilingual-MiniLM-L12-v2", onnx="model_int8.onnx",
    ),
}


def peak_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1_048_576


def now_mb() -> float:
    said = subprocess.run(["ps", "-o", "rss=", "-p", str(os.getpid())], capture_output=True)
    return int(said.stdout) / 1024


def unit(vector: list[float]) -> list[float]:
    """fastembed returns MiniLM vectors of any length, so all are brought to length one."""
    size = sum(x * x for x in vector) ** 0.5
    return [x / size for x in vector]


def one(name: str, folder: Path) -> dict:
    from finbuzz.core.network import block_outside

    # The same rule as in the running programs; only `ps` may start, to read the memory.
    block_outside(programs={"ps"})
    cases = json.loads(CASES.read_text())
    before, start_mb, started = peak_mb(), now_mb(), time.perf_counter()
    model = embed.Local(MODELS[name], folder / name)
    model.question("warm up")
    load = time.perf_counter() - started
    started = time.perf_counter()
    held = model.texts([p["text"] for p in cases["passages"]])
    texts = (time.perf_counter() - started) / len(held)
    held = [unit(v) for v in held]
    ids, marks, times = [p["id"] for p in cases["passages"]], [], []
    for q in cases["questions"]:
        started = time.perf_counter()
        asked = model.question(q["ask"])
        times.append(time.perf_counter() - started)
        scores = sorted(
            ((sum(a * b for a, b in zip(unit(asked), v, strict=True)), i)
             for v, i in zip(held, ids, strict=True)), reverse=True,
        )  # fmt: skip
        order = [i for _, i in scores]
        place = min((order.index(w) + 1 for w in q["wants"]), default=None)
        marks.append(
            {"ask": q["ask"], "kind": q["kind"], "split": q["split"], "place": place,
             "top": round(scores[0][0], 3),
             "right": round(max((s for s, i in scores if i in q["wants"]), default=0), 3)}
        )  # fmt: skip
    return {
        "model": MODELS[name].id, "load_s": round(load, 2), "text_ms": round(texts * 1000, 1),
        "question_ms": round(sorted(times)[len(times) // 2] * 1000, 1),
        "peak_mb": round(peak_mb() - before), "after_mb": round(now_mb() - start_mb), "marks": marks,
    }  # fmt: skip


def summary(found: dict) -> dict:
    asked = [m for m in found["marks"] if m["place"]]
    kinds = {k: [m for m in asked if m["kind"] == k] for k in dict.fromkeys(m["kind"] for m in asked)}

    def share(of: list, top: int) -> str:
        return f"{sum(m['place'] <= top for m in of)}/{len(of)}"

    return {
        **{k: v for k, v in found.items() if k != "marks"},
        "top1": share(asked, 1), "top5": share(asked, 5),
        "mrr": round(sum(1 / m["place"] for m in asked) / len(asked), 3),
        **{f"top5_{k}": share(v, 5) for k, v in kinds.items()},
    }  # fmt: skip


if __name__ == "__main__":
    if len(sys.argv) == 3:
        print(json.dumps(one(sys.argv[2], Path(sys.argv[1])), ensure_ascii=False))
    else:
        found = [
            json.loads(subprocess.run([sys.executable, __file__, sys.argv[1], name],
                                      capture_output=True, text=True, check=True).stdout)
            for name in MODELS
        ]  # fmt: skip
        (HERE.parent / "results.json").write_text(json.dumps(found, ensure_ascii=False, indent=1))
        print(json.dumps([summary(f) for f in found], indent=1))
