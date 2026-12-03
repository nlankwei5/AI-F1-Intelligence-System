import asyncio

from django.core.management.base import BaseCommand

from engine.bus import KafkaBus
from engine.processor import Processor
from engine.runner import Runner
from engine.startup import retry, wait_for_db


class Command(BaseCommand):
    help = "Stream queued sessions onto Kafka in (scaled) real time."

    def handle(self, *args, **options):
        async def main():
            await wait_for_db()
            bus = KafkaBus()
            await retry("Kafka", lambda: bus.start(topics=Processor().topics()))
            self.stdout.write(self.style.SUCCESS("Runner ready - waiting for sessions"))
            try:
                await Runner(bus).run_forever()
            finally:
                await bus.stop()

        asyncio.run(main())
