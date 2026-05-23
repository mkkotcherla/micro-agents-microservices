"""Dead Letter Queue consumer: logs, stores, alerts, and re-queues failed tasks."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any

import httpx
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from sqlalchemy import Column, Integer, String, Text, BigInteger
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

__all__ = ["start_dlq_handler"]

logger = logging.getLogger(__name__)

_TOPIC_DLQ = "agent.tasks.dlq"
_GROUP_ID = "dlq-handler"
_MAX_AUTO_RETRY = 2
_RETRY_DELAY_SECONDS = 3600


class _Base(DeclarativeBase):
    pass


class DLQItem(_Base):
    """Persisted DLQ event for audit and manual replay."""

    __tablename__ = "dlq_items"

    id: Any = Column(BigInteger, primary_key=True, autoincrement=True)
    topic: Any = Column(String(128))
    payload: Any = Column(Text)
    error: Any = Column(Text)
    retry_count: Any = Column(Integer, default=0)
    created_at: Any = Column(BigInteger)  # Unix timestamp ms


async def start_dlq_handler(session_factory: async_sessionmaker, producer: AIOKafkaProducer) -> None:
    """Start the DLQ consumer loop. Runs until cancelled."""
    brokers = os.getenv("KAFKA_BROKERS", "localhost:9092")
    consumer = AIOKafkaConsumer(
        _TOPIC_DLQ,
        bootstrap_servers=brokers,
        group_id=_GROUP_ID,
        auto_offset_reset="earliest",
        enable_auto_commit=True,
    )
    await consumer.start()
    logger.info("DLQ handler started")

    try:
        async for msg in consumer:
            await _handle_dlq_message(msg, session_factory, producer)
    finally:
        await consumer.stop()


async def _handle_dlq_message(
    msg: Any,
    session_factory: async_sessionmaker,
    producer: AIOKafkaProducer,
) -> None:
    import time

    try:
        data = json.loads(msg.value.decode("utf-8"))
    except Exception:
        data = {"raw": msg.value.decode("utf-8", errors="replace")}

    error = data.get("_error", data.get("error", "unknown"))
    retry_count = int(data.get("_retry_count", data.get("retry_count", 0)))

    logger.error(
        "DLQ event: topic=%s error=%s retry_count=%d payload=%s",
        msg.topic, error, retry_count, json.dumps(data)[:500],
    )

    async with session_factory() as session:
        item = DLQItem(
            topic=msg.topic,
            payload=json.dumps(data),
            error=str(error),
            retry_count=retry_count,
            created_at=int(time.time() * 1000),
        )
        session.add(item)
        await session.commit()

    slack_url = os.getenv("SLACK_WEBHOOK_URL", "")
    if slack_url:
        await _send_slack_alert(slack_url, error, retry_count, data)

    if retry_count < _MAX_AUTO_RETRY:
        await asyncio.sleep(_RETRY_DELAY_SECONDS)
        retry_payload = {**data, "_retry_count": retry_count + 1}
        original_topic = data.get("_original_topic", "agent.tasks.dlq")
        await producer.send(
            original_topic,
            value=json.dumps(retry_payload).encode("utf-8"),
        )
        logger.info("Re-queued DLQ event to %s (retry %d)", original_topic, retry_count + 1)


async def _send_slack_alert(
    webhook_url: str, error: str, retry_count: int, data: dict[str, Any]
) -> None:
    payload = {
        "text": f":warning: *DLQ Alert*\n*Error:* {error}\n*Retry count:* {retry_count}\n*Payload:* ```{json.dumps(data)[:400]}```"
    }
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(webhook_url, json=payload)
    except Exception as exc:
        logger.warning("Slack alert failed: %s", exc)
