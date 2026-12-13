import asyncio
import logging
import os

from fastapi import (
    APIRouter,
    UploadFile,
    File,
    HTTPException,
    Request,
    Header,
    Query
)

from api.services.ingest_service import (
    IngestService
)


router = APIRouter()

logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 MB


# ==========================================================
# UPLOAD SINGLE DOCUMENT
# ==========================================================

@router.post("/upload", status_code=202)
async def upload_document(

    request: Request,

    file: UploadFile = File(...),

    x_user_id: str = Header(
        default="local-user",
        min_length=1,
        max_length=128
    )

):

    service = request.app.state.ingest_service

    filename = file.filename

    # 1. Validate filename
    if not filename:

        raise HTTPException(
            status_code=400,
            detail="Filename is required."
        )

    # 2. Validate file extension
    if not service.validate_extension(filename):

        raise HTTPException(
            status_code=400,
            detail="Unsupported file type."
        )

    # 3. Read uploaded file with a size limit
    content = await file.read(
        MAX_FILE_SIZE + 1
    )

    if not content:

        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty."
        )

    if len(content) > MAX_FILE_SIZE:

        raise HTTPException(
            status_code=413,
            detail="File exceeds the 20 MB limit."
        )

    # 4. Save file without blocking the event loop
    try:

        file_path = await asyncio.to_thread(
            service.save_uploaded_file,
            filename,
            content
        )

    except Exception:

        logger.exception("File saving failed")

        raise HTTPException(
            status_code=500,
            detail="Failed to save file."
        )

    # 5. Submit to shared queue
    try:

        result = service.process_single_file(
            user_id=x_user_id,
            file_path=file_path
        )

        # Return original filename to frontend
        result["stored_file"] = result["file"]

        result["file"] = filename

        return result

    except asyncio.QueueFull:

        # Remove uploaded file if task was not accepted
        await asyncio.to_thread(
            file_path.unlink,
            missing_ok=True
        )

        raise HTTPException(
            status_code=429,
            detail="Ingestion queue is full. Try again later."
        )

    except RuntimeError:

        await asyncio.to_thread(
            file_path.unlink,
            missing_ok=True
        )

        raise HTTPException(
            status_code=503,
            detail="Ingestion service is unavailable."
        )


# ==========================================================
# GET TASK STATUS
# ==========================================================

@router.get("/tasks/{task_id}")
async def get_task_status(

    task_id: str,

    request: Request,

    x_user_id: str = Header(
        default="local-user",
        min_length=1,
        max_length=128
    )

):

    service = request.app.state.ingest_service

    result = service.get_task_status(
        task_id=task_id,
        user_id=x_user_id
    )

    if result is None:

        raise HTTPException(
            status_code=404,
            detail="Task not found."
        )

    return result


# ==========================================================
# FULL PIPELINE SCAN
# ==========================================================

@router.post("/run", status_code=202)
async def run_full_pipeline(

    request: Request,

    x_user_id: str = Header(
        default="local-user",
        min_length=1,
        max_length=128
    ),

    offset: int = Query(default=0, ge=0),

    limit: int = Query(default=25, ge=1, le=25)

):

    # Local administrative testing only
    if os.getenv("ENABLE_LOCAL_SCAN") != "1":

        raise HTTPException(
            status_code=403,
            detail="Local directory scanning is disabled."
        )

    service = request.app.state.ingest_service

    try:

        result = await service.run_full_pipeline(
            user_id=x_user_id,
            offset=offset,
            limit=limit
        )

    except RuntimeError:

        raise HTTPException(
            status_code=503,
            detail="Ingestion service is unavailable."
        )

    if (
        result["tasks_queued"] == 0
        and result["remaining_files"] > 0
    ):

        raise HTTPException(
            status_code=429,
            detail="Ingestion queue is full."
        )

    return result