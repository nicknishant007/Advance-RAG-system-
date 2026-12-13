import asyncio
import logging

from concurrent.futures import (
    ThreadPoolExecutor
)

from app.ingestion.queue.scheduler import (
    FairScheduler
)

from app.ingestion.queue.task_manager import (
    TaskManager
)


logger = logging.getLogger(__name__)


class QueueManager:

    def __init__(self, config, process_file):

        self.max_workers = (
            config["workers"]["max_workers"]
        )

        self.consumer_count = (
            config["workers"]["consumer_count"]
        )

        if (
            self.max_workers < 1
            or self.consumer_count != self.max_workers
        ):
            raise ValueError(
                "Use one consumer per worker thread"
            )

        self.process_file = process_file

        self.scheduler = FairScheduler(
            config["queue"],
            config["scheduler"]
        )

        self.tasks = TaskManager()

        self.ready_queue = asyncio.Queue(
            maxsize=self.max_workers
        )

        # ONE SHARED THREAD POOL
        self.executor = ThreadPoolExecutor(
            max_workers=self.max_workers
        )

        # Notify scheduler when work becomes available
        self.wakeup = asyncio.Event()

        # Track whether all ingestion work has finished
        self.idle = asyncio.Event()
        self.idle.set()

        self.accepting = False

        self.background_tasks = []


    # ========================================================
    # START BACKGROUND TASKS
    # ========================================================

    async def start(self):

        self.accepting = True

        # One scheduler coroutine
        self.background_tasks = [
            asyncio.create_task(self.dispatch())
        ]

        # Multiple consumer coroutines
        self.background_tasks += [

            asyncio.create_task(self.consume())

            for _ in range(self.consumer_count)
        ]


    # ========================================================
    # SUBMIT INGESTION TASK
    # ========================================================

    def submit(self, user_id, file_path):

        if not self.accepting:

            raise RuntimeError(
                "Ingestion is not accepting tasks"
            )

        task = self.tasks.create(
            user_id,
            file_path
        )

        self.scheduler.add(task)

        self.tasks.add(task)

        self.idle.clear()

        self.wakeup.set()

        return task.task_id


    # ========================================================
    # SCHEDULER COROUTINE
    # ========================================================

    async def dispatch(self):

        while True:

            await self.wakeup.wait()

            self.wakeup.clear()

            while self.scheduler.active_total < self.max_workers:

                task = self.scheduler.next_task()

                if task is None:
                    break

                self.ready_queue.put_nowait(task)


    # ========================================================
    # BACKGROUND CONSUMER
    # ========================================================

    async def consume(self):

        loop = asyncio.get_running_loop()

        while True:

            task = await self.ready_queue.get()

            task.status = "running"

            try:

                chunks = await loop.run_in_executor(

                    self.executor,
                    self.process_file,
                    task.file_path

                )

                task.chunks_created = len(chunks)

                task.status = "completed"

            except Exception:

                logger.exception(
                    "Ingestion failed: %s",
                    task.task_id
                )

                task.error = "Ingestion failed"

                task.status = "failed"

            finally:

                # Release user's execution slot
                self.scheduler.complete(task.user_id)

                self.ready_queue.task_done()

                if (
                    self.scheduler.pending_count == 0
                    and self.scheduler.active_total == 0
                ):

                    self.idle.set()

                # Notify scheduler about available capacity
                self.wakeup.set()


    # ========================================================
    # GRACEFUL SHUTDOWN
    # ========================================================

    async def stop(self):

        # Stop accepting new ingestion tasks
        self.accepting = False

        # Wait for pending and running tasks
        await self.idle.wait()

        # Stop background coroutines
        for task in self.background_tasks:

            task.cancel()

        await asyncio.gather(
            *self.background_tasks,
            return_exceptions=True
        )

        # Release thread pool resources
        self.executor.shutdown(wait=True)