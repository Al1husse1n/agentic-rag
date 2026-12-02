import time

from langchain_core.documents import Document

from ..schemas import RerankedResult, RetrievedResult


def format_reranked_results(
    reranked_results: list[RerankedResult],
) -> str:
    start = time.time()
    sections = []

    for i, result in enumerate(reranked_results, start=1):
        question = result["question"]
        documents: list[Document] = result["documents"]

        section = f"Question {i}:\n{question}\n\nEvidence:\n"

        for j, doc in enumerate(documents, start=1):
            section += (
                f"[Document {j}]\n"
                f"{doc.page_content}\n"
            )

        sections.append(section)

    result_str = "\n\n".join(sections)
    print(f"[Timing] format_reranked_results took {time.time() - start:.4f}s")
    return result_str


def compress_retrieved_results(retrieved_results: list[RetrievedResult]) -> dict[str, list[str]]:
    start = time.time()
    compressed = {
        result["question"]: [doc.page_content for doc in result["documents"]]
        for result in retrieved_results
    }
    print(f"[Timing] compress_retrieved_results took {time.time() - start:.4f}s")
    return compressed


def compress_reranked_results(reranked_results: list[RerankedResult]) -> dict[str, list[str]]:
    start = time.time()
    compressed = {
        result["question"]: [doc.page_content for doc in result["documents"]]
        for result in reranked_results
    }
    print(f"[Timing] compress_reranked_results took {time.time() - start:.4f}s")
    return compressed


def classify_error_cause(exc: Exception | str, default_cause: str = "llm_error") -> str:
    """Classify an upstream API, network, or pipeline exception into an escalation cause."""
    text = str(exc).lower()
    if any(
        tok in text
        for tok in (
            "429",
            "rate limit",
            "rate_limit",
            "too many requests",
            "quota",
            "resource_exhausted",
            "tokens per minute",
        )
    ):
        return "rate_limit"
    if any(
        tok in text
        for tok in (
            "connect",
            "network",
            "timeout",
            "timed out",
            "dns",
            "ssl",
            "socket",
            "unreachable",
            "name or service",
            "apiconnectionerror",
            "remoteprotocolerror",
        )
    ):
        return "network_error"
    return default_cause

