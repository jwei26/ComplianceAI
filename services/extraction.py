from __future__ import annotations

import re
import json
import asyncio
import logging
from typing import Callable

from openai import AsyncOpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from config import settings
from models import Requirement, DocType

logger = logging.getLogger(__name__)


def detect_doc_type(text: str) -> DocType:
    """Auto-detect whether the document is structured (checklist) or narrative."""
    structured_patterns = [
        r'\d+\.\s*Does the P&P',
        r'Yes\s+No',
        r'SUBMISSION REVIEW FORM',
        r'Review Findings:',
    ]
    matches = sum(1 for p in structured_patterns if re.search(p, text, re.IGNORECASE))
    if matches >= 2:
        return DocType.structured
    return DocType.narrative


def extract_structured_requirements(text: str) -> list[Requirement]:
    """Extract numbered requirements from a structured submission review form."""
    requirements = []

    pattern = r'(?:^|\n)\s*(\d+)\.\s+(Does the P&P\s+.+?)(?=\n\s*\d+\.\s+Does|\nRev\.\s|\Z)'
    matches = re.findall(pattern, text, re.DOTALL)

    for num_str, req_text in matches:
        req_text = re.sub(r'\s+', ' ', req_text).strip()
        req_text = re.sub(r'\s*(Yes\s+No|Citation:.*|Rev\.\s+\d+.*)$', '', req_text, flags=re.IGNORECASE).strip()

        ref_match = re.search(r'\(Reference:\s*(.+?)\)', req_text)
        reference = ref_match.group(1) if ref_match else None
        clean_text = re.sub(r'\s*\(Reference:\s*.+?\)', '', req_text).strip()

        requirements.append(Requirement(
            id=f"REQ-{num_str}",
            text=clean_text,
            reference=reference,
        ))

    if not requirements:
        pattern = r'(?:^|\n)\s*(\d+)\.\s+(.+?)(?=\n\s*\d+\.|\Z)'
        matches = re.findall(pattern, text, re.DOTALL)
        for num_str, req_text in matches:
            req_text = re.sub(r'\s+', ' ', req_text).strip()
            if len(req_text) > 30:
                requirements.append(Requirement(
                    id=f"REQ-{num_str}",
                    text=req_text,
                ))

    logger.info(f"Extracted {len(requirements)} structured requirements")
    return requirements


# ============================================================
# Section-Aware Chunking
# ============================================================

def _split_by_sections(text: str, max_chunk_size: int = 15000) -> list[str]:
    """Split text by document sections instead of fixed character count.

    Strategy:
    1. Find section boundaries (Roman numeral headers, numbered sections, etc.)
    2. Split at those boundaries
    3. If a section exceeds max_chunk_size, split at paragraph boundaries
    4. Fallback to paragraph-based splitting if no sections found
    """
    # Pattern for major section headers:
    # Roman numerals: I., II., III., IV., V., VI., VII., VIII., IX., X., XI., XII.
    # Also: "Section N", "Chapter N", "APPENDIX"
    section_pattern = re.compile(
        r'\n\s*(?:'
        r'(?:I{1,3}V?|VI{0,3}|IX|X{1,3}I{0,3})\.?\s+[A-Z]'  # Roman numerals
        r'|APPENDIX\s+[A-Z]'  # Appendices
        r'|(?:Section|Chapter)\s+\d'  # Section/Chapter N
        r')',
        re.MULTILINE
    )

    # Find all section boundary positions
    boundaries = [m.start() for m in section_pattern.finditer(text)]

    if len(boundaries) >= 3:
        # Good structure found — split at section boundaries
        logger.info(f"Found {len(boundaries)} section boundaries")
        chunks = []
        for i, start in enumerate(boundaries):
            end = boundaries[i + 1] if i + 1 < len(boundaries) else len(text)
            section_text = text[start:end].strip()

            if len(section_text) > max_chunk_size:
                # Section too large — split at paragraph boundaries
                sub_chunks = _split_at_paragraphs(section_text, max_chunk_size)
                chunks.extend(sub_chunks)
            elif section_text:
                chunks.append(section_text)

        # Don't forget text before the first section (e.g., TOC)
        if boundaries[0] > 500:
            preamble = text[:boundaries[0]].strip()
            if preamble:
                chunks.insert(0, preamble)

        return chunks if chunks else [text]

    # Fallback: no clear sections — split at paragraph boundaries
    logger.info("No section boundaries found, falling back to paragraph splitting")
    return _split_at_paragraphs(text, max_chunk_size)


def _split_at_paragraphs(text: str, max_size: int = 15000) -> list[str]:
    """Split text at paragraph boundaries (double newline), respecting max_size."""
    paragraphs = re.split(r'\n\s*\n', text)
    chunks = []
    current_chunk = ""

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue

        if len(current_chunk) + len(para) + 2 > max_size and current_chunk:
            chunks.append(current_chunk)
            current_chunk = para
        else:
            current_chunk = current_chunk + "\n\n" + para if current_chunk else para

    if current_chunk:
        chunks.append(current_chunk)

    return chunks if chunks else [text]


