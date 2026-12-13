import sys
import asyncio
import yaml

from pathlib import Path

from contextlib import asynccontextmanager

from fastapi import FastAPI

from fastapi.middleware.cors import (
    CORSMiddleware
)

from fastapi.responses import FileResponse

from fastapi.staticfiles import StaticFiles


# ==========================================================
# PROJECT ROOT
# ==========================================================

ROOT = Path(__file__).resolve().parent.parent

if str(ROOT) not in sys.path:

    sys.path.insert(0, str(ROOT))


# ==========================================================
# ROUTERS
# ==========================================================

from api.routes.chat import (
    router as chat_router
)

from api.routes.ingest import (
    router as ingest_router
)


# ==========================================================
# SERVICES
# ==========================================================

from api.services.ingest_service import (
    IngestService
)

from api.services.rag_service import (
    RAGService
)


# ==========================================================
# QUEUE MANAGER
# ==========================================================

from app.ingestion.queue.queue_manager import (
    QueueManager
)


# ==========================================================
# APPLICATION LIFESPAN
# ==========================================================

@asynccontextmanager
async def lifespan(app: FastAPI):

    print("=" * 70)

    print("Starting Advance RAG System...")

    print("=" * 70)


    # ------------------------------------------------------
    # 1. Load ingestion configuration
    # ------------------------------------------------------

    with open(

        ROOT / "configs" / "ingestion.yaml",

        "r",

        encoding="utf-8"

    ) as file:

        config = yaml.safe_load(file)


    # ------------------------------------------------------
    # 2. Initialize SQLite registry
    # ------------------------------------------------------

    print("Initializing registry...")

    await asyncio.to_thread(
        IngestService.initialize_registry
    )


    # ------------------------------------------------------
    # 3. Warm up embedding and reranking models
    # ------------------------------------------------------

    print("Warming up RAG models...")

    await asyncio.to_thread(
        RAGService.warmup
    )


    # ------------------------------------------------------
    # 4. Import existing ingestion worker
    # ------------------------------------------------------

    from app.ingestion.queue.worker import (
        Worker
    )


    # ------------------------------------------------------
    # 5. Initialize ONE shared QueueManager
    # ------------------------------------------------------

    queue_manager = QueueManager(

        config=config,

        process_file=Worker.process

    )


    # ------------------------------------------------------
    # 6. Initialize ingestion service
    # ------------------------------------------------------

    ingest_service = IngestService(
        queue_manager
    )


    # ------------------------------------------------------
    # 7. Start scheduler and background consumers
    # ------------------------------------------------------

    await queue_manager.start()


    # ------------------------------------------------------
    # 8. Store shared objects in application state
    # ------------------------------------------------------

    app.state.queue_manager = queue_manager

    app.state.ingest_service = ingest_service


    print(
        "Maximum ingestion workers:",
        config["workers"]["max_workers"]
    )

    print(
        "Maximum active files per user:",
        config["scheduler"]["max_active_per_user"]
    )

    print(
        "Maximum pending tasks:",
        config["queue"]["max_pending_tasks"]
    )

    print("System Ready")


    # ------------------------------------------------------
    # 9. Application running
    # ------------------------------------------------------

    try:

        yield


    # ------------------------------------------------------
    # 10. Graceful shutdown
    # ------------------------------------------------------

    finally:

        print("Shutting down ingestion workers...")

        await queue_manager.stop()

        print("Shutdown complete.")


# ==========================================================
# FASTAPI APPLICATION
# ==========================================================

app = FastAPI(

    title="Advance RAG System",

    description="""
    Hybrid RAG System

    - BM25 Retrieval
    - Dense Retrieval
    - MMR
    - Cross Encoder
    - Gemini Streaming
    - Fair Multi-user Ingestion
    """,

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
# STATIC FILES
# ==========================================================

FRONTEND = ROOT / "frontend"


app.mount(

    "/static",

    StaticFiles(
        directory=FRONTEND
    ),

    name="static"

)


# ==========================================================
# HOME PAGE
# ==========================================================

@app.get("/", include_in_schema=False)
async def home():

    return FileResponse(
        FRONTEND / "index.html"
    )


# ==========================================================
# HEALTH CHECK
# ==========================================================

@app.get("/health")
async def health():

    return {

        "status": "ok",

        "service": "Advance RAG System",

        "version": "2.0.0"

    }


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

    tags=["Ingestion"]

)