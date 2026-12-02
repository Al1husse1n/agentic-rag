"""Background Document Indexing Service.

Extracts text from uploaded PDF, DOCX, and TXT files, chunks content,
embeds chunks into ChromaDB, and updates the DocumentSource status and
chunk_count in PostgreSQL.
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any
from uuid import UUID

import anyio
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_postgres import PGVector
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

import src.core.database as db_module
from src.core.config import settings
from src.models.document import DocumentSource

logger = logging.getLogger(__name__)

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 100


def _get_vector_store() -> Any:
    """Lazily load the shared vector store instance."""
    from src.agent.retriever import vector_store

    return vector_store


def _load_docx_documents(file_path: Path) -> list[Document]:
    """Extract text paragraphs from a .docx archive without extra dependencies."""
    with zipfile.ZipFile(file_path, "r") as archive:
        if "word/document.xml" not in archive.namelist():
            raise ValueError(f"Invalid DOCX archive (missing word/document.xml): {file_path.name}")
        xml_bytes = archive.read("word/document.xml")

    root = ET.fromstring(xml_bytes)
    paragraphs: list[str] = []
    for para in root.iter():
        if para.tag.endswith("}p"):
            texts = [node.text for node in para.iter() if node.tag.endswith("}t") and node.text]
            if texts:
                paragraphs.append("".join(texts))

    content = "\n".join(paragraphs).strip()
    if not content:
        return []
    return [Document(page_content=content, metadata={"source": str(file_path)})]


def _load_and_split_document(
    file_path: Path,
    document_id: UUID,
    filename: str,
    category: str,
    audience: str,
) -> list[Document]:
    """Load a file from disk, split it into chunks, and attach document metadata."""
    ext = file_path.suffix.lower()

    if ext == ".pdf":
        raw_docs = PyPDFLoader(str(file_path)).load()
    elif ext == ".txt":
        text = file_path.read_text(encoding="utf-8", errors="replace").strip()
        raw_docs = [Document(page_content=text, metadata={"source": str(file_path)})] if text else []
    elif ext == ".docx":
        raw_docs = _load_docx_documents(file_path)
    else:
        raise ValueError(f"Unsupported file extension for indexing: {ext}")

    if not raw_docs:
        raise ValueError(f"No extractable text content found in '{filename}'.")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    chunks = splitter.split_documents(raw_docs)
    if not chunks:
        raise ValueError(f"Document '{filename}' produced 0 text chunks after splitting.")

    for idx, chunk in enumerate(chunks):
        chunk.metadata.update({
            "document_id": str(document_id),
            "filename": filename,
            "source": filename,
            "category": category,
            "audience": audience,
            "chunk_index": idx,
        })

    return chunks


SUPPORTED_VECTOR_BACKENDS = {"pgvector", "chroma"}


def delete_document_vectors(document_id: UUID, vector_backend: str = "pgvector") -> None:
    """Remove all vector chunks belonging to a given document_id."""
    if vector_backend.lower() not in SUPPORTED_VECTOR_BACKENDS:
        raise ValueError(f"Unsupported vector_backend '{vector_backend}'.")

    vector_store = _get_vector_store()
    try:
        if isinstance(vector_store, PGVector):
            delete_sql = text(
                "DELETE FROM langchain_pg_embedding e "
                "USING langchain_pg_collection c "
                "WHERE e.collection_id = c.uuid "
                "AND c.name = :collection_name "
                "AND e.cmetadata->>'document_id' = :doc_id"
            )
            with vector_store._engine.begin() as conn:  # type: ignore[union-attr]
                conn.execute(
                    delete_sql,
                    {
                        "collection_name": settings.VECTOR_COLLECTION_NAME,
                        "doc_id": str(document_id),
                    },
                )
        else:
            vector_store.delete(where={"document_id": str(document_id)})
    except Exception as exc:
        logger.warning(
            "Vector delete for document_id=%s raised %s (continuing cleanup)",
            document_id,
            exc,
        )


async def adelete_document_vectors(document_id: UUID, vector_backend: str = "pgvector") -> None:
    """Async wrapper to remove vector chunks for a document without blocking the event loop."""
    await anyio.to_thread.run_sync(delete_document_vectors, document_id, vector_backend)


def _index_sync(
    file_path: Path,
    document_id: UUID,
    filename: str,
    category: str,
    audience: str,
    vector_backend: str,
) -> int:
    """Synchronous worker step: parse, chunk, and embed into the vector store."""
    if vector_backend.lower() not in SUPPORTED_VECTOR_BACKENDS:
        raise ValueError(f"Unsupported vector_backend '{vector_backend}'.")

    chunks = _load_and_split_document(
        file_path=file_path,
        document_id=document_id,
        filename=filename,
        category=category,
        audience=audience,
    )
    delete_document_vectors(document_id, vector_backend=vector_backend)
    vector_store = _get_vector_store()
    vector_store.add_documents(chunks)
    return len(chunks)


async def _update_document_status(
    document_id: UUID,
    status_value: str,
    chunk_count: int | None = None,
) -> None:
    """Persist DocumentSource status (and optional chunk_count) in PostgreSQL."""
    try:
        async with db_module.AsyncSessionLocal() as session:
            stmt = select(DocumentSource).where(DocumentSource.id == document_id)
            result = await session.execute(stmt)
            doc = result.scalars().first()
            if doc is None:
                logger.warning("DocumentSource %s not found while updating status to '%s'", document_id, status_value)
                return

            doc.status = status_value
            if chunk_count is not None:
                doc.chunk_count = chunk_count
            await session.commit()
    except SQLAlchemyError as exc:
        logger.exception("Failed updating DocumentSource %s status to '%s': %s", document_id, status_value, exc)


async def index_document_background(
    document_id: UUID,
    file_path: Path,
    filename: str,
    category: str,
    audience: str,
    vector_backend: str = "chroma",
) -> None:
    """Background task to vectorize an uploaded document into ChromaDB and update DB status."""
    logger.info("Starting background indexing for document '%s' (ID: %s)", filename, document_id)
    await _update_document_status(document_id=document_id, status_value="vectorizing")

    try:
        chunk_count = await anyio.to_thread.run_sync(
            _index_sync,
            file_path,
            document_id,
            filename,
            category,
            audience,
            vector_backend,
        )
        await _update_document_status(
            document_id=document_id,
            status_value="indexed",
            chunk_count=chunk_count,
        )
        logger.info(
            "Successfully indexed document '%s' (ID: %s, chunks=%d)",
            filename,
            document_id,
            chunk_count,
        )
    except Exception as exc:
        logger.exception("Background indexing failed for document '%s' (ID: %s): %s", filename, document_id, exc)
        await _update_document_status(document_id=document_id, status_value="failed")

