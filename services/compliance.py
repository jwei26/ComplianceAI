from __future__ import annotations

import json
import asyncio
import logging

from openai import AsyncOpenAI, RateLimitError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from config import settings
from models import Requirement, RequirementResult, Evidence, ComplianceStatus
from services.tools import multi_search
from database import get_page_text

logger = logging.getLogger(__name__)

# ============================================================
# Step 1: Extract search terms
# ============================================================

SEARCH_EXTRACTION_PROMPT = """You are a healthcare compliance search specialist. Given a regulatory requirement, extract the best search terms to find matching policy provisions.

Return JSON with:
{
    "queries": ["2-3 semantic search queries, each 5-15 words, focused on the core obligation"],
    "keywords": ["3-5 specific terms for exact matching - include numbers, timelines, specific phrases"],
    "topics": ["1-3 broad topic categories like: hospice, authorization, grievance, referral, utilization management, claims, enrollment, etc."]
}

Be specific and varied in your queries. Think about how the policy text might phrase the same obligation differently."""

# ============================================================
# Step 2: Determination (direct, no filter)
# ============================================================

DETERMINATION_PROMPT = """You are a healthcare compliance analyst for CalOptima Health. Determine whether the following regulatory requirement is met by the policy provisions.

## Requirement:
{requirement}

## Reference: {reference}

## Pre-extracted Policy Provisions (ranked by relevance):
{provisions_text}

## Original Policy Text (raw pages from the most relevant policies):
{raw_text}

## How to analyze:
1. Read EVERY pre-extracted provision carefully — relevant ones may appear anywhere in the list.
2. ALSO read the Original Policy Text — it may contain relevant content that was not captured in the pre-extracted provisions.
3. For each source, ask: "Does this address any part of the requirement?"
4. Consider ALL sources TOGETHER — provisions + raw text can combine to satisfy the requirement.
5. Make your determination. Evidence can come from either pre-extracted provisions or the raw policy text.

## Determination Rules:

**"met"** — The requirement's core obligation is substantively covered by one or more provisions.
Rules for "met":
- The WHO (actor) and WHAT (obligation) are addressed, even if worded differently
- Missing specific details like form names, law citations, or revenue codes does NOT prevent "met" if the core obligation is covered
- "shall" = "must", "CalOptima Health" = "MCP", "Member" = "beneficiary"
- Multiple provisions combining to cover different parts of one requirement = "met"

Examples of "met":
- Req: "MCPs must facilitate timely hospice election within 24 hours"
  Provisions: "Members may access Hospice Care within twenty-four (24) hours of Notification"
  → met (same obligation, same timeline)

- Req: "Member may elect hospice for two 90-day periods followed by unlimited 60-day periods"
  Provisions: "A Member may elect hospice benefits for two election periods of ninety days each and unlimited subsequent periods of sixty days each"
  → met (exact same substance, different wording)

- Req: "MCP procedures must facilitate Member election of hospice care services"
  Provisions: "CalOptima Health shall ensure timely hospice care access" + "Notification/Validation process for hospice election"
  → met (procedures exist that facilitate election)

**"partial"** — Provisions address the SAME TOPIC and SAME TYPE OF OBLIGATION but are missing major specific elements.
Rules for "partial":
- The topic matches AND some specific obligations match, but important parts are missing
- Example: requirement asks for X + Y + Z, provisions cover X and Y but not Z

**"not_met"** — The provisions are about a COMPLETELY DIFFERENT SUBJECT.
Rules for "not_met":
- ONLY use this when no provision touches the requirement's subject at all
- If provisions discuss the same topic (e.g., hospice) but don't cover the specific obligation → that's "partial", NOT "not_met"
- If you're unsure between "partial" and "not_met", choose "partial"

## Important:
- NEVER say "not_met" if any provision relates to the same subject area as the requirement
- Err on the side of "met" for borderline cases where the substance is covered but wording differs
- Include ALL relevant provisions as evidence

Respond in JSON:
{{
    "analysis": "Brief analysis of which provisions relate to this requirement and how",
    "status": "met" | "not_met" | "partial",
    "confidence": "high" | "medium" | "low",
    "reasoning": "Final determination summary",
    "evidence": [
        {{
            "policy_code": "the policy code",
            "excerpt": "exact quote from the provision",
            "section": "section name if available",
            "page": page_number_or_null
        }}
    ]
}}"""


