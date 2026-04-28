from __future__ import annotations

import os
import re
import uuid
from dataclasses import dataclass

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.core.config import settings


def _ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def _collection_name_for_embed_model() -> str:
    model_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", settings.OLLAMA_EMBED_MODEL).strip("_")
    return f"docs_{model_name}"[:63]


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    source: str
    text: str


class RAGStore:
    def __init__(self) -> None:
        _ensure_dir(settings.CHROMA_PATH)
        self._client = chromadb.PersistentClient(
            path=settings.CHROMA_PATH, settings=ChromaSettings(anonymized_telemetry=False)
        )
        self._collection = self._client.get_or_create_collection(name=_collection_name_for_embed_model())

    def add_chunks(
        self,
        *,
        source: str,
        collection: str,
        chunks: list[str],
        embeddings: list[list[float]],
    ) -> list[str]:
        ids: list[str] = []
        metadatas: list[dict] = []
        documents: list[str] = []
        for i, chunk in enumerate(chunks):
            chunk_id = f"{source}:{i}:{uuid.uuid4().hex[:8]}"
            ids.append(chunk_id)
            metadatas.append({"source": source, "collection": collection, "chunk_index": i})
            documents.append(chunk)

        self._collection.add(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)
        return ids

    def query(
        self,
        *,
        embedding: list[float],
        allowed_collections: list[str],
        top_k: int = 5,
    ) -> list[RetrievedChunk]:
        where = {"collection": {"$in": allowed_collections}} if allowed_collections else None
        res = self._collection.query(
            query_embeddings=[embedding],
            n_results=max(1, min(top_k, 10)),
            where=where,
            include=["documents", "metadatas"],
        )

        chunks: list[RetrievedChunk] = []
        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        for cid, doc, meta in zip(ids, docs, metas):
            chunks.append(
                RetrievedChunk(
                    chunk_id=cid,
                    source=str(meta.get("source") or "unknown"),
                    text=str(doc or ""),
                )
            )
        return chunks

