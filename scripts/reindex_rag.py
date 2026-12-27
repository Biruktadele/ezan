#!/usr/bin/env python3
"""
Re-index EZAN's local RAG knowledge base (`data/books/`) into ChromaDB.

Usage:
  ./venv/bin/python scripts/reindex_rag.py                  # Upsert all books/docs
  ./venv/bin/python scripts/reindex_rag.py --reset          # Wipe & rebuild collection
  ./venv/bin/python scripts/reindex_rag.py --query "OODA"   # Test semantic retrieval
"""

import argparse
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config import BOOKS_DIR
from core.memory import JarvisMemory


def main() -> None:
    parser = argparse.ArgumentParser(description="Re-index EZAN RAG knowledge base into ChromaDB.")
    parser.add_argument("--reset", action="store_true", help="Wipe and rebuild ChromaDB collection before indexing.")
    parser.add_argument("--dir", type=str, default=str(BOOKS_DIR), help="Directory containing PDF/TXT/MD files.")
    parser.add_argument("--query", type=str, default="", help="Optional test query to run after indexing.")
    parser.add_argument("--no-ingest", action="store_true", help="Skip indexing (only run --query).")
    args = parser.parse_args()

    mem = JarvisMemory()
    if not args.no_ingest:
        if args.reset:
            print("[*] Resetting ChromaDB collection 'jarvis_knowledge'...")
            mem.reset_collection()
        total = mem.ingest_directory(Path(args.dir))
        print(f"\n[+] Total chunks indexed: {total} (from {args.dir})")

    if args.query:
        print(f"\n[*] Querying: {args.query!r}")
        hits = mem.query(args.query)
        if not hits:
            print("[-] No results returned.")
            return
        for idx, hit in enumerate(hits, 1):
            meta = hit.get("metadata") or {}
            src = meta.get("source", "?")
            dist = round(float(hit.get("distance", 0)), 2)
            snippet = str(hit.get("content", "")).replace("\n", " ")[:160]
            print(f"  {idx}. [{src} | dist={dist}] {snippet}...")


if __name__ == "__main__":
    main()
