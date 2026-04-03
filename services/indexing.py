from __future__ import annotations

import os
import json
import asyncio
import logging
from pathlib import Path

from openai import AsyncOpenAI
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from config import settings
from database import (
    insert_policy, insert_provision, insert_page_texts_batch,
    clear_all, get_counts, delete_policy
)
from services.pdf import extract_pdf_text, extract_policy_code_from_filename
from models import PolicyExtract, ProvisionExtract

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT = """You are a healthcare policy analyst. Analyze this policy document and extract structured information.

The document is a healthcare policy from CalOptima Health. Extract:

1. **Policy metadata**: policy code, title, topics covered, who it applies to
2. **All provisions/obligations**: Every distinct requirement, mandate, or obligation stated in the policy.

For each provision, extract:
- **obligation**: A clear one-sentence summary of what is required
- **actor**: Who must perform this (e.g., "CalOptima Health", "MCP", "Member", "Provider")
- **conditions**: Under what conditions this applies (if any)
- **threshold**: Any specific numbers, timelines, or limits mentioned
- **exact_quote**: The verbatim text from the document that states this obligation (keep it concise but complete)
- **page**: The page number where this appears (if identifiable from context)
- **section**: Which section of the policy (e.g., "PURPOSE", "POLICY", "PROCEDURE")

Focus on SHALL/MUST/REQUIRED statements. Include SHOULD statements but note them.
Be thorough - capture every distinct obligation. Do not combine multiple obligations into one.

Respond in JSON format matching this schema:
{
    "policy_code": "string",
    "title": "string",
    "topics": ["string"],
    "applicable_to": ["string"],
    "provisions": [
        {
            "obligation": "string",
            "actor": "string or null",
            "conditions": "string or null",
            "threshold": "string or null",
            "exact_quote": "string",
            "page": "integer or null",
            "section": "string or null"
        }
    ]
}"""


CHUNK_EXTRACTION_PROMPT = """You are a healthcare policy analyst. Extract all provisions/obligations from this SECTION of a policy document.

For each provision, extract:
- **obligation**: A clear one-sentence summary of what is required
- **actor**: Who must perform this (e.g., "CalOptima Health", "MCP", "Member", "Provider")
- **conditions**: Under what conditions this applies (if any)
- **threshold**: Any specific numbers, timelines, or limits mentioned
- **exact_quote**: The verbatim text from the document that states this obligation
- **page**: The page number (from [Page N] markers)
- **section**: Which section (e.g., "PURPOSE", "POLICY", "PROCEDURE")

Focus on SHALL/MUST/REQUIRED statements. Be thorough.

Respond in JSON: {"provisions": [{"obligation": "...", "actor": "...", "conditions": "...", "threshold": "...", "exact_quote": "...", "page": null, "section": "..."}]}"""


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type((Exception,)),
    before_sleep=lambda retry_state: logger.warning(
        f"Retrying extraction, attempt {retry_state.attempt_number}"
    )
)
async def _extract_single_chunk(
    client: AsyncOpenAI,
    policy_code: str,
    chunk_text: str,
    is_full_doc: bool = False,
) -> dict:
    """Extract from a single chunk of text."""
    prompt = EXTRACTION_PROMPT if is_full_doc else CHUNK_EXTRACTION_PROMPT
    user_msg = f"Policy code from filename: {policy_code}\n\nDocument text:\n{chunk_text}"

    response = await client.chat.completions.create(
        model=settings.llm_model,
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": user_msg}
        ],
        response_format={"type": "json_object"},
        temperature=0,
        max_tokens=16384,
    )

    content = response.choices[0].message.content
    return json.loads(content)


