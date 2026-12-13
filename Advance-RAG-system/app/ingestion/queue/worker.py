import uuid

from app.ingestion.registry.hash import (
    generate_file_hash
)

from app.ingestion.registry.registry_manager import (
    RegistryManager
)

from app.ingestion.extractor.extractor_router import (
    ExtractorRouter
)

from app.ingestion.extractor.text_cleaner import (
    TextCleaner
)

from app.ingestion.extractor.metadata_builder import (
    MetadataBuilder
)

from app.ingestion.chunking.recursive_chunker import (
    RecursiveChunker
)

from app.ingestion.embedding.embedder import (
    Embedder
)

from app.ingestion.vectordb.qdrant_client import (
    QdrantManager
)

from app.ingestion.retrieval.bm25_index import (
    bm25_index
)


qdrant = QdrantManager()


class Worker:

    # ======================================================
    # PROCESS FILE
    # ======================================================

    @staticmethod
    def process(file_path):

        print(f"\nProcessing File: {file_path}")

        file_hash = generate_file_hash(
            file_path
        )

        # Atomically claim document for processing
        with RegistryManager.claim(file_hash) as claimed:

            if not claimed:

                print(f"Skipping: {file_path}")

                return []

            return Worker._process_document(
                file_path,
                file_hash
            )

    # ======================================================
    # ACTUAL INGESTION BUSINESS LOGIC
    # ======================================================

    @staticmethod
    def _process_document(
        file_path,
        file_hash
    ):

        # 1. Extract raw text
        raw_text = ExtractorRouter.extract(
            file_path
        )

        print(
            f"Raw text length: {len(raw_text)}"
        )

        # 2. Clean text
        cleaned_text = TextCleaner.clean(
            raw_text
        )

        # 3. Build metadata
        metadata = MetadataBuilder.build(
            file_path
        )

        # 4. Create chunks
        chunks = RecursiveChunker.chunk(
            cleaned_text,
            metadata
        )

        print(
            f"Chunks created: {len(chunks)}"
        )

        if not chunks:

            raise ValueError(
                "No chunks extracted from document"
            )

        texts = [
            chunk.page_content
            for chunk in chunks
        ]

        # 5. Generate embeddings
        embeddings = Embedder.embed(
            texts
        )

        print(
            f"Embeddings created: {len(embeddings)}"
        )

        # 6. Generate deterministic vector IDs
        ids = [

            str(
                uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"{file_hash}:{index}"
                )
            )

            for index in range(len(chunks))
        ]

        # Store chunk identity in metadata
        for chunk, chunk_id in zip(chunks, ids):

            chunk.metadata["chunk_id"] = chunk_id

        # 7. Store dense vectors
        qdrant.store_documents(
            ids,
            embeddings,
            chunks
        )

        print(
            f"Stored in Qdrant: {len(ids)} vectors"
        )

        # 8. Update shared sparse index
        bm25_index.add_documents(
            chunks
        )

        # 9. Mark successfully indexed document
        RegistryManager.mark_processed(
            file_path,
            file_hash
        )

        print(
            f"Processed Successfully: {file_path}"
        )

        return chunks