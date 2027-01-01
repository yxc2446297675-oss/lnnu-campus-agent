"""Dedicated tools for the Smart Campus Guidance Agent.

Tool 1: search_url_routes  - Precision keyword + bigram + optional semantic match over verified URL whitelist.
Tool 2: search_policy_docs - Semantic vector search over ChromaDB campus policy chunks.
"""

from __future__ import annotations

import json
import re
from typing import List, Dict, Any, Set

import chromadb

from app.config import settings
from app.llm_client import get_embedding

# Common Chinese stop-bigrams that should not inflate URL route scores
_STOP_WORDS = {
    "请问", "怎么", "哪里", "在哪", "什么", "可以", "一下", "帮我", "给我",
    "学校", "辽宁", "师范", "大学", "网址", "链接", "入口", "网站", "官网",
    "我想", "我要", "如何", "应该", "需要", "查询", "办理", "系统", "平台",
}


def load_url_index() -> List[Dict[str, Any]]:
    if not settings.url_index_path.exists():
        return []
    return json.loads(settings.url_index_path.read_text(encoding="utf-8"))


def get_allowed_urls() -> Set[str]:
    """Return the exact set of verified HTTP(S) URLs permitted in Agent responses."""
    allowed: Set[str] = set()
    for item in load_url_index():
        url = item.get("url", "").strip()
        if url.startswith(("http://", "https://")):
            allowed.add(url)
            allowed.add(url.rstrip("/"))
    return allowed


def search_url_routes(query: str, top_k: int = 3) -> List[Dict[str, Any]]:
    """Match user query against verified campus URL whitelist with weighted keyword scoring."""
    entries = load_url_index()
    q = query.strip().lower()
    if not q or not entries:
        return []

    # Build cleaned bigrams (excluding generic stop-words)
    raw_bigrams = {q[i:i + 2] for i in range(len(q) - 1)} if len(q) >= 2 else set()
    meaningful_bigrams = {
        bg for bg in raw_bigrams
        if bg not in _STOP_WORDS and re.search(r"[\u4e00-\u9fffa-z0-9]", bg)
    }

    scored = []
    for item in entries:
        url = item.get("url", "").strip()
        if not url.startswith(("http://", "https://")):
            continue

        score = 0.0
        matched_keywords: List[str] = []
        name = item.get("name", "").lower()
        desc = item.get("description", "").lower()
        cat = item.get("category", "").lower()
        keywords = [kw.lower() for kw in item.get("keywords", [])]

        # 1. Exact full name match
        if name and name in q:
            score += 20.0

        # 2. Exact keyword match (strongest domain signal, longer keyword = higher weight)
        for kw in keywords:
            if not kw:
                continue
            if kw in q:
                score += 10.0 + len(kw) * 1.5
                matched_keywords.append(kw)
            else:
                # Partial bigram hit inside a keyword (e.g., "学费" in "交学费")
                kw_hits = sum(1 for bg in meaningful_bigrams if bg in kw)
                if kw_hits > 0:
                    score += kw_hits * 5.0
                    matched_keywords.append(kw)

        # 3. Category match
        if cat and cat in q:
            score += 8.0

        # 4. Meaningful bigram overlap in name/description
        haystack = f"{name} {cat} {desc}"
        for bg in meaningful_bigrams:
            if bg in haystack:
                score += 2.0

        # Penalize generic portal homepage unless user specifically asks for homepage/portal
        if item.get("id") == "home_portal" and not matched_keywords:
            score *= 0.3

        if score >= 4.0:
            scored.append((score, item, list(dict.fromkeys(matched_keywords))))

    scored.sort(key=lambda x: x[0], reverse=True)
    results = []
    for score, item, mkws in scored[:top_k]:
        results.append({
            "id": item["id"],
            "name": item["name"],
            "category": item.get("category", ""),
            "url": item["url"],
            "description": item.get("description", ""),
            "matched_keywords": mkws,
            "score": round(score, 2),
        })
    return results


def get_policy_chunk_count() -> int:
    if not settings.chroma_dir.exists():
        return 0
    try:
        chroma_client = chromadb.PersistentClient(path=str(settings.chroma_dir))
        collection = chroma_client.get_collection(name=settings.chroma_collection)
        return collection.count()
    except Exception:
        return 0


def search_policy_docs(query: str, top_k: int = 4, min_similarity: float = 0.35) -> List[Dict[str, Any]]:
    """Retrieve top-k relevant campus policy document chunks from ChromaDB above similarity threshold."""
    if not settings.chroma_dir.exists():
        return []
    chroma_client = chromadb.PersistentClient(path=str(settings.chroma_dir))
    try:
        collection = chroma_client.get_collection(name=settings.chroma_collection)
    except Exception:
        return []

    if collection.count() == 0:
        return []

    query_emb = get_embedding(query)
    res = collection.query(
        query_embeddings=[query_emb],
        n_results=min(top_k, collection.count()),
        include=["documents", "metadatas", "distances"],
    )

    docs = res.get("documents", [[]])[0]
    metas = res.get("metadatas", [[]])[0]
    dists = res.get("distances", [[]])[0]

    hits = []
    for doc_text, meta, dist in zip(docs, metas, dists):
        sim = round(1.0 - float(dist), 4)
        if sim < min_similarity:
            continue
        hits.append({
            "source": (meta or {}).get("source", "unknown"),
            "chunk_index": (meta or {}).get("chunk_index", 0),
            "similarity": sim,
            "content": doc_text,
        })
    return hits
