"""Dedicated tools for the Smart Campus Guidance Agent.

Tool 1: search_url_routes  - Precision keyword + bigram match over verified URL whitelist.
Tool 2: search_policy_docs - Semantic vector search over ChromaDB (local/Docker) or lightweight
                             JSON vector index (Vercel serverless, zero heavy C-extensions).
"""

from __future__ import annotations

import json
import math
import re
from typing import List, Dict, Any, Set

from app.config import settings
from app.llm_client import get_embedding

try:
    import chromadb  # type: ignore
except ImportError:
    chromadb = None

# Common Chinese stop-bigrams that should not inflate URL route scores
_STOP_WORDS = {
    "请问", "怎么", "哪里", "在哪", "什么", "可以", "一下", "帮我", "给我",
    "学校", "辽宁", "师范", "大学", "网址", "链接", "入口", "网站", "官网",
    "我想", "我要", "如何", "应该", "需要", "查询", "办理", "系统", "平台",
}

_JSON_VECTORS_PATH = settings.url_index_path.parent / "policy_vectors.json"
_JSON_VECTORS_CACHE: List[Dict[str, Any]] | None = None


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

        if name and name in q:
            score += 20.0

        for kw in keywords:
            if not kw:
                continue
            if kw in q:
                score += 10.0 + len(kw) * 1.5
                matched_keywords.append(kw)
            else:
                kw_hits = sum(1 for bg in meaningful_bigrams if bg in kw)
                if kw_hits > 0:
                    score += kw_hits * 5.0
                    matched_keywords.append(kw)

        if cat and cat in q:
            score += 8.0

        haystack = f"{name} {cat} {desc}"
        for bg in meaningful_bigrams:
            if bg in haystack:
                score += 2.0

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


def _load_json_vectors() -> List[Dict[str, Any]]:
    global _JSON_VECTORS_CACHE
    if _JSON_VECTORS_CACHE is not None:
        return _JSON_VECTORS_CACHE
    if not _JSON_VECTORS_PATH.exists():
        return []
    _JSON_VECTORS_CACHE = json.loads(_JSON_VECTORS_PATH.read_text(encoding="utf-8"))
    return _JSON_VECTORS_CACHE


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def get_policy_chunk_count() -> int:
    if chromadb is not None and settings.chroma_dir.exists():
        try:
            chroma_client = chromadb.PersistentClient(path=str(settings.chroma_dir))
            collection = chroma_client.get_collection(name=settings.chroma_collection)
            cnt = collection.count()
            if cnt > 0:
                return cnt
        except Exception:
            pass
    return len(_load_json_vectors())


def search_policy_docs(query: str, top_k: int = 4, min_similarity: float = 0.35) -> List[Dict[str, Any]]:
    """Retrieve top-k relevant campus policy document chunks (ChromaDB or JSON vector fallback)."""
    # 1. Prefer ChromaDB if available and populated
    if chromadb is not None and settings.chroma_dir.exists():
        try:
            chroma_client = chromadb.PersistentClient(path=str(settings.chroma_dir))
            collection = chroma_client.get_collection(name=settings.chroma_collection)
            if collection.count() > 0:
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
        except Exception:
            pass

    # 2. Serverless-friendly pure-Python JSON vector search fallback
    records = _load_json_vectors()
    if not records:
        return []

    query_emb = get_embedding(query)
    scored = []
    for rec in records:
        sim = _cosine_similarity(query_emb, rec["embedding"])
        if sim >= min_similarity:
            scored.append((sim, rec))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "source": rec.get("source", "unknown"),
            "chunk_index": rec.get("chunk_index", 0),
            "similarity": round(sim, 4),
            "content": rec["content"],
        }
        for sim, rec in scored[:top_k]
    ]
