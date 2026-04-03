from __future__ import annotations

import os
import asyncio
import logging

from fastapi import APIRouter, UploadFile, File, BackgroundTasks, HTTPException
from models import PolicyInfo, IndexStatusResponse
from database import get_all_policies, get_counts, clear_all, delete_policy
from dependencies import openai_client, collection
from config import settings
from services.pdf import extract_policy_code_from_filename

router = APIRouter(tags=["policies"])
logger = logging.getLogger(__name__)

# Persistent directory for uploaded policy PDFs
POLICY_STORE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "policy_store")
os.makedirs(POLICY_STORE_DIR, exist_ok=True)

# Batch indexing progress tracker
_batch_progress = {
    "running": False,
    "completed": 0,
    "total": 0,
    "current_file": "",
    "results": [],
}


@router.get("/policies")
async def list_policies():
    """List all indexed policies with their provision counts."""
    policies = get_all_policies()
    return {
        "policies": [
            PolicyInfo(
                policy_code=p["policy_code"],
                title=p["title"],
                folder=p["folder"],
                topics=p["topics"],
                num_provisions=p["num_provisions"],
            )
            for p in policies
        ],
        "total": len(policies),
    }


@router.get("/policies/status")
async def policies_status():
    """Get a quick summary of the indexed policy database."""
    counts = get_counts()
    return IndexStatusResponse(
        total_policies=counts["policies"],
        total_provisions=counts["provisions"],
        status="ready" if counts["policies"] > 0 else "empty",
    )


@router.post("/policies/upload")
async def upload_policy(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    folder: str = "uploaded",
):
    """Upload a policy PDF, save it permanently, and index it into the knowledge base."""
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported")

    # Save to persistent policy store
    folder_dir = os.path.join(POLICY_STORE_DIR, folder)
    os.makedirs(folder_dir, exist_ok=True)
    filepath = os.path.join(folder_dir, file.filename)

    content = await file.read()
    with open(filepath, "wb") as f:
        f.write(content)

    policy_code = extract_policy_code_from_filename(file.filename)

    # Index in background
    background_tasks.add_task(_index_single, filepath, folder, policy_code)

    return {
        "message": f"Policy {policy_code} saved and indexing started",
        "policy_code": policy_code,
        "filename": file.filename,
        "folder": folder,
    }


@router.post("/policies/upload-batch")
async def upload_policies_batch(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    folder: str = "uploaded",
):
    """Upload multiple policy PDFs at once."""
    results = []
    folder_dir = os.path.join(POLICY_STORE_DIR, folder)
    os.makedirs(folder_dir, exist_ok=True)

    entries = []
    for file in files:
        if not file.filename.lower().endswith(".pdf"):
            results.append({"filename": file.filename, "status": "skipped", "reason": "not a PDF"})
            continue

        filepath = os.path.join(folder_dir, file.filename)
        content = await file.read()
        with open(filepath, "wb") as f:
            f.write(content)

        policy_code = extract_policy_code_from_filename(file.filename)
        entries.append((filepath, folder, policy_code))
        results.append({"filename": file.filename, "policy_code": policy_code, "status": "saved"})

    if entries:
        _batch_progress["running"] = True
        _batch_progress["completed"] = 0
        _batch_progress["total"] = len(entries)
        _batch_progress["current_file"] = ""
        _batch_progress["results"] = []
        background_tasks.add_task(_index_batch, entries)

    return {
        "message": f"Saved {len(entries)} policies, indexing started",
        "total": len(entries),
        "results": results,
    }


@router.get("/policies/batch-progress")
async def get_batch_progress():
    """Get real-time progress of batch indexing."""
    return _batch_progress


@router.delete("/policies")
async def clear_knowledge_base():
    """Clear the entire knowledge base (SQLite + ChromaDB). Policy PDF files in policy_store are NOT deleted."""
    clear_all()
    try:
        existing = collection.get()
        if existing["ids"]:
            collection.delete(ids=existing["ids"])
    except Exception:
        pass

    return {
        "message": "Knowledge base cleared",
        "counts": get_counts(),
    }