@retry(
    stop=stop_after_attempt(8),
    wait=wait_exponential(multiplier=2, min=2, max=120),
    retry=retry_if_exception_type((RateLimitError, Exception)),
)
async def _extract_search_terms(
    requirement: Requirement,
    client: AsyncOpenAI,
) -> dict:
    """Step 1: Extract search terms using gpt-4o-mini."""
    response = await client.chat.completions.create(
        model=settings.filter_model,
        messages=[
            {"role": "system", "content": SEARCH_EXTRACTION_PROMPT},
            {"role": "user", "content": requirement.text},
        ],
        response_format={"type": "json_object"},
        temperature=0,
        max_tokens=500,
        seed=42,
    )
    return json.loads(response.choices[0].message.content)


def _get_raw_policy_context(provisions: list[dict], max_chars: int = 8000) -> str:
    """Fetch raw page text from the most relevant policies.
    This catches content that was missed during provision extraction.
    Reads ALL pages of the primary policy to ensure nothing is missed."""
    if not provisions:
        return "(No policy context available)"

    # Find the most frequently referenced policy
    policy_counts: dict[str, int] = {}
    page_hints: dict[str, set[int]] = {}
    for p in provisions[:15]:
        code = p.get("policy_code", "")
        if code:
            policy_counts[code] = policy_counts.get(code, 0) + 1
            page = p.get("page", 0)
            if page:
                if code not in page_hints:
                    page_hints[code] = set()
                page_hints[code].add(page)

    if not policy_counts:
        return "(No policy context available)"

    # Sort policies by frequency (most referenced first)
    sorted_policies = sorted(policy_counts.keys(), key=lambda c: -policy_counts[c])

    raw_parts = []
    total_chars = 0

    for code in sorted_policies[:2]:  # Top 2 policies
        # For the primary policy, read a wide range of pages (not just those referenced)
        # This catches glossary entries, definitions, and provisions on pages not directly referenced
        hints = sorted(page_hints.get(code, set()))
        if hints:
            min_page = max(1, min(hints) - 1)
            max_page = max(hints) + 5  # Read extra pages beyond the last referenced
            pages_to_read = list(range(min_page, max_page + 1))
        else:
            pages_to_read = list(range(1, 25))  # Default: read first 25 pages

        page_data = get_page_text(code, pages_to_read)
        for pd in sorted(page_data, key=lambda x: x["page"]):
            text = pd["text"].strip()
            if total_chars + len(text) > max_chars:
                break
            raw_parts.append(f"[{code} Page {pd['page']}]\n{text}")
            total_chars += len(text)
        if total_chars >= max_chars:
            break

    return "\n\n".join(raw_parts) if raw_parts else "(No raw text retrieved)"


@retry(
    stop=stop_after_attempt(8),
    wait=wait_exponential(multiplier=2, min=2, max=120),
    retry=retry_if_exception_type((RateLimitError, Exception)),
)
async def _determine_compliance(
    requirement: Requirement,
    provisions: list[dict],
    client: AsyncOpenAI,
) -> dict:
    """Step 2: Determine compliance using gpt-4o. Includes raw policy text for completeness."""
    if not provisions:
        provisions_text = "(No provisions found in the policy knowledge base)"
    else:
        parts = []
        for i, p in enumerate(provisions[:15]):
            obligation = p.get("obligation", "")
            quote = p.get("exact_quote", "")
            code = p.get("policy_code", "unknown")
            section = p.get("section", "")
            page = p.get("page", "")
            score = p.get("similarity_score", 0)

            parts.append(
                f"[{i+1}] Policy: {code} | Section: {section} | Page: {page} | Relevance: {score:.2f}\n"
                f"Obligation: {obligation}\n"
                f"Exact Quote: {quote}"
            )
        provisions_text = "\n\n---\n\n".join(parts)

    # Fetch raw policy text from the most relevant policies
    raw_text = _get_raw_policy_context(provisions)

    prompt = DETERMINATION_PROMPT.format(
        requirement=requirement.text,
        reference=requirement.reference or "N/A",
        provisions_text=provisions_text,
        raw_text=raw_text,
    )

    response = await client.chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=0,
        max_tokens=3000,
        seed=42,
    )

    return json.loads(response.choices[0].message.content)


