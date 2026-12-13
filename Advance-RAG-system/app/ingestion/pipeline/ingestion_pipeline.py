import asyncio

from app.ingestion.scanner.local_scanner import (
    LocalScanner
)


class IngestionPipeline:

    def __init__(self, queue_manager):

        self.queue_manager = queue_manager

    # ======================================================
    # SINGLE FILE INGESTION
    # ======================================================

    def run(self, user_id, file_path):

        task_id = self.queue_manager.submit(
            user_id=user_id,
            file_path=str(file_path)
        )

        return task_id

    # ======================================================
    # FULL PIPELINE SCAN - BOUNDED BATCH
    # ======================================================

    async def run_all(
        self,
        user_id,
        offset=0,
        limit=25
    ):

        # Offload synchronous directory scanning
        files = await asyncio.to_thread(
            lambda: sorted(
                map(str, LocalScanner.scan())
            )
        )

        selected_files = files[offset:offset + limit]

        task_ids = []

        for file_path in selected_files:

            try:

                task_id = self.run(
                    user_id,
                    file_path
                )

                task_ids.append(task_id)

            except asyncio.QueueFull:

                # Stop submitting when capacity is reached
                break

        next_offset = offset + len(task_ids)

        return {

            "files_found": len(files),

            "tasks_queued": len(task_ids),

            "task_ids": task_ids,

            "remaining_files": max(
                0,
                len(files) - next_offset
            ),

            "next_offset": (
                next_offset
                if next_offset < len(files)
                else None
            )

        }