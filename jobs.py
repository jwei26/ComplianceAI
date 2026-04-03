from __future__ import annotations

from datetime import datetime, timezone
from models import Job, JobStatus

_jobs: dict[str, Job] = {}


def create_job(job_id: str, filename: str) -> Job:
    job = Job(
        job_id=job_id,
        filename=filename,
        created_at=datetime.now(timezone.utc),
    )
    _jobs[job_id] = job
    return job


def get_job(job_id: str) -> Job | None:
    return _jobs.get(job_id)


def list_jobs() -> list[Job]:
    return list(_jobs.values())