# ============================================================
# Narrative Requirement Extraction
# ============================================================

NARRATIVE_EXTRACTION_PROMPT = """You are a healthcare regulatory analyst. Extract all regulatory requirements from this policy document section.

A "requirement" is any statement that:
- Mandates an action (SHALL, MUST, REQUIRED TO, IS RESPONSIBLE FOR)
- Sets a standard or threshold that must be met
- Establishes an obligation on MCPs, providers, or other entities
- Defines conditions that must be fulfilled

For each requirement, provide:
- id: Sequential ID like "REQ-1", "REQ-2", etc.
- text: The full requirement statement, including any conditions or context needed to understand it
- reference: The section or page reference if identifiable
- page: The page number if identifiable from [Page N] markers

Do NOT include:
- Background information or definitions (unless they contain implicit requirements)
- Recommendations or suggestions (SHOULD/MAY) unless they are clearly expected practices
- Descriptions of what something "is" vs what must be "done"

Respond in JSON object format:
{"requirements": [{"id": "REQ-1", "text": "...", "reference": "Section V", "page": 10}, ...]}

Be thorough but precise. Each requirement should be a distinct, actionable obligation."""


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
)
async def _extract_chunk_requirements(
    client: AsyncOpenAI,
    chunk: str,
    chunk_index: int,
) -> list[dict]:
    """Extract requirements from a single text chunk."""
    response = await client.chat.completions.create(
        model=settings.llm_model,
        messages=[
            {"role": "system", "content": NARRATIVE_EXTRACTION_PROMPT},
            {"role": "user", "content": f"Section/Chunk {chunk_index + 1}. Extract all requirements.\n\nDocument text:\n{chunk}"}
        ],
        response_format={"type": "json_object"},
        temperature=0,
        max_tokens=4000,
    )

    content = response.choices[0].message.content
    data = json.loads(content)
    if isinstance(data, dict):
        reqs = data.get("requirements", data.get("items", []))
    else:
        reqs = data if isinstance(data, list) else []
    return reqs


async def extract_narrative_requirements(
    text: str,
    client: AsyncOpenAI,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[Requirement]:
    """Extract requirements from a narrative document using GPT-4o.
    Uses section-aware chunking + parallel processing."""

    # Section-aware splitting
    chunks = _split_by_sections(text)
    total_chunks = len(chunks)

    logger.info(f"Split narrative doc into {total_chunks} section-based chunks ({len(text)} chars)")
    if on_progress:
        on_progress(0, total_chunks)

    # Parallel extraction with concurrency control
    semaphore = asyncio.Semaphore(settings.max_concurrent_llm)
    completed_count = 0

    async def extract_one(chunk: str, idx: int) -> list[dict]:
        nonlocal completed_count
        async with semaphore:
            try:
                result = await _extract_chunk_requirements(client, chunk, idx)
                completed_count += 1
                if on_progress:
                    on_progress(completed_count, total_chunks)
                return result
            except Exception as e:
                logger.error(f"Failed to extract from chunk {idx}: {e}")
                completed_count += 1
                if on_progress:
                    on_progress(completed_count, total_chunks)
                return []

    tasks = [extract_one(chunk, i) for i, chunk in enumerate(chunks)]
    chunk_results = await asyncio.gather(*tasks)

    # Merge all results and assign sequential IDs
    all_reqs = []
    next_id = 1
    for reqs in chunk_results:
        for r in reqs:
            text_val = r.get("text", "")
            if len(text_val) > 20:
                all_reqs.append(Requirement(
                    id=f"REQ-{next_id}",
                    text=text_val,
                    reference=r.get("reference"),
                    page=r.get("page"),
                ))
                next_id += 1

    # Deduplicate similar requirements
    all_reqs = _deduplicate_requirements(all_reqs)

    logger.info(f"Extracted {len(all_reqs)} narrative requirements (after dedup)")
    return all_reqs


def _deduplicate_requirements(reqs: list[Requirement]) -> list[Requirement]:
    """Simple deduplication based on text similarity."""
    if not reqs:
        return reqs

    seen = []
    unique = []
    for req in reqs:
        normalized = req.text.lower().strip()[:100]
        is_dup = False
        for s in seen:
            if _text_overlap(normalized, s) > 0.8:
                is_dup = True
                break
        if not is_dup:
            seen.append(normalized)
            unique.append(req)

    # Re-number
    for i, req in enumerate(unique):
        req.id = f"REQ-{i + 1}"

    return unique


def _text_overlap(a: str, b: str) -> float:
    """Simple word overlap ratio."""
    words_a = set(a.split())
    words_b = set(b.split())
    if not words_a or not words_b:
        return 0.0
    intersection = words_a & words_b
    return len(intersection) / min(len(words_a), len(words_b))
