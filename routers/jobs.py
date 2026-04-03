from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from models import JobStatusResponse, JobStatus
from jobs import get_job

router = APIRouter(tags=["jobs"])
logger = logging.getLogger(__name__)


@router.get("/jobs/{job_id}", response_model=JobStatusResponse)
async def get_job_status(job_id: str):
    """Get the current status and results of a compliance checking job."""
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    progress = 0.0
    if job.total_requirements > 0:
        progress = job.completed_requirements / job.total_requirements

    return JobStatusResponse(
        job_id=job.job_id,
        status=job.status,
        doc_type=job.doc_type,
        filename=job.filename,
        progress=round(progress, 3),
        total_requirements=job.total_requirements,
        completed_requirements=job.completed_requirements,
        extracting_progress=job.extracting_progress,
        extracting_total=job.extracting_total,
        results=job.results,
        error=job.error,
    )


@router.get("/jobs/{job_id}/stream")
async def stream_job_results(job_id: str):
    """SSE endpoint for real-time result streaming."""
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    async def event_generator():
        last_seen = 0

        # Send initial status
        yield f"event: status\ndata: {json.dumps({'status': job.status.value, 'total': job.total_requirements})}\n\n"

        while job.status not in (JobStatus.completed, JobStatus.failed):
            # Check for new results
            current_count = len(job.results)
            if current_count > last_seen:
                for result in job.results[last_seen:current_count]:
                    yield f"event: result\ndata: {result.model_dump_json()}\n\n"
                last_seen = current_count

            # Send progress update
            yield f"event: progress\ndata: {json.dumps({'completed': job.completed_requirements, 'total': job.total_requirements, 'status': job.status.value})}\n\n"

            await asyncio.sleep(0.5)

        # Flush remaining results
        current_count = len(job.results)
        if current_count > last_seen:
            for result in job.results[last_seen:current_count]:
                yield f"event: result\ndata: {result.model_dump_json()}\n\n"

        # Send completion event
        final_data = {
            "status": job.status.value,
            "total": job.total_requirements,
            "completed": job.completed_requirements,
            "error": job.error,
        }
        yield f"event: done\ndata: {json.dumps(final_data)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        }
    )
