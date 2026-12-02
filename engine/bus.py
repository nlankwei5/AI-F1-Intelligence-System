"""
Message transport between the session runner (producer) and the processor
(consumer). Kafka in normal runs; an in-memory queue for tests and for running
both halves in one process without a broker.

Messages are keyed by session id so every session's stream stays ordered within
one partition.
"""

from __future__ import annotations

import asyncio
import json
import logging

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder

log = logging.getLogger(__name__)


def _dumps(value) -> bytes:
    return json.dumps(value, cls=DjangoJSONEncoder).encode()


class MemoryBus:
    def __init__(self):
        self.queue: asyncio.Queue = asyncio.Queue()

    async def start(self, topics=()):
        pass

    async def stop(self):
        pass

    async def publish(self, topic: str, key: str, value: dict):
        # Round-trip through JSON so both transports behave identically.
        await self.queue.put((topic, key, json.loads(_dumps(value))))

    async def messages(self, topics=None):
        while True:
            yield await self.queue.get()


class KafkaBus:
    def __init__(self, bootstrap=None, group_id="pitwall-processor"):
        self.bootstrap = bootstrap or settings.KAFKA_BOOTSTRAP_SERVERS
        self.group_id = group_id
        self.producer = None
        self.consumer = None

    async def ensure_topics(self, topics):
        from aiokafka.admin import AIOKafkaAdminClient, NewTopic
        from aiokafka.errors import TopicAlreadyExistsError

        admin = AIOKafkaAdminClient(bootstrap_servers=self.bootstrap)
        await admin.start()
        try:
            existing = set(await admin.list_topics())
            missing = [NewTopic(t, num_partitions=3, replication_factor=1) for t in topics if t not in existing]
            if missing:
                try:
                    await admin.create_topics(missing)
                    log.info("Created topics: %s", [t.name for t in missing])
                except TopicAlreadyExistsError:
                    pass
        finally:
            await admin.close()

    async def start(self, topics=()):
        from aiokafka import AIOKafkaProducer

        if topics:
            await self.ensure_topics(topics)
        self.producer = AIOKafkaProducer(
            bootstrap_servers=self.bootstrap,
            key_serializer=lambda k: k.encode(),
            value_serializer=_dumps,
            linger_ms=5,
        )
        await self.producer.start()

    async def stop(self):
        if self.producer:
            await self.producer.stop()
        if self.consumer:
            await self.consumer.stop()

    async def publish(self, topic: str, key: str, value: dict):
        await self.producer.send(topic, value, key=key)

    async def messages(self, topics):
        from aiokafka import AIOKafkaConsumer

        self.consumer = AIOKafkaConsumer(
            *topics,
            bootstrap_servers=self.bootstrap,
            group_id=self.group_id,
            key_deserializer=lambda k: k.decode() if k else None,
            value_deserializer=lambda v: json.loads(v),
            auto_offset_reset="latest",
            enable_auto_commit=True,
        )
        await self.consumer.start()
        async for msg in self.consumer:
            yield msg.topic, msg.key, msg.value
