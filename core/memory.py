"""
Memory & Knowledge Base (RAG) Module
Indexes books, documents, and technical manuals into ChromaDB.
"""

import os
from pathlib import Path
from typing import List, Dict, Any
import chromadb
from chromadb.config import Settings
import pypdf
import ollama

from config import CHROMA_DIR, BOOKS_DIR, EMBED_MODEL, CHUNK_SIZE, CHUNK_OVERLAP, TOP_K_RESULTS, MAX_RAG_DISTANCE


class JarvisMemory:
    def __init__(self, persist_dir: Path = CHROMA_DIR):
        persist_dir.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(persist_dir))
        self.collection = self.client.get_or_create_collection(name="jarvis_knowledge")

    def _get_embedding(self, text: str) -> List[float]:
        """Generate vector embedding using Ollama nomic-embed-text."""
        response = ollama.embeddings(model=EMBED_MODEL, prompt=text)
        return response["embedding"]

    def extract_text_from_pdf(self, pdf_path: Path) -> List[Dict[str, Any]]:
        """Extract text page by page from a PDF file."""
        pages_content = []
        reader = pypdf.PdfReader(str(pdf_path))
        for page_idx, page in enumerate(reader.pages):
            text = page.extract_text()
            if text and text.strip():
                pages_content.append({"page": page_idx + 1, "text": text.strip()})
        return pages_content

    def chunk_text(self, text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> List[str]:
        """Split text into overlapping windows."""
        chunks = []
        step = max(1, chunk_size - overlap)
        start = 0
        while start < len(text):
            end = start + chunk_size
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)
            start += step
        return chunks

    def ingest_book(self, file_path: Path) -> int:
        """Process a book (PDF or text) and store it in ChromaDB."""
        filename = file_path.name
        print(f"[*] Ingesting book: {filename}...")

        if file_path.suffix.lower() == ".pdf":
            pages = self.extract_text_from_pdf(file_path)
            all_chunks = []
            for p in pages:
                sub_chunks = self.chunk_text(p["text"])
                for idx, sc in enumerate(sub_chunks):
                    chunk_id = f"{filename}_p{p['page']}_c{idx}"
                    all_chunks.append({
                        "id": chunk_id,
                        "text": sc,
                        "metadata": {"source": filename, "page": p["page"]}
                    })
        else:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            sub_chunks = self.chunk_text(content)
            all_chunks = [
                {
                    "id": f"{filename}_c{idx}",
                    "text": sc,
                    "metadata": {"source": filename, "page": 1}
                }
                for idx, sc in enumerate(sub_chunks)
            ]

        # Ingest in batches into ChromaDB
        batch_size = 50
        total_ingested = 0
        for i in range(0, len(all_chunks), batch_size):
            batch = all_chunks[i:i + batch_size]
            ids = [item["id"] for item in batch]
            documents = [item["text"] for item in batch]
            metadatas = [item["metadata"] for item in batch]
            embeddings = [self._get_embedding(doc) for doc in documents]

            self.collection.upsert(
                ids=ids,
                documents=documents,
                embeddings=embeddings,
                metadatas=metadatas
            )
            total_ingested += len(batch)
            print(f"[*] Indexed {total_ingested}/{len(all_chunks)} chunks from {filename}")

        print(f"[+] Successfully indexed {filename} ({total_ingested} chunks)")
        return total_ingested

    def ingest_directory(self, dir_path: Path = BOOKS_DIR) -> int:
        """Ingest all books, PDFs, text, and markdown files from a directory."""
        dir_path = Path(dir_path)
        if not dir_path.exists():
            return 0
        files = list(dir_path.glob("*.pdf")) + list(dir_path.glob("*.txt")) + list(dir_path.glob("*.md"))
        total = 0
        for f in files:
            total += self.ingest_book(f)
        return total

    def reset_collection(self):
        """Reset and wipe current ChromaDB collection."""
        try:
            self.client.delete_collection("jarvis_knowledge")
        except Exception:
            pass
        self.collection = self.client.get_or_create_collection(name="jarvis_knowledge")

    def query(self, user_query: str, n_results: int = TOP_K_RESULTS, max_distance: float = MAX_RAG_DISTANCE) -> List[Dict[str, Any]]:
        """Retrieve the most relevant knowledge passages for a given query, filtered by distance."""
        count = self.collection.count()
        if count == 0:
            return []

        query_embedding = self._get_embedding(user_query)
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=min(n_results, count)
        )

        relevant_docs = []
        if results and "documents" in results and results["documents"]:
            for doc, meta, distance in zip(
                results["documents"][0],
                results["metadatas"][0],
                results["distances"][0] if "distances" in results else [0] * len(results["documents"][0])
            ):
                if distance <= max_distance:
                    relevant_docs.append({
                        "content": doc,
                        "metadata": meta,
                        "distance": distance
                    })
        return relevant_docs
