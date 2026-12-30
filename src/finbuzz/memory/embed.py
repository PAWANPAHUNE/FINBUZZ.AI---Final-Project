"""Turns text into numbers that can be compared by meaning, with a small model on this computer.

The model file is downloaded once by `python -m finbuzz.memory.get_model`. After that nothing here
uses a network. Without the file, search works by words and by links, and says so.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Protocol

from finbuzz.memory.places import places

log = logging.getLogger("finbuzz")
PART_TOKENS = 100
"""The model reads 128 tokens at a time, so longer text is split and each part gets a vector."""
THREADS = 2
ONE = 1
"""Texts are read one by one. In a batch, the vector of a text in this small format depends a
little on its neighbours, so the same note could rank differently after a rebuild. It is as fast."""
MISSING = (
    "The search-by-meaning model is not on this computer, so this used words and links only. "
    "To add it, run: python -m finbuzz.memory.get_model"
)


@dataclass(frozen=True)
class ModelFile:
    """One exact version of a model: where it comes from, and the fingerprint of each file."""

    id: str
    """Saved with every vector. Vectors of two models are never compared."""
    repo: str
    revision: str
    onnx: str
    files: dict[str, str]
    """Path in the repository to SHA-256."""
    before_question: str = ""
    before_text: str = ""
    known_as: str = ""
    """The name fastembed knows it by. Empty: it is described to fastembed here."""

    @property
    def folder(self) -> str:
        return self.id.replace("/", "--")


# Why this one: experiments/e8_embeddings/README.md.
CHOSEN = ModelFile(
    id="multilingual-minilm-l12-int8@2c4055b1",
    repo="Xenova/paraphrase-multilingual-MiniLM-L12-v2",
    revision="2c4055b12046f11709e9df2c122e59ffbdc2f900",
    onnx="model_int8.onnx",
    files={
        "config.json": "05b570bff786faa5c4604152aa16f19f77ed6dfc31e47dd0f3dd987078693ac7",
        "onnx/model_int8.onnx": "d6ea442ff6a891daefed7c83b2f596fc5dc66bf697e4d006236f64f34bbcf4c8",
        "special_tokens_map.json":
            "06e405a36dfe4b9604f484f6a1e619af1a7f7d09e34a8555eb0b77b66318067f",
        "tokenizer.json": "b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441",
        "tokenizer_config.json":
            "3f5961b9ac86288cccdb97f32fb848d6187c78e1603958c53f3ea1f296b7d8a2",
    },
)  # fmt: skip


class Embedder(Protocol):
    id: str

    def texts(self, texts: list[str]) -> list[list[float]]: ...

    def question(self, text: str) -> list[float]: ...


class Local:
    """fastembed with a file that is already here."""

    def __init__(self, model: ModelFile, folder: Path) -> None:
        from fastembed import TextEmbedding

        self.id, self._held = model.id, model
        self._model = TextEmbedding(
            model.known_as or _describe(model), specific_model_path=str(folder), threads=THREADS,
            providers=["CPUExecutionProvider"], local_files_only=True,
        )  # fmt: skip

    def texts(self, texts: list[str]) -> list[list[float]]:
        given = [self._held.before_text + t for t in texts]
        return [v.tolist() for v in self._model.embed(given, batch_size=ONE)]

    def question(self, text: str) -> list[float]:
        return next(iter(self._model.embed([self._held.before_question + text]))).tolist()


def _describe(model: ModelFile) -> str:
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    known = {m["model"] for m in TextEmbedding.list_supported_models()}
    if model.repo not in known:
        TextEmbedding.add_custom_model(
            model=model.repo, pooling=PoolingType.MEAN, normalization=True,
            sources=ModelSource(hf=model.repo), dim=384, model_file=model.onnx,
        )  # fmt: skip
    return model.repo


def whole(model: ModelFile, folder: Path) -> bool:
    """Every file is here and is exactly the one we chose."""
    for path, wanted in model.files.items():
        file = folder / Path(path).name
        if not file.is_file() or fingerprint(file) != wanted:
            return False
    return True


def fingerprint(file: Path) -> str:
    with file.open("rb") as held:
        return hashlib.file_digest(held, "sha256").hexdigest()


@cache
def _load(folder: Path) -> Embedder | None:
    if not folder.is_dir():
        return None
    if not whole(CHOSEN, folder):
        log.error("the search model in %s is damaged; run: python -m finbuzz.memory.get_model",
                  folder)  # fmt: skip
        return None
    return Local(CHOSEN, folder)


def embedder() -> Embedder | None:
    """The model, kept in memory after its first use. None when its file is not here."""
    folder = places().models / CHOSEN.folder
    # A missing folder is not remembered, so the model is used as soon as it arrives.
    return _load(folder) if folder.is_dir() else None
