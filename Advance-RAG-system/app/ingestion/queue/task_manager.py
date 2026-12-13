from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4


@dataclass
class IngestionTask:

    task_id: str
    user_id: str
    file_path: str

    status: str = "pending"
    chunks_created: int = 0
    error: str | None = None


class TaskManager:

    def __init__(self):

        self.tasks = {}

    def create(self, user_id, file_path):

        return IngestionTask(
            uuid4().hex,
            user_id,
            str(file_path)
        )

    def add(self, task):

        self.tasks[task.task_id] = task

    def get_status(self, task_id, user_id):

        task = self.tasks.get(task_id)

        if task is None or task.user_id != user_id:
            return None

        return {
            "task_id": task.task_id,
            "file": Path(task.file_path).name,
            "status": task.status,
            "chunks_created": task.chunks_created,
            "error": task.error
        }