import threading

from contextlib import (
    contextmanager,
    closing
)

from app.ingestion.registry.db import (
    get_connection
)


class RegistryManager:

    # Hashes of documents currently being processed
    _processing = set()

    # Protect the shared processing set
    _condition = threading.Condition()

    # ======================================================
    # INITIALIZE DATABASE
    # ======================================================

    @staticmethod
    def initialize():

        with closing(get_connection()) as conn:

            with conn:

                conn.execute('''
                    CREATE TABLE IF NOT EXISTS file_registry (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        file_path TEXT UNIQUE,
                        file_hash TEXT,
                        ingested_at TIMESTAMP
                            DEFAULT CURRENT_TIMESTAMP
                    )
                ''')

                conn.execute('''
                    CREATE INDEX IF NOT EXISTS
                    idx_file_registry_hash
                    ON file_registry(file_hash)
                ''')

    # ======================================================
    # CHECK IF ALREADY PROCESSED
    # ======================================================

    @staticmethod
    def is_processed(file_hash: str) -> bool:

        with closing(get_connection()) as conn:

            cursor = conn.execute(
                '''
                SELECT id
                FROM file_registry
                WHERE file_hash = ?
                LIMIT 1
                ''',
                (file_hash,)
            )

            result = cursor.fetchone()

        return result is not None

    # ======================================================
    # ATOMIC FILE CLAIM
    # ======================================================

    @classmethod
    @contextmanager
    def claim(cls, file_hash: str):

        claimed = False

        with cls._condition:

            # If another thread is processing this file,
            # wait until it finishes or fails
            cls._condition.wait_for(
                lambda: file_hash not in cls._processing
            )

            # Check whether the document is already indexed
            if not cls.is_processed(file_hash):

                # Reserve this file for the current thread
                cls._processing.add(file_hash)

                claimed = True

        try:

            yield claimed

        finally:

            if claimed:

                with cls._condition:

                    # Release file reservation
                    cls._processing.discard(file_hash)

                    # Notify waiting threads
                    cls._condition.notify_all()

    # ======================================================
    # MARK FILE AS PROCESSED
    # ======================================================

    @staticmethod
    def mark_processed(
        file_path: str,
        file_hash: str
    ):

        with closing(get_connection()) as conn:

            with conn:

                conn.execute(
                    '''
                    INSERT INTO file_registry (
                        file_path,
                        file_hash
                    )
                    VALUES (?, ?)

                    ON CONFLICT(file_path)
                    DO UPDATE SET
                        file_hash = excluded.file_hash,
                        ingested_at = CURRENT_TIMESTAMP
                    ''',
                    (file_path, file_hash)
                )