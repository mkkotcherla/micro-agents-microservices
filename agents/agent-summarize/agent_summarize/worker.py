"""Kafka consumer for agent.tasks.summarize topic."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from opentelemetry.propagate import extract

from shared.schemas import AgentTask

__all__ = ["start_worker"]

logger = logging.getLogger(__name__)

_TOPIC_IN = "agent.tasks.summarize"
_TOPIC_RESULTS = "agent.results"
_TOPIC_DLQ = "agent.tasks.dlq"
_GROUP_ID = "agent-summarize-workers"
_MAX_RETRIES = 3


async def start_worker(runner_factory) -> None:
    """Start the Kafka consumer loop for summarize tasks."""
    brokers = os.getenv("KAFKA_BROKERS", "localhost:9092")
    consumer = AIOKafkaConsumer(
        _TOPIC_IN, bootstrap_servers=brokers, group_id=_GROUP_ID,
        value_deserializer=lambda v: json.loads(v.decode("utf-8")),
        auto_offset_reset="earliest", enable_auto_commit=True,
    )
    producer = AIOKafkaProducer(
        bootstrap_servers=brokers,
        value_serializer=lambda v: json.dumps(v).encode("utf-8"),
    )
    await consumer.start()
    await producer.start()
    logger.info("Worker started — consuming from %s", _TOPIC_IN)
    try:
        async for msg in consumer:
            await _handle_message(msg, runner_factory(), producer)
    finally:
        await consumer.stop()
        await producer.stop()


async def _handle_message(msg: Any, runner, producer: AIOKafkaProducer) -> None:
    headers = {k: v.decode("utf-8") for k, v in (msg.headers or [])}
    data = msg.value
    retry_count = int(data.get("_retry_count", 0))
    try:
        task = AgentTask(**{k: v for k, v in data.items() if not k.startswith("_")})
        result = await runner.run(task)
        await producer.send(_TOPIC_RESULTS, value=result.model_dump(mode="json"),
                            headers=[("traceparent", headers.get("traceparent", "").encode())])
    except Exception as exc:
        logger.exception("Task processing failed (retry %d): %s", retry_count, exc)
        if retry_count >= _MAX_RETRIES - 1:
            await producer.send(_TOPIC_DLQ, value={**data, "_error": str(exc), "_retry_count": retry_count + 1})
        else:
            await asyncio.sleep(2 ** retry_count)
            await producer.send(_TOPIC_IN, value={**data, "_retry_count": retry_count + 1})
