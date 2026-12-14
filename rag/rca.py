"""Retrieve runbooks and ask Gemini for a context-grounded root-cause analysis."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from rag.index import COLLECTION_NAME, EMBEDDING_MODEL, PROJECT_DIR


SYSTEM_PROMPT = """You are a database support engineer. Answer only from the provided runbook context.
Do not use outside knowledge. If the context does not support a conclusion, set both root_cause and
suggested_fix to exactly \"insufficient information\". Return JSON only with root_cause and suggested_fix."""


@dataclass(frozen=True)
class RunbookChunk:
    text: str
    source: str


def retrieve_runbooks(error_text: str, limit: int = 3) -> list[RunbookChunk]:
    """Find the most similar local runbook chunks without sending runbooks anywhere."""
    from chromadb import PersistentClient
    from sentence_transformers import SentenceTransformer

    chroma_path = Path(os.environ.get("CHROMA_PATH", PROJECT_DIR / "chroma_db"))
    client = PersistentClient(path=str(chroma_path))
    collection = client.get_collection(COLLECTION_NAME)
    model = SentenceTransformer(EMBEDDING_MODEL)
    query_embedding = model.encode([error_text], normalize_embeddings=True).tolist()
    result = collection.query(query_embeddings=query_embedding, n_results=limit, include=["documents", "metadatas"])

    documents = result.get("documents", [[]])[0]
    metadata = result.get("metadatas", [[]])[0]
    return [RunbookChunk(text=document, source=item["source"]) for document, item in zip(documents, metadata)]


def build_prompt(error_group: dict[str, object], chunks: list[RunbookChunk]) -> str:
    context = "\n\n".join(f"Source: {chunk.source}\n{chunk.text}" for chunk in chunks)
    return (
        "Error group:\n"
        f"Category: {error_group['category']}\n"
        f"Signature: {error_group['signature']}\n"
        f"Count: {error_group['count']}\n\n"
        f"Runbook context:\n{context}"
    )


def get_gemini_client():
    """Create the Gemini client only when an analysis is requested."""
    from google import genai

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY must be set in .env or the environment.")
    return genai.Client(api_key=api_key)


def analyze_error_group(
    error_group: dict[str, object],
    retrieve: Callable[[str, int], list[RunbookChunk]] = retrieve_runbooks,
    client: object | None = None,
) -> dict[str, object]:
    """Return a small, source-labelled analysis that is constrained to retrieved runbooks."""
    error_text = f"{error_group['category']}: {error_group['signature']}"
    chunks = retrieve(error_text, 3)
    sources = list(dict.fromkeys(chunk.source for chunk in chunks))
    if not chunks:
        return {
            "root_cause": "insufficient information",
            "suggested_fix": "insufficient information",
            "sources": [],
        }

    gemini_client = client or get_gemini_client()
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    response = gemini_client.models.generate_content(
        model=model,
        contents=build_prompt(error_group, chunks),
        config={"system_instruction": SYSTEM_PROMPT, "response_mime_type": "application/json"},
    )
    try:
        answer = json.loads(response.text)
        root_cause = str(answer["root_cause"])
        suggested_fix = str(answer["suggested_fix"])
    except (AttributeError, KeyError, TypeError, json.JSONDecodeError) as error:
        raise ValueError("Gemini returned invalid JSON.") from error

    return {"root_cause": root_cause, "suggested_fix": suggested_fix, "sources": sources}
