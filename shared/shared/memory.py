"""Hybrid memory: Redis short-term context + Qdrant semantic long-term store."""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

import redis.asyncio as aioredis
from openai import AsyncOpenAI
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Distance,
    PointStruct,
    VectorParams,
)

__all__ = ["ContextManager"]

logger = logging.getLogger(__name__)

_REDIS_TTL = 86400  # 24 hours
_MAX_REDIS_MESSAGES = 200
_COMPRESS_THRESHOLD = 30
_KEEP_LAST_TURNS = 12
_EMBED_MODEL = "text-embedding-3-small"
_EMBED_DIM = 1536
_SUMMARY_COLLECTION = "agent_memory"


class ContextManager:
    """Manages per-session message history backed by Redis (short-term) and Qdrant (semantic)."""

    def __init__(self, agent_id: str, max_tokens: int = 4096) -> None:
        self.agent_id = agent_id
        self.max_tokens = max_tokens
        self._redis: aioredis.Redis | None = None
        self._qdrant: AsyncQdrantClient | None = None
        self._openai = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    async def _get_redis(self) -> aioredis.Redis:
        if self._redis is None:
            self._redis = aioredis.from_url(
                os.getenv("REDIS_URL", "redis://localhost:6379"),
                decode_responses=True,
            )
        return self._redis

    async def _get_qdrant(self) -> AsyncQdrantClient:
        if self._qdrant is None:
            self._qdrant = AsyncQdrantClient(
                url=os.getenv("QDRANT_URL", "http://localhost:6333")
            )
            await self._ensure_collection()
        return self._qdrant

    async def _ensure_collection(self) -> None:
        qdrant = self._qdrant
        assert qdrant is not None
        collections = await qdrant.get_collections()
        names = {c.name for c in collections.collections}
        if _SUMMARY_COLLECTION not in names:
            await qdrant.create_collection(
                collection_name=_SUMMARY_COLLECTION,
                vectors_config=VectorParams(size=_EMBED_DIM, distance=Distance.COSINE),
            )

    async def load(self, session_id: str) -> list[dict[str, Any]]:
        """Load context from Redis, enriched with semantically relevant summaries from Qdrant."""
        redis = await self._get_redis()
        key = f"session:{self.agent_id}:{session_id}"
        raw = await redis.get(key)

        messages: list[dict[str, Any]] = json.loads(raw) if raw else []

        if len(messages) > _COMPRESS_THRESHOLD:
            messages = await self._compress(messages)

        try:
            qdrant = await self._get_qdrant()
            if messages:
                query_text = " ".join(
                    m.get("content", "") for m in messages[-4:] if isinstance(m.get("content"), str)
                )
                if query_text.strip():
                    embed_resp = await self._openai.embeddings.create(
                        model=_EMBED_MODEL, input=query_text[:2048]
                    )
                    vector = embed_resp.data[0].embedding
                    hits = await qdrant.search(
                        collection_name=_SUMMARY_COLLECTION,
                        query_vector=vector,
                        limit=3,
                        query_filter=None,
                    )
                    for hit in hits:
                        if hit.score > 0.75:
                            summary_text = hit.payload.get("summary", "") if hit.payload else ""
                            if summary_text:
                                messages.insert(
                                    0,
                                    {
                                        "role": "system",
                                        "content": f"[Long-term memory] {summary_text}",
                                    },
                                )
        except Exception as exc:
            logger.warning("Qdrant semantic load failed (non-fatal): %s", exc)

        return messages

    async def save(self, session_id: str, messages: list[dict[str, Any]]) -> None:
        """Persist messages to Redis; offload summaries to Qdrant when session grows long."""
        redis = await self._get_redis()
        key = f"session:{self.agent_id}:{session_id}"

        trimmed = messages[-_MAX_REDIS_MESSAGES:]
        await redis.set(key, json.dumps(trimmed), ex=_REDIS_TTL)

        if len(messages) > _COMPRESS_THRESHOLD:
            await self._offload_to_qdrant(session_id, messages)

    async def _compress(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Retain system messages and the most recent turns."""
        system_messages = [m for m in messages if m.get("role") == "system"]
        non_system = [m for m in messages if m.get("role") != "system"]
        recent = non_system[-(_KEEP_LAST_TURNS * 2):]
        return system_messages + recent

    async def _offload_to_qdrant(
        self, session_id: str, messages: list[dict[str, Any]]
    ) -> None:
        try:
            summary = await self._summarize(messages)
            qdrant = await self._get_qdrant()
            embed_resp = await self._openai.embeddings.create(
                model=_EMBED_MODEL, input=summary[:2048]
            )
            vector = embed_resp.data[0].embedding
            point_id = abs(hash(f"{session_id}:{time.time()}")) % (2**63)
            await qdrant.upsert(
                collection_name=_SUMMARY_COLLECTION,
                points=[
                    PointStruct(
                        id=point_id,
                        vector=vector,
                        payload={
                            "agent_id": self.agent_id,
                            "session_id": session_id,
                            "summary": summary,
                            "timestamp": int(time.time()),
                        },
                    )
                ],
            )
        except Exception as exc:
            logger.warning("Qdrant offload failed (non-fatal): %s", exc)

    async def _summarize(self, messages: list[dict[str, Any]]) -> str:
        """Produce a 3-sentence summary of the conversation so far."""
        text_pairs = []
        for m in messages[-20:]:
            role = m.get("role", "")
            content = m.get("content", "")
            if isinstance(content, str) and role in ("user", "assistant"):
                text_pairs.append(f"{role}: {content[:300]}")

        conversation_excerpt = "\n".join(text_pairs)
        response = await self._openai.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": "Summarise the following conversation in exactly 3 sentences.",
                },
                {"role": "user", "content": conversation_excerpt},
            ],
            max_tokens=200,
        )
        return response.choices[0].message.content or ""
