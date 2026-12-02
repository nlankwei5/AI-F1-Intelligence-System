import asyncio

from django.core.management.base import BaseCommand

from engine.bus import KafkaBus, MemoryBus
from engine.processor import Processor
from engine.runner import Runner


class Command(BaseCommand):
    help = "Run runner + processor in one process (dev convenience). --memory skips Kafka entirely."

    def add_arguments(self, parser):
        parser.add_argument("--memory", action="store_true", help="Use an in-process queue instead of Kafka")

    def handle(self, *args, memory=False, **options):
        async def main():
            processor = Processor()
            if memory:
                bus = MemoryBus()
                producer_bus = consumer_bus = bus
            else:
                producer_bus, consumer_bus = KafkaBus(), KafkaBus()
                await producer_bus.start(topics=processor.topics())
            self.stdout.write(self.style.SUCCESS(f"Pipeline running ({'memory' if memory else 'kafka'} bus)"))
            try:
                await asyncio.gather(Runner(producer_bus).run_forever(), processor.consume(consumer_bus))
            finally:
                await producer_bus.stop()
                if consumer_bus is not producer_bus:
                    await consumer_bus.stop()

        asyncio.run(main())
