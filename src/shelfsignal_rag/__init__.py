"""Local, shared RAG implementation for ShelfSignal."""

import os

# FAISS and PyTorch both ship OpenMP runtimes on macOS. One thread avoids a
# native-runtime collision while keeping this small local corpus responsive.
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

from .service import RAGService

__all__ = ["RAGService"]