async def extract_policy_with_llm(
    client: AsyncOpenAI,
    policy_code: str,
    text: str
) -> PolicyExtract:
    """Use GPT-4o to extract structured provisions from policy text.
    For long documents (>60K chars), split into chunks and merge results."""

    CHUNK_THRESHOLD = 60000  # chars - split if longer than this

    if len(text) <= CHUNK_THRESHOLD:
        # Short doc: single call
        data = await _extract_single_chunk(client, policy_code, text, is_full_doc=True)
        return PolicyExtract(**data)

    # Long doc: split into chunks by [Page N] markers and process in parallel
    logger.info(f"{policy_code}: Long doc ({len(text)} chars), splitting into chunks")

    # Split into chunks of ~50K chars at page boundaries
    chunks = _split_at_page_boundaries(text, target_size=50000)
    logger.info(f"{policy_code}: Split into {len(chunks)} chunks")

    # First chunk gets full extraction (metadata + provisions)
    first_data = await _extract_single_chunk(client, policy_code, chunks[0], is_full_doc=True)
    result = PolicyExtract(**first_data)

    # Remaining chunks get provisions-only extraction
    if len(chunks) > 1:
        tasks = [
            _extract_single_chunk(client, policy_code, chunk, is_full_doc=False)
            for chunk in chunks[1:]
        ]
        chunk_results = await asyncio.gather(*tasks, return_exceptions=True)

        for cr in chunk_results:
            if isinstance(cr, Exception):
                logger.warning(f"{policy_code}: Chunk extraction failed: {cr}")
                continue
            for prov_data in cr.get("provisions", []):
                result.provisions.append(ProvisionExtract(**prov_data))

    logger.info(f"{policy_code}: Total provisions after merge: {len(result.provisions)}")
    return result


def _split_at_page_boundaries(text: str, target_size: int = 50000) -> list:
    """Split text into chunks at [Page N] boundaries."""
    import re
    # Find all page marker positions
    page_markers = [(m.start(), m.group()) for m in re.finditer(r'\[Page \d+\]', text)]

    if not page_markers:
        # No markers, fall back to simple split
        chunks = []
        for i in range(0, len(text), target_size):
            chunks.append(text[i:i + target_size])
        return chunks

    chunks = []
    chunk_start = 0

    for pos, marker in page_markers:
        if pos - chunk_start >= target_size and chunk_start != pos:
            chunks.append(text[chunk_start:pos])
            chunk_start = pos

    # Last chunk
    if chunk_start < len(text):
        chunks.append(text[chunk_start:])

    return chunks if chunks else [text]


async def index_single_policy(
    client: AsyncOpenAI,
    pdf_path: str,
    folder: str,
    semaphore: asyncio.Semaphore,
    collection,
) -> dict:
    """Index a single policy PDF: extract text, LLM extract, store in DB + ChromaDB."""
    filename = os.path.basename(pdf_path)
    policy_code = extract_policy_code_from_filename(filename)

    try:
        # Step 1: Extract PDF text
        pages = extract_pdf_text(pdf_path)
        full_text = "\n\n".join(
            f"[Page {p['page']}]\n{p['text']}" for p in pages
        )

        # Step 2: Store raw page texts in SQLite
        page_rows = [(policy_code, p["page"], p["text"]) for p in pages]
        insert_page_texts_batch(page_rows)

        # Step 3: LLM extraction
        extract = await extract_policy_with_llm(client, policy_code, full_text)

        # Step 4: Store policy metadata in SQLite
        insert_policy(
            policy_code=policy_code,
            title=extract.title,
            folder=folder,
            topics=extract.topics,
            applicable_to=extract.applicable_to,
            filename=filename,
        )

        # Step 5: Store provisions in SQLite + ChromaDB
        provision_ids = []
        provision_texts = []
        provision_metas = []

        for i, prov in enumerate(extract.provisions):
            prov_id = f"{policy_code}__P{i:03d}"
            insert_provision(
                provision_id=prov_id,
                policy_code=policy_code,
                obligation=prov.obligation,
                actor=prov.actor,
                conditions=prov.conditions,
                threshold=prov.threshold,
                exact_quote=prov.exact_quote,
                page=prov.page,
                section=prov.section,
            )
            provision_ids.append(prov_id)
            provision_texts.append(
                f"{prov.obligation}\n\n{prov.exact_quote}"
            )
            provision_metas.append({
                "policy_code": policy_code,
                "folder": folder,
                "section": prov.section or "",
                "page": prov.page or 0,
                "actor": prov.actor or "",
                "threshold": prov.threshold or "",
            })

        # Batch add to ChromaDB
        if provision_ids:
            collection.add(
                ids=provision_ids,
                documents=provision_texts,
                metadatas=provision_metas,
            )

        logger.info(f"Indexed {policy_code}: {len(extract.provisions)} provisions")
        return {
            "policy_code": policy_code,
            "provisions": len(extract.provisions),
            "status": "ok"
        }

    except Exception as e:
        logger.error(f"Failed to index {filename}: {e}")
        raise  # Let caller handle retry


