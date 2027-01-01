r"""Build ChromaDB vector index from campus policy documents and validate URL routing index.

Usage:
    .\.venv\Scripts\python.exe scripts\build_index.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import List, Dict, Any

import chromadb
from pypdf import PdfReader
import docx

# Allow running directly as a script from project root
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import settings
from app.llm_client import get_embedding


def read_document_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in {".txt", ".md"}:
        return path.read_text(encoding="utf-8", errors="ignore")
    if ext == ".pdf":
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages)
    if ext == ".docx":
        d = docx.Document(str(path))
        parts = [p.text.strip() for p in d.paragraphs if p.text.strip()]
        for table in d.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n".join(parts)
    return ""


def chunk_text(text: str, chunk_size: int = 450, overlap: int = 80) -> List[str]:
    """Split Chinese/mixed policy text into overlapping chunks preferring paragraph boundaries."""
    cleaned_lines = [line.strip() for line in text.splitlines() if line.strip()]
    normalized = "\n".join(cleaned_lines)
    if not normalized:
        return []

    chunks: List[str] = []
    start = 0
    n = len(normalized)
    while start < n:
        end = min(start + chunk_size, n)
        if end < n:
            # Prefer breaking at newline or Chinese sentence end within the last 100 chars
            window = normalized[max(start + chunk_size // 2, end - 100):end]
            for sep in ("\n", "。", "；", "！", "？"):
                idx = window.rfind(sep)
                if idx != -1:
                    end = max(start + chunk_size // 2, end - 100) + idx + 1
                    break
        piece = normalized[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return chunks


def get_ollama_embedding(client: httpx.Client, text: str) -> List[float]:
    resp = client.post(
        f"{settings.ollama_base_url}/api/embed",
        json={"model": settings.embed_model, "input": text},
        timeout=60.0,
    )
    resp.raise_for_status()
    data = resp.json()
    embeddings = data.get("embeddings")
    if not embeddings or not embeddings[0]:
        raise RuntimeError(f"Empty embedding returned by Ollama: {data}")
    return embeddings[0]


def validate_url_index() -> List[Dict[str, Any]]:
    if not settings.url_index_path.exists():
        print(f"[WARN] URL index not found: {settings.url_index_path}")
        return []
    entries = json.loads(settings.url_index_path.read_text(encoding="utf-8"))
    valid_count = 0
    for item in entries:
        url = item.get("url", "")
        if url.startswith(("http://", "https://")):
            valid_count += 1
        else:
            print(f"[WARN] Unfilled URL entry: {item.get('id')} -> {url}")
    print(f"[URL Index] Total={len(entries)}, Valid HTTP(S)={valid_count}")
    return entries


def build_vector_index() -> None:
    docs_dir = settings.docs_dir
    docs_dir.mkdir(parents=True, exist_ok=True)
    doc_files = [
        p for p in sorted(docs_dir.rglob("*"))
        if p.is_file()
        and p.suffix.lower() in {".pdf", ".docx", ".txt", ".md"}
        and p.name.lower() != "readme.md"
    ]

    if not doc_files:
        print(f"[INFO] No policy documents found in {docs_dir}. Add .pdf/.docx/.txt/.md files first.")
        return

    settings.chroma_dir.mkdir(parents=True, exist_ok=True)
    chroma_client = chromadb.PersistentClient(path=str(settings.chroma_dir))

    # Recreate collection cleanly so re-runs never leave stale chunks
    try:
        chroma_client.delete_collection(name=settings.chroma_collection)
    except Exception:
        pass
    collection = chroma_client.create_collection(
        name=settings.chroma_collection,
        metadata={"hnsw:space": "cosine"},
    )

    total_chunks = 0
    for file_path in doc_files:
        raw_text = read_document_text(file_path)
        chunks = chunk_text(raw_text)
        if not chunks:
            print(f"[SKIP] Empty text: {file_path.name}")
            continue
        ids = []
        embeddings = []
        metadatas = []
        for idx, chunk in enumerate(chunks):
            emb = get_embedding(chunk)
            ids.append(f"{file_path.stem}__chunk_{idx:04d}")
            embeddings.append(emb)
            metadatas.append({
                "source": file_path.name,
                "chunk_index": idx,
            })
        collection.add(
            ids=ids,
            documents=chunks,
            embeddings=embeddings,
            metadatas=metadatas,
        )
        total_chunks += len(chunks)
        print(f"[OK] Indexed {file_path.name}: {len(chunks)} chunks")

    print(f"[DONE] Indexed {len(doc_files)} documents ({total_chunks} chunks) into {settings.chroma_dir}")


if __name__ == "__main__":
    validate_url_index()
    build_vector_index()
