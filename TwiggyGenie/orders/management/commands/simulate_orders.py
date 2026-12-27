import time

from django.core.management.base import BaseCommand

from orders.services import advance_order_statuses


class Command(BaseCommand):
    help = 'Advance active orders through simulated lifecycle statuses.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--once',
            action='store_true',
            help='Run one simulation pass and exit.',
        )
        parser.add_argument(
            '--interval',
            type=int,
            default=3,
            help='Polling interval in seconds when running continuously (default: 3).',
        )

    def handle(self, *args, **options):
        once = options['once']
        interval = max(1, int(options['interval']))

        while True:
            count = advance_order_statuses()
            self.stdout.write(f'Simulator tick complete — {count} status transition(s) applied.')
            if once:
                return
            time.sleep(interval)