async def run_full_indexing(
    client: AsyncOpenAI,
    collection,
    progress_callback=None,
) -> dict:
    """Index all policy PDFs from the policies directory."""
    policies_dir = settings.policies_dir

    # Clear existing data
    clear_all()
    # Clear ChromaDB collection
    try:
        existing = collection.count()
        if existing > 0:
            all_ids = collection.get()["ids"]
            if all_ids:
                collection.delete(ids=all_ids)
    except Exception:
        pass

    # Collect all PDF paths
    pdf_files = []
    for folder_name in sorted(os.listdir(policies_dir)):
        folder_path = os.path.join(policies_dir, folder_name)
        if not os.path.isdir(folder_path):
            continue
        for fname in sorted(os.listdir(folder_path)):
            if fname.lower().endswith(".pdf"):
                pdf_files.append((os.path.join(folder_path, fname), folder_name))

    total = len(pdf_files)
    logger.info(f"Found {total} policy PDFs to index")

    semaphore = asyncio.Semaphore(settings.max_concurrent_llm)
    completed = 0
    results = []

    async def index_with_progress(pdf_path, folder):
        nonlocal completed
        result = await index_single_policy(client, pdf_path, folder, semaphore, collection)
        completed += 1
        if progress_callback:
            progress_callback(completed, total, result["policy_code"])
        return result

    tasks = [
        index_with_progress(pdf_path, folder)
        for pdf_path, folder in pdf_files
    ]
    results = await asyncio.gather(*tasks)

    counts = get_counts()
    success = sum(1 for r in results if r["status"] == "ok")
    errors = [r for r in results if r["status"] != "ok"]

    return {
        "total_pdfs": total,
        "indexed": success,
        "errors": len(errors),
        "error_details": errors[:20],  # First 20 errors
        "total_policies": counts["policies"],
        "total_provisions": counts["provisions"],
    }


def find_long_docs(policies_dir: str, threshold: int = 60000) -> list[tuple]:
    """Find all PDF files that exceed the char threshold. Returns [(pdf_path, folder, policy_code, char_count)]."""
    from services.pdf import extract_pdf_text, extract_policy_code_from_filename
    results = []
    for folder_name in sorted(os.listdir(policies_dir)):
        folder_path = os.path.join(policies_dir, folder_name)
        if not os.path.isdir(folder_path):
            continue
        for fname in sorted(os.listdir(folder_path)):
            if not fname.lower().endswith(".pdf"):
                continue
            fpath = os.path.join(folder_path, fname)
            pages = extract_pdf_text(fpath)
            total_chars = sum(len(f"[Page {p['page']}]\n{p['text']}") for p in pages)
            if total_chars > threshold:
                code = extract_policy_code_from_filename(fname)
                results.append((fpath, folder_name, code, total_chars))
    return results


async def reindex_policies(
    client: AsyncOpenAI,
    collection,
    pdf_entries: list[tuple],
    progress_callback=None,
) -> dict:
    """Reindex specific policies. pdf_entries: [(pdf_path, folder_name), ...]
    Deletes old data first, then re-indexes."""
    from services.pdf import extract_policy_code_from_filename

    # Delete old data for these policies
    for pdf_path, folder in pdf_entries:
        policy_code = extract_policy_code_from_filename(os.path.basename(pdf_path))
        delete_policy(policy_code)
        # Delete from ChromaDB
        try:
            existing = collection.get(where={"policy_code": policy_code})
            if existing["ids"]:
                collection.delete(ids=existing["ids"])
        except Exception:
            pass

    total = len(pdf_entries)
    semaphore = asyncio.Semaphore(settings.max_concurrent_llm)
    completed = 0

    async def reindex_with_progress(pdf_path, folder):
        nonlocal completed
        result = await index_single_policy(client, pdf_path, folder, semaphore, collection)
        completed += 1
        if progress_callback:
            progress_callback(completed, total, result["policy_code"])
        return result

    tasks = [reindex_with_progress(p, f) for p, f in pdf_entries]
    results = await asyncio.gather(*tasks)

    counts = get_counts()
    success = sum(1 for r in results if r["status"] == "ok")
    errors = [r for r in results if r["status"] != "ok"]

    return {
        "total_pdfs": total,
        "indexed": success,
        "errors": len(errors),
        "error_details": errors[:20],
        "total_policies": counts["policies"],
        "total_provisions": counts["provisions"],
    }
