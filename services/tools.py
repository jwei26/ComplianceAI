from __future__ import annotations

import json
import logging
from typing import Any

from database import (
    search_policies_by_topic, search_provisions_keyword,
    search_provisions_by_policy_codes, get_page_text,
    get_all_policies,
)

logger = logging.getLogger(__name__)


async def semantic_search(
    query: str,
    collection,
    top_k: int = 20,
    policy_codes_filter: list[str] | None = None,
) -> list[dict]:
    """Search provisions via ChromaDB vector similarity."""
    try:
        query_params: dict[str, Any] = {
            "query_texts": [query],
            "n_results": top_k,
            "include": ["documents", "metadatas", "distances"],
        }
        if policy_codes_filter:
            if len(policy_codes_filter) == 1:
                query_params["where"] = {"policy_code": policy_codes_filter[0]}
            else:
                query_params["where"] = {"policy_code": {"$in": policy_codes_filter}}

        results = collection.query(**query_params)

        if not results["ids"][0]:
            return []

        provisions = []
        for i, doc_id in enumerate(results["ids"][0]):
            meta = results["metadatas"][0][i]
            distance = results["distances"][0][i]
            doc_text = results["documents"][0][i]

            parts = doc_text.split("\n\n", 1)
            obligation = parts[0] if parts else doc_text
            exact_quote = parts[1] if len(parts) > 1 else ""

            provisions.append({
                "provision_id": doc_id,
                "policy_code": meta.get("policy_code", ""),
                "folder": meta.get("folder", ""),
                "section": meta.get("section", ""),
                "page": meta.get("page", 0),
                "actor": meta.get("actor", ""),
                "threshold": meta.get("threshold", ""),
                "obligation": obligation,
                "exact_quote": exact_quote,
                "similarity_score": round(1 - distance, 3),
                "source": "semantic",
            })

        return provisions
    except Exception as e:
        logger.error(f"semantic_search error: {e}")
        return []


def keyword_search(keywords: list[str], top_k: int = 20) -> list[dict]:
    """Search provisions by keyword matching in SQLite.
    Each keyword is searched independently, results are merged with scoring."""
    all_results = {}

    for kw in keywords:
        # Search each keyword individually
        results = search_provisions_keyword([kw], top_k=top_k)
        for r in results:
            pid = r["id"]
            if pid not in all_results:
                r["source"] = "keyword"
                r["similarity_score"] = 0.4  # Base score
                r["keyword_hits"] = 1
                all_results[pid] = r
            else:
                # More keyword hits = higher score
                all_results[pid]["keyword_hits"] += 1
                all_results[pid]["similarity_score"] = 0.4 + (all_results[pid]["keyword_hits"] * 0.1)

    # Sort by number of keyword hits (more hits = more relevant)
    ranked = sorted(all_results.values(), key=lambda x: x.get("keyword_hits", 0), reverse=True)
    return ranked[:top_k]


def topic_search(topics: list[str]) -> list[str]:
    """Find policy codes related to given topics. Returns policy_codes."""
    policy_codes = set()
    all_policies = get_all_policies()

    for topic in topics:
        topic_lower = topic.lower()
        # Exact match in topics JSON
        matched = search_policies_by_topic(topic)
        for p in matched:
            policy_codes.add(p["policy_code"])

        # Fuzzy match in title and topics
        for p in all_policies:
            if topic_lower in p["title"].lower():
                policy_codes.add(p["policy_code"])
            if any(topic_lower in t.lower() for t in p["topics"]):
                policy_codes.add(p["policy_code"])

    return list(policy_codes)


async def multi_search(
    queries: list[str],
    keywords: list[str],
    topics: list[str],
    collection,
    top_k: int = 30,
) -> list[dict]:
    """Execute multiple search strategies and merge results.

    1. Topic search → find relevant policy codes
    2. Semantic search with multiple queries (global + topic-filtered)
    3. Keyword search (per-keyword, scored by hit count)
    4. Merge, deduplicate, rank
    """
    all_provisions = {}  # provision_id -> provision dict (dedup)

    # Step 1: Find relevant policies by topic
    relevant_policy_codes = topic_search(topics) if topics else []
    logger.debug(f"Topic search found {len(relevant_policy_codes)} policies for topics {topics}")

    # Step 2: Semantic searches
    for query in queries:
        # Global semantic search
        results = await semantic_search(query, collection, top_k=20)
        for p in results:
            pid = p["provision_id"]
            if pid not in all_provisions:
                all_provisions[pid] = p
            else:
                # Keep higher score
                existing_score = all_provisions[pid]["similarity_score"]
                all_provisions[pid]["similarity_score"] = max(existing_score, p["similarity_score"])

        # Topic-filtered semantic search (more precise)
        if relevant_policy_codes:
            results = await semantic_search(query, collection, top_k=20, policy_codes_filter=relevant_policy_codes)
            for p in results:
                pid = p["provision_id"]
                boosted_score = p["similarity_score"] + 0.15
                if pid not in all_provisions:
                    p["similarity_score"] = boosted_score
                    all_provisions[pid] = p
                else:
                    all_provisions[pid]["similarity_score"] = max(
                        all_provisions[pid]["similarity_score"], boosted_score
                    )

    # Step 3: Keyword search — each keyword searched independently
    if keywords:
        kw_results = keyword_search(keywords, top_k=20)
        for p in kw_results:
            pid = p.get("id", "")
            if not pid:
                continue
            if pid not in all_provisions:
                all_provisions[pid] = {
                    "provision_id": pid,
                    "policy_code": p.get("policy_code", ""),
                    "obligation": p.get("obligation", ""),
                    "exact_quote": p.get("exact_quote", ""),
                    "section": p.get("section", ""),
                    "page": p.get("page", 0),
                    "actor": p.get("actor", ""),
                    "threshold": p.get("threshold", ""),
                    "similarity_score": p.get("similarity_score", 0.4),
                    "source": "keyword",
                }
            else:
                # Boost: found by keyword too
                all_provisions[pid]["similarity_score"] += 0.1

    # Step 5: Sort by score, return top results
    ranked = sorted(all_provisions.values(), key=lambda x: x.get("similarity_score", 0), reverse=True)
    return ranked[:top_k]


def read_policy_page(policy_code: str, pages: list[int]) -> str:
    """Read original page text from SQLite."""
    page_data = get_page_text(policy_code, pages)
    if not page_data:
        return f"No text found for {policy_code} pages {pages}"
    result = []
    for p in sorted(page_data, key=lambda x: x["page"]):
        result.append(f"[Page {p['page']}]\n{p['text']}")
    return "\n\n".join(result)
