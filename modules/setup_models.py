"""
Run ONCE while connected to the internet:

    python setup_models.py

Downloads all-MiniLM-L6-v2 into  models/all-MiniLM-L6-v2/
After that VivaVoice scores answers with SBERT completely offline.
"""

import os
from pathlib import Path

# Allow the download for this one-time script.
os.environ.pop("HF_HUB_OFFLINE", None)
os.environ.pop("TRANSFORMERS_OFFLINE", None)

from sentence_transformers import SentenceTransformer

target = Path(__file__).resolve().parent / "models" / "all-MiniLM-L6-v2"

target.mkdir(parents=True, exist_ok=True)

model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

model.save(str(target))

print(f"Saved SBERT model to: {target}")
