from __future__ import annotations

import os
import uuid
import logging
import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, UploadFile, File, BackgroundTasks
from models import UploadResponse, JobStatus, DocType
from jobs import create_job, get_job
from config import settings
from dependencies import openai_client, collection

router = APIRouter(tags=["upload"])
logger = logging.getLogger(__name__)


@router.post("/upload", response_model=UploadResponse)
async def upload_regulatory_doc(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    """Upload a regulatory document PDF and start compliance checking."""
    if not file.filename.lower().endswith(".pdf"):
        return UploadResponse(
            job_id="",
            status=JobStatus.failed,
            message="Only PDF files are supported",
        )

    # Save uploaded file
    job_id = str(uuid.uuid4())
    filename = f"{job_id}_{file.filename}"
    filepath = os.path.join(settings.uploads_dir, filename)

    content = await file.read()
    with open(filepath, "wb") as f:
        f.write(content)

    # Create job
    job = create_job(job_id, file.filename)

    # Start processing in background
    background_tasks.add_task(
        _process_job,
        job_id=job_id,
        filepath=filepath,
        openai_client=openai_client,
        collection=collection,
    )

    return UploadResponse(
        job_id=job_id,
        status=JobStatus.pending,
        message=f"Processing started for {file.filename}",
    )


async def _process_job(
    job_id: str,
    filepath: str,
    openai_client,
    collection,
):
    """Background task: extract requirements and run compliance checks."""
    from services.pdf import extract_pdf_full_text
    from services.extraction import detect_doc_type, extract_structured_requirements, extract_narrative_requirements
    from services.compliance import run_compliance_check

    job = get_job(job_id)
    if not job:
        return

    try:
        # Phase 1: Extract requirements
        job.status = JobStatus.extracting
        text = extract_pdf_full_text(filepath)

        doc_type = detect_doc_type(text)
        job.doc_type = doc_type

        def on_extract_progress(completed: int, total: int):
            job.extracting_progress = completed
            job.extracting_total = total

        if doc_type == DocType.structured:
            requirements = extract_structured_requirements(text)
        else:
            requirements = await extract_narrative_requirements(
                text, openai_client, on_progress=on_extract_progress
            )

        job.requirements = requirements
        job.total_requirements = len(requirements)
        logger.info(f"Job {job_id}: extracted {len(requirements)} requirements ({doc_type})")

        if not requirements:
            job.status = JobStatus.failed
            job.error = "No requirements could be extracted from the document"
            return

        # Phase 2: Compliance checking
        job.status = JobStatus.checking

        def on_result(result):
            job.results.append(result)
            job.completed_requirements = len(job.results)

        await run_compliance_check(
            requirements=requirements,
            client=openai_client,
            collection=collection,
            on_result=on_result,
        )

        job.status = JobStatus.completed
        job.completed_at = datetime.now(timezone.utc)
        logger.info(f"Job {job_id}: completed, {len(job.results)} results")

    except Exception as e:
        logger.error(f"Job {job_id} failed: {e}", exc_info=True)
        job.status = JobStatus.failed
        job.error = str(e)
