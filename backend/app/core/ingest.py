from __future__ import annotations

import os
import re
from pathlib import Path

from pypdf import PdfReader


def save_upload_bytes(*, docs_path: str, filename: str, data: bytes) -> str:
    os.makedirs(docs_path, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", filename).strip("_") or "upload"
    out = Path(docs_path) / safe_name
    # avoid overwrite
    if out.exists():
        out = Path(docs_path) / f"{out.stem}_{os.urandom(3).hex()}{out.suffix}"
    out.write_bytes(data)
    return str(out)


def extract_text(path: str) -> str:
    p = Path(path)
    suffix = p.suffix.lower()

    if suffix in {".txt", ".md"}:
        return p.read_text(encoding="utf-8", errors="ignore")

    if suffix == ".pdf":
        reader = PdfReader(path)
        parts: list[str] = []
        for page in reader.pages:
            parts.append(page.extract_text() or "")
        return "\n".join(parts)

    # fallback: treat as text
    return p.read_text(encoding="utf-8", errors="ignore")


def chunk_text(text: str, *, max_chars: int = 1200, overlap: int = 150) -> list[str]:
    cleaned = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not cleaned:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", cleaned) if p.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            if current:
                chunks.append(current.strip())
                current = ""
            start = 0
            while start < len(paragraph):
                end = min(len(paragraph), start + max_chars)
                chunk = paragraph[start:end].strip()
                if chunk:
                    chunks.append(chunk)
                if end >= len(paragraph):
                    break
                start = max(0, end - overlap)
            continue

        candidate = f"{current}\n\n{paragraph}".strip() if current else paragraph
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current.strip())
            carry = current[-overlap:].strip() if overlap and current else ""
            current = f"{carry}\n\n{paragraph}".strip() if carry else paragraph

    if current:
        chunks.append(current.strip())
    return chunks

