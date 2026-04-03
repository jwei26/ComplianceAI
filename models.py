from __future__ import annotations

from pydantic import BaseModel
from enum import Enum
from datetime import datetime


# --- Enums ---

class JobStatus(str, Enum):
    pending = "pending"
    extracting = "extracting"
    checking = "checking"
    completed = "completed"
    failed = "failed"


class ComplianceStatus(str, Enum):
    met = "met"
    not_met = "not_met"
    partial = "partial"


class DocType(str, Enum):
    structured = "structured"
    narrative = "narrative"


# --- Domain Models ---

class Requirement(BaseModel):
    id: str
    text: str
    reference: str | None = None
    page: int | None = None


class Evidence(BaseModel):
    policy_code: str
    excerpt: str
    section: str | None = None
    page: int | None = None


class RequirementResult(BaseModel):
    requirement: Requirement
    status: ComplianceStatus
    confidence: str  # high / medium / low
    evidence: list[Evidence]
    reasoning: str


# --- Job ---

class Job(BaseModel):
    job_id: str
    status: JobStatus = JobStatus.pending
    doc_type: DocType | None = None
    filename: str
    created_at: datetime
    completed_at: datetime | None = None
    total_requirements: int = 0
    completed_requirements: int = 0
    extracting_progress: int = 0
    extracting_total: int = 0
    requirements: list[Requirement] = []
    results: list[RequirementResult] = []
    error: str | None = None


# --- API Responses ---

class UploadResponse(BaseModel):
    job_id: str
    status: JobStatus
    message: str


class JobStatusResponse(BaseModel):
    job_id: str
    status: JobStatus
    doc_type: DocType | None = None
    filename: str
    progress: float
    total_requirements: int
    completed_requirements: int
    extracting_progress: int
    extracting_total: int
    results: list[RequirementResult]
    error: str | None = None


class PolicyInfo(BaseModel):
    policy_code: str
    title: str
    folder: str
    topics: list[str]
    num_provisions: int


class IndexStatusResponse(BaseModel):
    total_policies: int
    total_provisions: int
    status: str


# --- Indexing Models ---

class ProvisionExtract(BaseModel):
    obligation: str
    actor: str | None = None
    conditions: str | None = None
    threshold: str | None = None
    exact_quote: str
    page: int | None = None
    section: str | None = None


class PolicyExtract(BaseModel):
    policy_code: str
    title: str
    topics: list[str]
    applicable_to: list[str]
    provisions: list[ProvisionExtract]
