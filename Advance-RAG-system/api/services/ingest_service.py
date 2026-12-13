from pathlib import Path
from uuid import uuid4

from app.ingestion.pipeline.ingestion_pipeline import (
    IngestionPipeline
)

from app.ingestion.registry.registry_manager import (
    RegistryManager
)


ROOT = Path(__file__).resolve().parent.parent.parent

INCOMING_DIR = ROOT / "data" / "incoming"


ALLOWED_EXTENSIONS = {

    ".pdf",
    ".docx",
    ".csv",
    ".txt",
    ".jpg",
    ".jpeg",
    ".png",

}


class IngestService:

    def __init__(self, queue_manager):

        self.queue_manager = queue_manager

        self.pipeline = IngestionPipeline(
            queue_manager
        )

    # ======================================================
    # INITIALIZE REGISTRY
    # ======================================================

    @staticmethod
    def initialize_registry():

        RegistryManager.initialize()

        print("Registry initialized.")

    # ======================================================
    # SAVE UPLOADED FILE
    # ======================================================

    @staticmethod
    def save_uploaded_file(
        filename: str,
        content: bytes
    ) -> Path:

        INCOMING_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        filename = Path(filename).name

        original = Path(filename)

        # Always generate a unique stored filename.
        # Avoid filename collision between concurrent users.

        destination = INCOMING_DIR / (
            f"{original.stem}_"
            f"{uuid4().hex}"
            f"{original.suffix}"
        )

        with open(destination, "xb") as f:

            f.write(content)

        return destination

    # ======================================================
    # SUBMIT SINGLE FILE
    # ======================================================

    def process_single_file(
        self,
        user_id: str,
        file_path: Path
    ):

        task_id = self.pipeline.run(
            user_id=user_id,
            file_path=file_path
        )

        return {

            "task_id": task_id,

            "file": file_path.name,

            "status": "pending",

            "message": "Document queued for ingestion."

        }

    # ======================================================
    # FULL PIPELINE
    # ======================================================

    async def run_full_pipeline(
        self,
        user_id: str,
        offset=0,
        limit=25
    ):

        return await self.pipeline.run_all(
            user_id=user_id,
            offset=offset,
            limit=limit
        )

    # ======================================================
    # GET TASK STATUS
    # ======================================================

    def get_task_status(
        self,
        task_id: str,
        user_id: str
    ):

        return self.queue_manager.tasks.get_status(
            task_id=task_id,
            user_id=user_id
        )

    # ======================================================
    # VALIDATION
    # ======================================================

    @staticmethod
    def validate_extension(filename: str):

        ext = Path(filename).suffix.lower()

        return ext in ALLOWED_EXTENSIONS

    @staticmethod
    def get_allowed_extensions():

        return sorted(ALLOWED_EXTENSIONS)