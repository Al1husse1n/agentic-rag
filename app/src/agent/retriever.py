from dotenv import load_dotenv         
import os
import time
from langchain_google_genai import GoogleGenerativeAIEmbeddings    
from langchain_community.document_loaders import PyPDFLoader           
from langchain_text_splitters import RecursiveCharacterTextSplitter     
from langchain_chroma import Chroma                     
from langchain_core.tools import tool
import cohere
from langchain_core.documents import Document
from pathlib import Path
import pypdf
from src.core.config import settings
load_dotenv()


if not os.getenv("GOOGLE_API_KEY"):
    raise ValueError("CRITICAL: GOOGLE_API_KEY is missing from environment variables.")
if not os.getenv("COHERE_API_KEY"):
    raise ValueError("CRITICAL: COHERE_API_KEY is missing from environment variables.")

embeddings = GoogleGenerativeAIEmbeddings(
    model="gemini-embedding-001",
)

try:
    chroma_start = time.time()
    vector_store = Chroma(
        persist_directory=settings.CHROMA_PERSIST_DIR,
        collection_name=settings.CHROMA_COLLECTION_NAME,
        embedding_function=embeddings
    )
    print(">>> Loaded existing ChromaDB successfully")
    print(f"[Timing] ChromaDB loading took {time.time() - chroma_start:.4f}s")

except Exception as e:
    print(f"Error loading Chroma DB: {e}")
    raise

retriever = vector_store.as_retriever(
    search_type="similarity",
    search_kwargs={"k":10}
)


def retrieve_documents(
    query: str,
    category: str | None = None,
    k: int = 10,
) -> list[Document]:
    """Retrieve candidate chunks from ChromaDB, optionally filtered by document category."""
    if category:
        return vector_store.similarity_search(query, k=k, filter={"category": category})
    return retriever.invoke(query)

#reranker
co = cohere.ClientV2(
    api_key=os.getenv("COHERE_API_KEY")
)


def reranker_function(query: str, documents: list[Document]) -> list[Document]:
    start = time.time()
    try:
        doc_texts = [doc.page_content for doc in documents]

        results = co.rerank(
            model="rerank-v4.0-fast",
            query=query,
            documents=doc_texts,
            top_n=3
        )

        reranked = [documents[result.index] for result in results.results]
        print(f"[Timing] reranker_function took {time.time() - start:.4f}s")
        return reranked
    
    except Exception as e:
        print(f"[Error Boundary] Cohere reranking failed: {str(e)}. Falling back to standard retrieval order.")
        # Fallback: Return the top documents as-is so the graph can continue uninterrupted
        return documents[:3]