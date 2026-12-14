"""Create a persistent ChromaDB index from SupportPilot Markdown runbooks."""

from __future__ import annotations

import argparse
import os
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parents[1]
COLLECTION_NAME = "supportpilot_runbooks"
EMBEDDING_MODEL = "all-MiniLM-L6-v2"


def load_dotenv() -> None:
    """Keep CLI configuration in .env without committing secrets."""
    env_file = PROJECT_DIR / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 120) -> list[str]:
    """Use small overlapping character chunks so nearby instructions stay together."""
    cleaned = " ".join(text.split())
    if not cleaned:
        return []
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")

    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(start + chunk_size, len(cleaned))
        if end < len(cleaned):
            boundary = cleaned.rfind(" ", start, end)
            if boundary > start:
                end = boundary
        chunks.append(cleaned[start:end])
        if end == len(cleaned):
            break
        start = end - overlap
    return chunks


def index_runbooks(runbooks_dir: Path, chroma_path: Path) -> int:
    """Embed Markdown chunks once, then persist vectors locally for retrieval."""
    from chromadb import PersistentClient
    from sentence_transformers import SentenceTransformer

    files = sorted(runbooks_dir.glob("*.md"))
    if not files:
        raise FileNotFoundError(f"No Markdown runbooks found in {runbooks_dir}")

    documents: list[str] = []
    metadata: list[dict[str, str]] = []
    ids: list[str] = []
    for file_path in files:
        for number, chunk in enumerate(chunk_text(file_path.read_text(encoding="utf-8"))):
            documents.append(chunk)
            metadata.append({"source": file_path.name})
            ids.append(f"{file_path.stem}-{number}")

    model = SentenceTransformer(EMBEDDING_MODEL)
    embeddings = model.encode(documents, normalize_embeddings=True).tolist()
    client = PersistentClient(path=str(chroma_path))
    collection = client.get_or_create_collection(COLLECTION_NAME, metadata={"hnsw:space": "cosine"})
    collection.upsert(ids=ids, documents=documents, metadatas=metadata, embeddings=embeddings)
    return len(documents)


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Index SupportPilot Markdown runbooks in ChromaDB.")
    parser.add_argument("--runbooks", default=str(PROJECT_DIR / "runbooks"))
    parser.add_argument("--chroma-path", default=os.environ.get("CHROMA_PATH", str(PROJECT_DIR / "chroma_db")))
    args = parser.parse_args()
    count = index_runbooks(Path(args.runbooks), Path(args.chroma_path))
    print(f"Indexed {count} runbook chunks in {args.chroma_path}.")


if __name__ == "__main__":
    main()
