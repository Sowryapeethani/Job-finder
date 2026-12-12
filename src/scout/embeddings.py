"""Turning text into "meaning vectors" (embeddings) with a small local model (decision 0009).

`Embedder` is the tiny interface the rest of the code uses, so tests can plug in a fake and
Plan 4 can add a Gemini-based one without touching the matching code.
"""

import importlib.util
import logging
import os
from typing import Protocol

log = logging.getLogger(__name__)

MODEL_NAME = "BAAI/bge-small-en-v1.5"


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]:
        """One unit-length vector per text (so a dot product is the cosine similarity)."""


class LocalEmbedder:
    """bge-small running on this machine. The model (~130 MB) downloads on first use and is
    loaded only when `embed` is first called, so runs without new jobs stay fast."""

    def __init__(self, model_name: str = MODEL_NAME):
        self.model_name = model_name
        self._model = None

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self._model is None:
            # Windows can't make the symlinks the model cache likes; that is harmless, so hush it.
            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            from sentence_transformers import SentenceTransformer  # slow import: do it late

            log.info("Loading embedding model %s (first time downloads ~130 MB)", self.model_name)
            self._model = SentenceTransformer(self.model_name)
        vectors = self._model.encode(texts, normalize_embeddings=True, batch_size=32,
                                     show_progress_bar=False)
        return vectors.tolist()


def load_local_embedder() -> Embedder | None:
    """The local embedder, or None if the optional ML packages are not installed."""
    if importlib.util.find_spec("sentence_transformers") is None:
        return None
    return LocalEmbedder()
