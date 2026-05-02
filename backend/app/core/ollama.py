from __future__ import annotations

import asyncio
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
        batch_size = max(1, int(settings.OLLAMA_EMBED_BATCH_SIZE))
        timeout = httpx.Timeout(connect=10.0, read=300.0, write=30.0, pool=30.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            out: list[list[float]] = []
            supports_batched_endpoint: bool | None = None
            for i in range(0, len(texts), batch_size):
                batch = texts[i : i + batch_size]
                if supports_batched_endpoint is not False:
                    # Newer Ollama supports batch embeddings via /api/embed.
                    r = await client.post(
                        f"{self.base_url}/api/embed",
                        json={"model": selected_model, "input": batch, "keep_alive": "10m"},
                    )
                    if r.status_code == 404:
                        supports_batched_endpoint = False
                    else:
                        supports_batched_endpoint = True
                        r.raise_for_status()
                        data = r.json()
                        embeddings = data.get("embeddings")
                        if isinstance(embeddings, list) and len(embeddings) == len(batch):
                            out.extend(embeddings)
                            continue
                        
                results = await asyncio.gather(
                    *[
                        client.post(
                            f"{self.base_url}/api/embeddings",
                            json={"model": selected_model, "prompt": text, "keep_alive": "10m"},
                        )
                        for text in batch
                    ]
                )
                for resp in results:
                    resp.raise_for_status()
                    out.append(resp.json()["embedding"])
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

