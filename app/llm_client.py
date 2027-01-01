"""Unified LLM Chat & Embedding client supporting both local Ollama and cloud OpenAI-compatible APIs."""

from __future__ import annotations

from typing import Dict, List
import httpx

from app.config import settings


def chat_completion(messages: List[Dict[str, str]], temperature: float = 0.2) -> str:
    """Call configured LLM backend (ollama or openai_compatible)."""
    if settings.llm_provider == "openai_compatible":
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured for openai_compatible mode.")
        with httpx.Client() as client:
            resp = client.post(
                f"{settings.openai_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.openai_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": settings.openai_llm_model,
                    "messages": messages,
                    "temperature": temperature,
                    "stream": False,
                },
                timeout=90.0,
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"].strip()

    # Default: local Ollama
    with httpx.Client() as client:
        resp = client.post(
            f"{settings.ollama_base_url}/api/chat",
            json={
                "model": settings.llm_model,
                "messages": messages,
                "stream": False,
                "options": {
                    "temperature": temperature,
                    "num_ctx": 4096,
                },
            },
            timeout=120.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("message", {}).get("content", "").strip()


def get_embedding(text: str) -> List[float]:
    """Generate vector embedding using configured backend (ollama or openai_compatible)."""
    if settings.embed_provider == "openai_compatible":
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured for openai_compatible embeddings.")
        with httpx.Client() as client:
            resp = client.post(
                f"{settings.openai_base_url}/embeddings",
                headers={
                    "Authorization": f"Bearer {settings.openai_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": settings.openai_embed_model,
                    "input": text,
                },
                timeout=60.0,
            )
            resp.raise_for_status()
            data = resp.json()
            return data["data"][0]["embedding"]

    # Default: local Ollama
    with httpx.Client() as client:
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
