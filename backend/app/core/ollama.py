from __future__ import annotations

from typing import Any

import httpx

from app.core.config import settings


class OllamaClient:
    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or settings.OLLAMA_BASE_URL).rstrip("/")

    async def embed(self, *, text: str, model: str | None = None) -> list[float]:
        payload = {"model": model or settings.OLLAMA_EMBED_MODEL, "prompt": text, "keep_alive": "10m"}
        timeout = httpx.Timeout(connect=10.0, read=300.0, write=30.0, pool=30.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.post(f"{self.base_url}/api/embeddings", json=payload)
            r.raise_for_status()
            data = r.json()
            return data["embedding"]

    async def embed_many(self, *, texts: list[str], model: str | None = None) -> list[list[float]]:
        if not texts:
            return []
        selected_model = model or settings.OLLAMA_EMBED_MODEL
        timeout = httpx.Timeout(connect=10.0, read=300.0, write=30.0, pool=30.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            # Newer Ollama supports batched embeddings via /api/embed. Fall back for older installs.
            batched = {
                "model": selected_model,
                "input": texts,
                "keep_alive": "10m",
            }
            r = await client.post(f"{self.base_url}/api/embed", json=batched)
            if r.status_code != 404:
                r.raise_for_status()
                data = r.json()
                embeddings = data.get("embeddings")
                if isinstance(embeddings, list) and len(embeddings) == len(texts):
                    return embeddings

            out: list[list[float]] = []
            for text in texts:
                r = await client.post(
                    f"{self.base_url}/api/embeddings",
                    json={"model": selected_model, "prompt": text, "keep_alive": "10m"},
                )
                r.raise_for_status()
                out.append(r.json()["embedding"])
            return out

    async def chat(
        self,
        *,
        messages: list[dict[str, Any]],
        model: str | None = None,
        options: dict[str, Any] | None = None,
        keep_alive: str | None = None,
    ) -> str:
        payload: dict[str, Any] = {"model": model or settings.OLLAMA_CHAT_MODEL, "messages": messages, "stream": False}
        if options:
            payload["options"] = options
        if keep_alive:
            payload["keep_alive"] = keep_alive
        timeout = httpx.Timeout(connect=10.0, read=300.0, write=30.0, pool=30.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.post(f"{self.base_url}/api/chat", json=payload)
            r.raise_for_status()
            data = r.json()
            return data["message"]["content"]