@router.delete("/policies/{policy_code}")
async def delete_single_policy(policy_code: str):
    """Delete a single policy from the knowledge base."""
    from database import get_policy
    policy = get_policy(policy_code)
    if not policy:
        raise HTTPException(status_code=404, detail=f"Policy {policy_code} not found")

    delete_policy(policy_code)
    try:
        existing = collection.get(where={"policy_code": policy_code})
        if existing["ids"]:
            collection.delete(ids=existing["ids"])
    except Exception:
        pass

    return {
        "message": f"Policy {policy_code} deleted",
        "counts": get_counts(),
    }


async def _index_single(filepath: str, folder: str, policy_code: str):
    """Background task: index a single uploaded policy."""
    from services.indexing import index_single_policy

    # Delete old data if exists
    delete_policy(policy_code)
    try:
        existing = collection.get(where={"policy_code": policy_code})
        if existing["ids"]:
            collection.delete(ids=existing["ids"])
    except Exception:
        pass

    semaphore = asyncio.Semaphore(1)
    result = await index_single_policy(openai_client, filepath, folder, semaphore, collection)
    logger.info(f"Indexed uploaded policy: {result}")


async def _index_batch(entries: list[tuple]):
    """Background task: index policies with controlled concurrency + progress tracking."""
    from services.indexing import index_single_policy

    # Deduplicate by policy_code (keep last file for each code)
    seen = {}
    for filepath, folder, policy_code in entries:
        seen[policy_code] = (filepath, folder)
    deduped = [(fp, fld, code) for code, (fp, fld) in seen.items()]

    _batch_progress["total"] = len(deduped)
    _batch_progress["completed"] = 0
    _batch_progress["results"] = []

    semaphore = asyncio.Semaphore(3)  # 3 policies at a time

    async def index_one(filepath, folder, policy_code):
        async with semaphore:
            # Clean old data
            delete_policy(policy_code)
            try:
                existing = collection.get(where={"policy_code": policy_code})
                if existing["ids"]:
                    collection.delete(ids=existing["ids"])
            except Exception:
                pass

            # Retry up to 3 times
            for attempt in range(3):
                try:
                    result = await index_single_policy(openai_client, filepath, folder, asyncio.Semaphore(99), collection)
                    _batch_progress["completed"] += 1
                    _batch_progress["current_file"] = os.path.basename(filepath)
                    _batch_progress["results"].append({"policy_code": policy_code, "status": "ok"})
                    logger.info(f"Indexed {policy_code}: {result.get('provisions', 0)} provisions ({_batch_progress['completed']}/{len(deduped)})")
                    return result
                except Exception as e:
                    if attempt < 2:
                        wait = 15 * (attempt + 1)
                        logger.warning(f"Index {policy_code} attempt {attempt+1} failed, retrying in {wait}s: {e}")
                        await asyncio.sleep(wait)
                    else:
                        logger.error(f"Index {policy_code} failed after 3 attempts: {e}")
                        _batch_progress["completed"] += 1
                        _batch_progress["results"].append({"policy_code": policy_code, "status": f"error: {e}"})
                        return {"policy_code": policy_code, "provisions": 0, "status": f"error: {e}"}

    tasks = [index_one(fp, fld, code) for fp, fld, code in deduped]
    await asyncio.gather(*tasks)

    _batch_progress["running"] = False
    _batch_progress["current_file"] = ""

    success_count = sum(1 for r in _batch_progress["results"] if r.get("status") == "ok")
    failed_count = sum(1 for r in _batch_progress["results"] if r.get("status", "").startswith("error"))
    logger.info(f"Batch complete: {success_count} ok, {failed_count} failed out of {len(deduped)}")
