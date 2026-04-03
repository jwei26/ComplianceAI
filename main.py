import os
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from config import settings

os.makedirs(settings.uploads_dir, exist_ok=True)
os.makedirs(settings.chroma_persist_dir, exist_ok=True)

# Initialize dependencies (DB, OpenAI, ChromaDB) on import
import dependencies  # noqa: F401, E402

app = FastAPI(title="ComplianceAI", description="AI-Powered Healthcare Compliance Checker")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Import and register routers
from routers import upload, jobs, policies, index  # noqa: E402

app.include_router(upload.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(policies.router, prefix="/api")
app.include_router(index.router, prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok"}


# Serve frontend static files
FRONTEND_DIR = Path(__file__).parent / "frontend" / "out"
if FRONTEND_DIR.exists():
    app.mount("/_next", StaticFiles(directory=FRONTEND_DIR / "_next"), name="next-static")

    @app.get("/{full_path:path}")
    async def serve_frontend(full_path: str):
        """Serve frontend static files. Falls back to index.html for SPA routing."""
        file_path = FRONTEND_DIR / full_path
        if file_path.is_file():
            return FileResponse(file_path)
        # Try with .html extension
        html_path = FRONTEND_DIR / f"{full_path}.html"
        if html_path.is_file():
            return FileResponse(html_path)
        # Try index.html in directory
        index_path = FRONTEND_DIR / full_path / "index.html"
        if index_path.is_file():
            return FileResponse(index_path)
        # Fallback to root index.html
        return FileResponse(FRONTEND_DIR / "index.html")
