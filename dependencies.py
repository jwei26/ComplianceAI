from __future__ import annotations

from openai import AsyncOpenAI
import chromadb

from config import settings
from database import init_db

# Initialize on import
init_db()

openai_client = AsyncOpenAI(api_key=settings.openai_api_key)

chroma_client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
collection = chroma_client.get_or_create_collection(
    name="provisions",
    metadata={"hnsw:space": "cosine"}
)
