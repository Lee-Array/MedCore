from __future__ import annotations

import httpx

from medcore.config import Settings


class EmbeddingProvider:
    """OpenAI-compatible dense embedding client (supports BGE-M3 / Qwen3-Embedding / Ollama / SiliconFlow)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def enabled(self) -> bool:
        return self._settings.has_embedding

    async def embed_texts(self, texts: list[str], batch_size: int = 32) -> list[list[float]] | None:
        if not self.enabled or not texts:
            return None

        url = f"{self._settings.embedding_base_url.rstrip('/')}/embeddings"
        headers = {
            "Authorization": f"Bearer {self._settings.embedding_api_key}",
            "Content-Type": "application/json",
        }

        vectors: list[list[float]] = []
        async with httpx.AsyncClient(timeout=45.0) as client:
            for start in range(0, len(texts), batch_size):
                batch = texts[start : start + batch_size]
                resp = await client.post(
                    url,
                    headers=headers,
                    json={
                        "model": self._settings.embedding_model,
                        "input": batch,
                    },
                )
                resp.raise_for_status()
                data = resp.json()["data"]
                # Preserve exact input ordering
                data_sorted = sorted(data, key=lambda item: item["index"])
                vectors.extend([item["embedding"] for item in data_sorted])
        return vectors

    async def embed_query(self, query: str) -> list[float] | None:
        res = await self.embed_texts([query])
        return res[0] if res else None


class CrossEncoderRerankProvider:
    """Cohere / Jina / SiliconFlow compatible /rerank client."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def enabled(self) -> bool:
        return self._settings.has_rerank

    async def rerank(self, query: str, documents: list[str], top_n: int | None = None) -> list[float] | None:
        """Return relevance scores aligned 1:1 with `documents`."""
        if not self.enabled or not documents:
            return None

        url = f"{self._settings.rerank_base_url.rstrip('/')}/rerank"
        headers = {
            "Authorization": f"Bearer {self._settings.rerank_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._settings.rerank_model,
            "query": query,
            "documents": documents,
            "top_n": top_n or len(documents),
            "return_documents": False,
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            results = resp.json().get("results", [])

        scores = [0.0] * len(documents)
        for item in results:
            idx = int(item["index"])
            if 0 <= idx < len(scores):
                scores[idx] = float(item.get("relevance_score", 0.0))
        return scores
