import asyncio

from django.core.management.base import BaseCommand

from engine.bus import KafkaBus
from engine.processor import Processor
from engine.startup import retry, wait_for_db


class Command(BaseCommand):
    help = "Consume session streams from Kafka and run the decision loop."

    def handle(self, *args, **options):
        async def main():
            processor = Processor()
            await wait_for_db()
            bus = KafkaBus()
            await retry("Kafka", lambda: bus.ensure_topics(processor.topics()))
            self.stdout.write(self.style.SUCCESS(f"Processor consuming {processor.topics()}"))
            try:
                await processor.consume(bus)
            finally:
                await bus.stop()

        asyncio.run(main())
