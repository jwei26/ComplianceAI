from __future__ import annotations

import logging
from fastapi import APIRouter, BackgroundTasks
from database import get_counts
from dependencies import openai_client, collection

router = APIRouter(tags=["index"])
logger = logging.getLogger(__name__)

# Simple state tracking for indexing
_indexing_state = {
    "running": False,
    "progress": 0,
    "total": 0,
    "current_policy": "",
    "result": None,
}


@router.post("/index")
async def start_indexing(background_tasks: BackgroundTasks):
    if _indexing_state["running"]:
        return {
            "message": "Indexing already in progress",
            "progress": _indexing_state["progress"],
            "total": _indexing_state["total"],
        }

    _indexing_state["running"] = True
    _indexing_state["progress"] = 0
    _indexing_state["result"] = None

    from services.indexing import run_full_indexing

    async def do_index():
        def on_progress(completed, total, policy_code):
            _indexing_state["progress"] = completed
            _indexing_state["total"] = total
            _indexing_state["current_policy"] = policy_code
            if completed % 10 == 0 or completed == total:
                logger.info(f"Indexing progress: {completed}/{total} ({policy_code})")

        try:
            result = await run_full_indexing(
                client=openai_client,
                collection=collection,
                progress_callback=on_progress,
            )
            _indexing_state["result"] = result
        except Exception as e:
            logger.error(f"Indexing failed: {e}", exc_info=True)
            _indexing_state["result"] = {"error": str(e)}
        finally:
            _indexing_state["running"] = False

    background_tasks.add_task(do_index)

    return {
        "message": "Indexing started",
        "status": "running",
    }


@router.post("/index/reindex")
async def reindex(background_tasks: BackgroundTasks, body: dict = None):
    """Reindex specific policies or all long documents.
    Body: {"policy_codes": ["GG.1600"]} or {"reindex_long": true}
    """
    if _indexing_state["running"]:
        return {
            "message": "Indexing already in progress",
            "progress": _indexing_state["progress"],
            "total": _indexing_state["total"],
        }

    body = body or {}

    from services.indexing import reindex_policies, find_long_docs
    from services.pdf import extract_policy_code_from_filename
    from config import settings
    import os

    # Build the list of (pdf_path, folder) to reindex
    pdf_entries = []
    policies_dir = settings.policies_dir

    if body.get("reindex_long"):
        # Find all long docs + any missing/failed policies
        long_docs = find_long_docs(policies_dir)
        for pdf_path, folder, code, chars in long_docs:
            pdf_entries.append((pdf_path, folder))
        logger.info(f"Found {len(pdf_entries)} long docs to reindex")

    if body.get("policy_codes"):
        # Find PDF paths for specified policy codes
        target_codes = set(body["policy_codes"])
        for folder_name in os.listdir(policies_dir):
            folder_path = os.path.join(policies_dir, folder_name)
            if not os.path.isdir(folder_path):
                continue
            for fname in os.listdir(folder_path):
                if fname.lower().endswith(".pdf"):
                    code = extract_policy_code_from_filename(fname)
                    if code in target_codes:
                        entry = (os.path.join(folder_path, fname), folder_name)
                        if entry not in pdf_entries:
                            pdf_entries.append(entry)

    if not pdf_entries:
        return {"message": "No policies to reindex", "count": 0}

    _indexing_state["running"] = True
    _indexing_state["progress"] = 0
    _indexing_state["total"] = len(pdf_entries)
    _indexing_state["result"] = None

    async def do_reindex():
        def on_progress(completed, total, policy_code):
            _indexing_state["progress"] = completed
            _indexing_state["total"] = total
            _indexing_state["current_policy"] = policy_code
            logger.info(f"Reindex progress: {completed}/{total} ({policy_code})")

        try:
            result = await reindex_policies(
                client=openai_client,
                collection=collection,
                pdf_entries=pdf_entries,
                progress_callback=on_progress,
            )
            _indexing_state["result"] = result
        except Exception as e:
            logger.error(f"Reindex failed: {e}", exc_info=True)
            _indexing_state["result"] = {"error": str(e)}
        finally:
            _indexing_state["running"] = False

    background_tasks.add_task(do_reindex)

    codes = [extract_policy_code_from_filename(os.path.basename(p)) for p, _ in pdf_entries]
    return {
        "message": f"Reindexing {len(pdf_entries)} policies",
        "policy_codes": codes,
        "status": "running",
    }


@router.get("/index/status")
async def get_index_status():
    counts = get_counts()
    return {
        "running": _indexing_state["running"],
        "progress": _indexing_state["progress"],
        "total": _indexing_state["total"],
        "current_policy": _indexing_state["current_policy"],
        "result": _indexing_state["result"],
        "db_policies": counts["policies"],
        "db_provisions": counts["provisions"],
    }
