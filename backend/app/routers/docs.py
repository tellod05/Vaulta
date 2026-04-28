from __future__ import annotations

import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.auth import get_current_user
from app.core.config import settings
from app.core.ingest import chunk_text, extract_text, save_upload_bytes
from app.core.ollama import OllamaClient
from app.core.rag_store import RAGStore
from app.db.deps import get_db
from app.db.models import User
from app.schemas import UploadDocResponse


router = APIRouter()


@router.post("/docs/upload", response_model=UploadDocResponse)
async def upload_doc(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    file: UploadFile = File(...),
    collection: str = Form("public"),
) -> UploadDocResponse:
    if user.role.name not in {"admin", "manager", "auditor"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only admin/manager/auditor users can upload documents")

    # Very small RBAC demo: only admin/manager can upload to restricted collections.
    restricted = {"hr", "finance"}
    if collection in restricted and user.role.name not in {"admin", "manager"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden collection")

    data = await file.read()
    stored_path = save_upload_bytes(docs_path=settings.DOCS_PATH, filename=file.filename, data=data)
    source = os.path.basename(stored_path)

    text = extract_text(stored_path)
    chunks = chunk_text(text)
    if not chunks:
        raise HTTPException(status_code=400, detail="No text extracted from document")

    # Safety cap for prototype: avoid huge uploads taking forever.
    if len(chunks) > 80:
        chunks = chunks[:80]

    ollama = OllamaClient()
    try:
        embeddings = await ollama.embed_many(texts=chunks)
    except Exception as e:
        raise HTTPException(
            status_code=504,
            detail=f"Embedding timed out or failed. Try a smaller document, or install a faster embed model (recommended: nomic-embed-text). ({e})",
        )

    store = RAGStore()
    store.add_chunks(source=source, collection=collection, chunks=chunks, embeddings=embeddings)

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="docs.upload",
        resource_type="document",
        resource_id=source,
        outcome="success",
        metadata={"collection": collection, "chunks": len(chunks)},
    )

    return UploadDocResponse(source=source, stored_path=stored_path, chunks_indexed=len(chunks))