async def _do_check(
    requirement: Requirement,
    client: AsyncOpenAI,
    collection,
) -> RequirementResult:
    """Inner pipeline: search → determine. Raises on failure."""
    # Step 1: Extract search terms (gpt-4o-mini)
    search_terms = await _extract_search_terms(requirement, client)
    queries = search_terms.get("queries", [requirement.text[:100]])
    keywords = search_terms.get("keywords", [])
    topics = search_terms.get("topics", [])

    # Step 2: Multi-strategy search (deterministic)
    candidates = await multi_search(
        queries=queries,
        keywords=keywords,
        topics=topics,
        collection=collection,
        top_k=30,
    )

    logger.debug(f"[{requirement.id}] Search found {len(candidates)} candidates")

    # Step 3: Determination (gpt-4o) — top 15 by score, no LLM filter
    verdict = await _determine_compliance(requirement, candidates, client)

    status = ComplianceStatus(verdict.get("status", "not_met"))

    # Safety net: if search found high-similarity provisions but LLM said not_met
    high_sim = [p for p in candidates if p.get("similarity_score", 0) >= 0.6]
    if status == ComplianceStatus.not_met and len(high_sim) > 0:
        logger.info(f"[{requirement.id}] Safety net: {len(high_sim)} high-similarity provisions, upgrading not_met -> partial")
        status = ComplianceStatus.partial

    # Parse evidence
    evidence_list = []
    for e in verdict.get("evidence", []):
        evidence_list.append(Evidence(
            policy_code=e.get("policy_code", "unknown"),
            excerpt=e.get("excerpt", ""),
            section=e.get("section"),
            page=e.get("page"),
        ))

    return RequirementResult(
        requirement=requirement,
        status=status,
        confidence=verdict.get("confidence", "low"),
        evidence=evidence_list,
        reasoning=verdict.get("reasoning", ""),
    )


async def check_single_requirement(
    requirement: Requirement,
    client: AsyncOpenAI,
    collection,
) -> RequirementResult:
    """Outer retry wrapper: retries the entire pipeline up to 3 times on failure."""
    max_retries = 3
    for attempt in range(max_retries):
        try:
            return await _do_check(requirement, client, collection)
        except Exception as e:
            if attempt < max_retries - 1:
                wait = 30 * (attempt + 1)
                logger.warning(
                    f"[{requirement.id}] Attempt {attempt + 1}/{max_retries} failed ({type(e).__name__}), "
                    f"retrying entire pipeline in {wait}s"
                )
                await asyncio.sleep(wait)
            else:
                error_type = type(e).__name__
                logger.error(f"[{requirement.id}] All {max_retries} attempts failed: {e}")
                return RequirementResult(
                    requirement=requirement,
                    status=ComplianceStatus.not_met,
                    confidence="low",
                    evidence=[],
                    reasoning=f"[ERROR: {error_type}] Analysis failed after {max_retries} full retries: {str(e)[:200]}",
                )
    # Should never reach here, but just in case
    return RequirementResult(
        requirement=requirement,
        status=ComplianceStatus.not_met,
        confidence="low",
        evidence=[],
        reasoning="[ERROR] Unexpected failure",
    )


async def run_compliance_check(
    requirements: list[Requirement],
    client: AsyncOpenAI,
    collection,
    on_result=None,
) -> list[RequirementResult]:
    """Check all requirements with controlled concurrency."""
    semaphore = asyncio.Semaphore(settings.max_concurrent_llm)

    async def check_with_semaphore(req: Requirement):
        async with semaphore:
            result = await check_single_requirement(req, client, collection)
            if on_result:
                on_result(result)
            return result

    tasks = [check_with_semaphore(req) for req in requirements]
    results = await asyncio.gather(*tasks)
    return list(results)
