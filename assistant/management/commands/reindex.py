from django.core.management.base import BaseCommand

from assistant import services


class Command(BaseCommand):
    help = "Re-embed every stored passage (run after changing EMBEDDING_BACKEND / EMBEDDING_MODEL)"

    def handle(self, *args, **opts):
        self.stdout.write(f"re-embedded {services.reindex_all()} passages")
