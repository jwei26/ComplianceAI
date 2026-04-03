from __future__ import annotations

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    openai_api_key: str = ""
    policies_dir: str = "./policy_store"
    uploads_dir: str = "./uploads"
    chroma_persist_dir: str = "./chroma_data"
    db_path: str = "./readily.db"
    embedding_model: str = "text-embedding-3-small"
    llm_model: str = "gpt-4o"
    filter_model: str = "gpt-4o-mini"
    retrieval_top_k: int = 10
    max_concurrent_llm: int = 5
    agent_max_rounds: int = 5

    class Config:
        env_file = ".env"


settings = Settings()
