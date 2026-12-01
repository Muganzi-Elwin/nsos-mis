from django.core.management.base import BaseCommand
from mis.demo_data import clean_supplier_labels


class Command(BaseCommand):
    help = 'Remove known case-study supplier labels without changing IDs or history.'

    def handle(self, *args, **options):
        count = clean_supplier_labels()
        self.stdout.write(f'Updated {count} supplier records; relationships preserved.')
