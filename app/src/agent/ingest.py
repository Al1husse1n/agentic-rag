import time
from pathlib import Path

from dotenv import load_dotenv
from langchain_community.document_loaders import PyPDFLoader
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_postgres import PGVector
from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.agent.retriever import get_pgvector_connection_uri
from src.core.config import settings

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
pdf_path = BASE_DIR / "ethiopia_rag_practice.pdf"

print(">>> Starting document ingestion pipeline...")

try:
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF file not found at: {pdf_path}")

    print(f">>> Loading PDF from: {pdf_path}")
    pdf_loader = PyPDFLoader(str(pdf_path))
    pages = pdf_loader.load()
    print(f"Loaded {len(pages)} pages successfully.")

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=100,
    )
    pages_split = text_splitter.split_documents(pages)
    print(f"Split document into {len(pages_split)} chunks.")

    embeddings = GoogleGenerativeAIEmbeddings(
        model="gemini-embedding-001",
    )

    print(">>> Embedding chunks and writing to Neon pgvector...")
    start_time = time.time()

    PGVector.from_documents(
        documents=pages_split,
        embedding=embeddings,
        collection_name=settings.VECTOR_COLLECTION_NAME,
        connection=get_pgvector_connection_uri(),
        use_jsonb=True,
        pre_delete_collection=True,
    )

    print(f"Neon pgvector successfully indexed and persisted in {time.time() - start_time:.4f}s")

except Exception as e:
    print(f"Ingestion pipeline failed: {str(e)}")
    raise
