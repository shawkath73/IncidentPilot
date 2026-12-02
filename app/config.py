"""Runtime settings, read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    embedding_model: str = "gemini-embedding-001"
    embed_dim: int = 768
    database_url: str = ""
    planner: str = "auto"  # auto | rules | gemini
    embedder: str = "auto"  # auto | hash | gemini
    store: str = "auto"  # auto | memory | pgvector

    @classmethod
    def from_env(cls) -> Settings:
        env = os.getenv
        return cls(
            gemini_api_key=env("GEMINI_API_KEY", "").strip(),
            gemini_model=env("GEMINI_MODEL", cls.gemini_model),
            embedding_model=env("GEMINI_EMBEDDING_MODEL", cls.embedding_model),
            embed_dim=int(env("EMBED_DIM", str(cls.embed_dim))),
            database_url=env("DATABASE_URL", "").strip(),
            planner=env("PLANNER", "auto").lower(),
            embedder=env("EMBEDDER", "auto").lower(),
            store=env("STORE", "auto").lower(),
        )

    @property
    def planner_mode(self) -> str:
        if self.planner in {"rules", "gemini"}:
            return self.planner
        return "gemini" if self.gemini_api_key else "rules"

    @property
    def embedder_mode(self) -> str:
        if self.embedder in {"hash", "gemini"}:
            return self.embedder
        return "gemini" if self.gemini_api_key else "hash"

    @property
    def store_mode(self) -> str:
        if self.store in {"memory", "pgvector"}:
            return self.store
        return "pgvector" if self.database_url else "memory"
