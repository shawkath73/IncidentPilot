"""Retrieval: embeddings, vector stores (memory or Postgres pgvector) and a keyword baseline."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

from .config import Settings
from .knowledge import DOCS, Doc
from .retry import call_with_retries

TOKEN = re.compile(r"[a-z0-9]+")
STOP = {"the", "a", "an", "of", "to", "in", "and", "or", "is", "are", "for", "on", "we", "it", "can",
        "that", "this", "with", "by", "from", "our", "be", "as", "at", "how", "do", "not", "no"}


def tokens(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm else vec


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))  # vectors are L2-normalized


class Embedder(Protocol):
    model: str
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashEmbedder:
    """Offline lexical embedder (hashed bag of words). NOT semantic: it only matches shared words.

    It exists so the app and tests run without an API key. Use GeminiEmbedder for real semantic search.
    """

    model = "hash-lexical-v1"

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            for tok in tokens(text):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                vec[h % self.dim] += 1.0 if (h >> 64) % 2 == 0 else -1.0
            out.append(_normalize(vec))
        return out


class GeminiEmbedder:
    def __init__(self, api_key: str, model: str, dim: int) -> None:
        self.model, self.dim, self._key, self._client = model, dim, api_key, None

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self._client is None:
            from google import genai  # lazy: only needed when a key is configured

            self._client = genai.Client(api_key=self._key)
        from google.genai import types

        vectors: list[list[float]] = []
        for i in range(0, len(texts), 50):
            batch = texts[i:i + 50]
            resp = call_with_retries(lambda batch=batch: self._client.models.embed_content(
                model=self.model, contents=batch,
                config=types.EmbedContentConfig(output_dimensionality=self.dim)))
            vectors += [_normalize(list(e.values)) for e in resp.embeddings]
        return vectors


class MemoryStore:
    def __init__(self) -> None:
        self._rows: list[tuple[Doc, list[float]]] = []

    def count(self) -> int:
        return len(self._rows)

    def add(self, docs: list[Doc], vectors: list[list[float]], model: str) -> None:
        self._rows = list(zip(docs, vectors, strict=True))

    def search(self, vector: list[float], k: int, model: str) -> list[tuple[Doc, float]]:
        scored = [(doc, cosine(vector, vec)) for doc, vec in self._rows]
        return sorted(scored, key=lambda item: item[1], reverse=True)[:k]


class PgVectorStore:
    """Postgres + pgvector (for example a free Neon database)."""

    def __init__(self, dsn: str, dim: int) -> None:
        import psycopg  # lazy: only needed in pgvector mode

        self.table = f"runbook_docs_{dim}"
        self.conn = psycopg.connect(dsn, autocommit=True)
        self.conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        self.conn.execute(
            f"CREATE TABLE IF NOT EXISTS {self.table} (id text PRIMARY KEY, title text, body text, "
            f"model text, embedding vector({dim}))")

    @staticmethod
    def _literal(vec: list[float]) -> str:
        return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"

    def count(self) -> int:
        return self.conn.execute(f"SELECT count(*) FROM {self.table}").fetchone()[0]

    def add(self, docs: list[Doc], vectors: list[list[float]], model: str) -> None:
        for doc, vec in zip(docs, vectors, strict=True):
            self.conn.execute(
                f"INSERT INTO {self.table} (id, title, body, model, embedding) "
                "VALUES (%s,%s,%s,%s,%s::vector) "
                "ON CONFLICT (id) DO UPDATE SET title=EXCLUDED.title, body=EXCLUDED.body, "
                "model=EXCLUDED.model, embedding=EXCLUDED.embedding",
                (doc.id, doc.title, doc.body, model, self._literal(vec)))

    def search(self, vector: list[float], k: int, model: str) -> list[tuple[Doc, float]]:
        lit = self._literal(vector)
        rows = self.conn.execute(
            f"SELECT id, title, body, 1 - (embedding <=> %s::vector) FROM {self.table} "
            "WHERE model = %s ORDER BY embedding <=> %s::vector LIMIT %s", (lit, model, lit, k)).fetchall()
        return [(Doc(r[0], r[1], r[2]), float(r[3])) for r in rows]


class KnowledgeBase:
    def __init__(self, docs: list[Doc], embedder: Embedder, store) -> None:
        self.docs, self.embedder, self.store = docs, embedder, store

    def build(self) -> None:
        """Embed and index the documents (skipped when the store is already populated)."""
        if self.store.count() == len(self.docs):
            return
        texts = [f"{d.title}. {d.body}" for d in self.docs]
        self.store.add(self.docs, self.embedder.embed(texts), self.embedder.model)

    def search(self, query: str, k: int = 4) -> list[dict]:
        vector = self.embedder.embed([query])[0]
        hits = self.store.search(vector, k, self.embedder.model)
        return [{"id": d.id, "title": d.title, "body": d.body, "score": round(s, 4)} for d, s in hits]


def keyword_search(docs: list[Doc], query: str, k: int = 4) -> list[Doc]:
    """Baseline: rank by how many distinct query words appear in a document."""
    q = set(tokens(query))
    scored = [(len(q & set(tokens(f"{d.title} {d.body}"))), d) for d in docs]
    return [d for score, d in sorted(scored, key=lambda x: x[0], reverse=True)[:k] if score > 0]


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedder_mode == "gemini":
        return GeminiEmbedder(settings.gemini_api_key, settings.embedding_model, settings.embed_dim)
    return HashEmbedder()


def build_knowledge_base(settings: Settings, embedder: Embedder | None = None) -> KnowledgeBase:
    embedder = embedder or build_embedder(settings)
    store = (PgVectorStore(settings.database_url, embedder.dim)
             if settings.store_mode == "pgvector" else MemoryStore())
    kb = KnowledgeBase(DOCS, embedder, store)
    kb.build()
    return kb
