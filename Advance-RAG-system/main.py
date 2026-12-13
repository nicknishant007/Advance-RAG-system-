import sys
import asyncio
import yaml

from pathlib import Path

from contextlib import asynccontextmanager


ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(ROOT))


from fastapi import FastAPI

from fastapi.middleware.cors import (
    CORSMiddleware
)

from fastapi.staticfiles import StaticFiles

from api.routes.chat import (
    router as chat_router
)

from api.routes.ingest import (
    router as ingest_router
)

from api.services.rag_service import (
    RAGService
)

from api.services.ingest_service import (
    IngestService
)

from app.ingestion.queue.queue_manager import (
    QueueManager
)


# ==========================================================
# APPLICATION LIFESPAN
# ==========================================================

@asynccontextmanager
async def lifespan(app: FastAPI):

    print("=" * 60)

    print("Starting Advance RAG System")

    print("=" * 60)

    # 1. Load configuration
    with open(
        ROOT / "configs" / "ingestion.yaml",
        "r"
    ) as file:

        config = yaml.safe_load(file)

    # 2. Initialize SQLite registry
    await asyncio.to_thread(
        IngestService.initialize_registry
    )

    # 3. Warm up embedding and reranker models
    await asyncio.to_thread(
        RAGService.warmup
    )

    from app.ingestion.queue.worker import (
        Worker
    )

    # 4. Create ONE shared QueueManager
    queue_manager = QueueManager(

        config=config,

        process_file=Worker.process

    )

    # 5. Start scheduler and consumer coroutines
    await queue_manager.start()

    # 6. Store shared objects in FastAPI application state
    app.state.queue_manager = queue_manager

    app.state.ingest_service = IngestService(
        queue_manager
    )

    print(
        "Ingestion workers:",
        config["workers"]["max_workers"]
    )

    print(
        "Maximum active files per user:",
        config["scheduler"]["max_active_per_user"]
    )

    print("System Ready")

    try:

        # Application handles requests here
        yield

    finally:

        print("Shutting down ingestion workers...")

        # Stop accepting tasks, finish accepted work,
        # cancel idle consumers and close executor.
        await queue_manager.stop()

        print("Shutdown complete.")


# ==========================================================
# CREATE FASTAPI APPLICATION
# ==========================================================

app = FastAPI(

    title="Advance RAG System",

    description="Concurrent Hybrid RAG System",

    version="2.0.0",

    lifespan=lifespan

)


# ==========================================================
# CORS - LOCAL DEVELOPMENT
# ==========================================================

app.add_middleware(

    CORSMiddleware,

    allow_origins=["*"],

    allow_credentials=False,

    allow_methods=["*"],

    allow_headers=["*"]

)


# ==========================================================
# FRONTEND
# ==========================================================

app.mount(

    "/static",

    StaticFiles(
        directory=str(ROOT / "frontend"),
        html=True
    ),

    name="frontend"

)


# ==========================================================
# REGISTER ROUTERS
# ==========================================================

app.include_router(

    chat_router,

    prefix="/chat",

    tags=["Chat"]

)

app.include_router(

    ingest_router,

    prefix="/ingest",

    tags=["Ingest"]

)


# ==========================================================
# HEALTH CHECK
# ==========================================================

@app.get("/health", tags=["Meta"])
async def health():

    return {

        "status": "ok",

        "service": "Advance RAG System"

    }