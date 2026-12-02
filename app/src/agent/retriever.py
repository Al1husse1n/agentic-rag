from __future__ import annotations

import os
import re
import time

import cohere
from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_postgres import PGVector

from src.core.config import settings

load_dotenv()


if not os.getenv("GOOGLE_API_KEY"):
    raise ValueError("CRITICAL: GOOGLE_API_KEY is missing from environment variables.")
if not os.getenv("COHERE_API_KEY"):
    raise ValueError("CRITICAL: COHERE_API_KEY is missing from environment variables.")


def get_pgvector_connection_uri() -> str:
    """Convert asyncpg DATABASE_URL into a psycopg v3 SQLAlchemy URI."""
    uri = settings.DATABASE_URL
    if uri.startswith("postgresql+asyncpg://"):
        uri = uri.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)
    elif uri.startswith("postgresql://"):
        uri = uri.replace("postgresql://", "postgresql+psycopg://", 1)
    return re.sub(r"([?&])ssl=([^&]+)", r"\1sslmode=\2", uri)


embeddings = GoogleGenerativeAIEmbeddings(
    model="gemini-embedding-001",
)

try:
    pg_start = time.time()
    vector_store = PGVector(
        embeddings=embeddings,
        collection_name=settings.VECTOR_COLLECTION_NAME,
        connection=get_pgvector_connection_uri(),
        use_jsonb=True,
        create_extension=True,
        engine_args={"pool_pre_ping": True},
    )
    print(">>> Connected to Neon pgvector successfully")
    print(f"[Timing] pgvector loading took {time.time() - pg_start:.4f}s")

except Exception as e:
    print(f"Error loading Neon pgvector: {e}")
    raise

retriever = vector_store.as_retriever(
    search_type="similarity",
    search_kwargs={"k": 10},
)


def retrieve_documents(
    query: str,
    category: str | None = None,
    k: int = 10,
) -> list[Document]:
    """Retrieve candidate chunks from pgvector, optionally filtered by document category."""
    if category:
        return vector_store.similarity_search(query, k=k, filter={"category": category})
    return retriever.invoke(query)


co = cohere.ClientV2(
    api_key=os.getenv("COHERE_API_KEY"),
)


def reranker_function(query: str, documents: list[Document]) -> list[Document]:
    start = time.time()
    try:
        doc_texts = [doc.page_content for doc in documents]

        results = co.rerank(
            model="rerank-v4.0-fast",
            query=query,
            documents=doc_texts,
            top_n=3,
        )

        reranked = [documents[result.index] for result in results.results]
        print(f"[Timing] reranker_function took {time.time() - start:.4f}s")
        return reranked

    except Exception as e:
        print(f"[Error Boundary] Cohere reranking failed: {str(e)}. Falling back to standard retrieval order.")
        return documents[:3]
