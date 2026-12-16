# SPDX-License-Identifier: AGPL-3.0-only
"""HTTP-boundary PDF upload validation (size caps + magic-byte check)."""

from __future__ import annotations

from fastapi import HTTPException, UploadFile

MAX_SINGLE_PDF_BYTES = 50 * 1024 * 1024  # 50 MiB per PDF
MAX_BATCH_PDF_BYTES = 200 * 1024 * 1024  # 200 MiB per batch request
_READ_CHUNK_BYTES = 1024 * 1024  # 1 MiB streaming chunks


async def read_validated_pdf_upload(
    upload: UploadFile,
    *,
    default_filename: str = "documento.pdf",
    max_bytes: int = MAX_SINGLE_PDF_BYTES,
    require_pdf_magic: bool = True,
) -> tuple[str, bytes]:
    """Streams an uploaded file with strict memory cap and optional %PDF- header validation."""
    filename = (upload.filename or default_filename).strip() or default_filename
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            limit_mb = max_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=413,
                detail=f"Arquivo '{filename}' excede o limite máximo de {limit_mb} MB.",
            )
        chunks.append(chunk)

    content = b"".join(chunks)
    if not content:
        raise HTTPException(
            status_code=400,
            detail=f"Arquivo '{filename}' está vazio.",
        )
    if require_pdf_magic and not content.lstrip()[:5].startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail=f"Arquivo '{filename}' não é um PDF válido (assinatura %PDF- ausente).",
        )
    return filename, content


async def read_validated_pdf_batch(
    uploads: list[UploadFile],
    *,
    default_filename: str = "documento.pdf",
    max_single_bytes: int = MAX_SINGLE_PDF_BYTES,
    max_batch_bytes: int = MAX_BATCH_PDF_BYTES,
    require_pdf_magic: bool = True,
) -> list[tuple[str, bytes]]:
    """Reads and validates a batch of PDF uploads enforcing per-file and total batch caps."""
    loaded: list[tuple[str, bytes]] = []
    batch_total = 0
    for f in uploads:
        filename, content = await read_validated_pdf_upload(
            f,
            default_filename=default_filename,
            max_bytes=max_single_bytes,
            require_pdf_magic=require_pdf_magic,
        )
        batch_total += len(content)
        if batch_total > max_batch_bytes:
            limit_mb = max_batch_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=413,
                detail=f"Lote excede o limite máximo total de {limit_mb} MB.",
            )
        loaded.append((filename, content))
    return loaded
