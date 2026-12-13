import os
import pickle
import tempfile
import threading

from pathlib import Path
from typing import List

from rank_bm25 import BM25Okapi


BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent


class BM25Indexer:

    def __init__(self):

        self.documents: List = []
        self.tokenized_docs: List = []
        self.bm25: BM25Okapi | None = None

        # Protect shared index operations
        self._lock = threading.RLock()

        self.storage_path = (
            BASE_DIR
            / "storage"
            / "bm25"
            / "bm25_store.pkl"
        )

        self.storage_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.load()

    # ======================================================
    # ADD DOCUMENTS
    # ======================================================

    def add_documents(self, chunks):

        valid_chunks = [
            chunk
            for chunk in chunks
            if chunk.page_content.strip()
        ]

        if not valid_chunks:
            return

        # Only one thread can modify the index at a time
        with self._lock:

            existing_ids = {
                chunk.metadata.get("chunk_id")
                for chunk in self.documents
                if chunk.metadata.get("chunk_id")
            }

            new_chunks = []

            for chunk in valid_chunks:

                chunk_id = chunk.metadata.get("chunk_id")

                # Prevent duplicate chunks during retry
                if chunk_id and chunk_id in existing_ids:
                    continue

                new_chunks.append(chunk)

                if chunk_id:
                    existing_ids.add(chunk_id)

            if not new_chunks:
                return

            documents = self.documents + new_chunks

            tokenized_docs = self.tokenized_docs + [
                chunk.page_content.strip().lower().split()
                for chunk in new_chunks
            ]

            bm25 = BM25Okapi(tokenized_docs)

            # Persist the new index before replacing
            # the existing in-memory state
            self._persist(
                documents,
                tokenized_docs
            )

            self.documents = documents

            self.tokenized_docs = tokenized_docs

            self.bm25 = bm25

    # ======================================================
    # SEARCH
    # ======================================================

    def search(self, query, top_k=7):

        with self._lock:

            if self.bm25 is None:
                return []

            tokenized_query = (
                query.lower().split()
            )

            scores = self.bm25.get_scores(
                tokenized_query
            )

            ranked = sorted(
                zip(
                    self.documents,
                    scores
                ),
                key=lambda x: x[1],
                reverse=True
            )

            return [
                chunk
                for chunk, _ in ranked[:top_k]
            ]

    # ======================================================
    # ATOMIC FILE PERSISTENCE
    # ======================================================

    def _persist(self, documents, tokenized_docs):

        data = {

            "documents": documents,

            "tokenized_docs": tokenized_docs

        }

        temp_path = None

        try:

            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=self.storage_path.parent,
                delete=False
            ) as f:

                temp_path = Path(f.name)

                pickle.dump(data, f)

            # Replace original file only after
            # temporary file is successfully written
            os.replace(
                temp_path,
                self.storage_path
            )

        finally:

            if temp_path and temp_path.exists():

                temp_path.unlink()

    # ======================================================
    # SAVE
    # ======================================================

    def save(self):

        with self._lock:

            self._persist(
                self.documents,
                self.tokenized_docs
            )

    # ======================================================
    # LOAD
    # ======================================================

    def load(self):

        with self._lock:

            if not self.storage_path.exists():
                return

            if self.storage_path.stat().st_size == 0:
                return

            with open(
                self.storage_path,
                "rb"
            ) as f:

                data = pickle.load(f)

            documents = data.get(
                "documents",
                []
            )

            tokenized_docs = data.get(
                "tokenized_docs",
                []
            )

            if len(documents) != len(tokenized_docs):

                raise ValueError(
                    "Invalid BM25 index"
                )

            bm25 = (
                BM25Okapi(tokenized_docs)
                if tokenized_docs
                else None
            )

            self.documents = documents

            self.tokenized_docs = tokenized_docs

            self.bm25 = bm25


# ==========================================================
# ONE SHARED BM25 INSTANCE PER BACKEND PROCESS
# ==========================================================

bm25_index = BM25Indexer()