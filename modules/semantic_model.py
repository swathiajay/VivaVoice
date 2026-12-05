"""
VivaVoice - Shared SBERT loader (offline-first)

Used by pdf_processor.py (retrieval) and answer_evaluator.py (scoring), so
the model is loaded only once.

Load order:
1. Path in the VIVAVOICE_SBERT_PATH environment variable
2. <project>/models/all-MiniLM-L6-v2/   (created by setup_models.py)
3. The local Hugging Face cache (local_files_only=True, no internet)

If none of these works, get_sentence_model() returns None and the callers
use their TF-IDF fallback.
"""

import logging
import os
from functools import lru_cache
from pathlib import Path


logger = logging.getLogger(__name__)

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

PROJECT_ROOT = Path(__file__).resolve().parent.parent

LOCAL_MODEL_DIR = PROJECT_ROOT / "models" / "all-MiniLM-L6-v2"


def _model_source():

    custom = os.getenv("VIVAVOICE_SBERT_PATH", "").strip()

    if custom and Path(custom).exists():
        return custom

    if LOCAL_MODEL_DIR.exists() and any(LOCAL_MODEL_DIR.iterdir()):
        return str(LOCAL_MODEL_DIR)

    return MODEL_NAME


@lru_cache(maxsize=1)
def get_sentence_model():

    # Stay offline: no Hugging Face token warnings, no network delays.

    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

    try:

        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(
            _model_source(),
            local_files_only=True
        )

    except Exception as error:

        logger.warning(
            "SBERT unavailable, TF-IDF fallback will be used: %s",
            error
        )

        return None


def is_sbert_available():

    return get_sentence_model() is not None


@lru_cache(maxsize=8)
def _embed_cached(texts):

    model = get_sentence_model()

    if model is None:
        return None

    return model.encode(
        list(texts),
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False
    )


def embed_texts(texts):
    """Return a (n, d) array of normalised embeddings, or None."""

    texts = [str(text or "") for text in texts]

    if not texts:
        return None

    try:

        return _embed_cached(tuple(texts))

    except Exception as error:

        logger.warning("Embedding failed: %s", error)

        return None
