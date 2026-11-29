import csv
import os

from django.core.files import File
from django.core.management.base import BaseCommand

from assistant import services
from assistant.models import Machine, Manual, User

DEMO_USERS = [("admin", "admin", "Admin@123"), ("engineer", "engineer", "Engineer@123"),
              ("engineer2", "engineer", "Engineer@123"), ("supervisor", "supervisor", "Supervisor@123")]


class Command(BaseCommand):
    help = "Create demo users and ingest the 3 supplied manuals using machine_manual_index.csv"

    def add_arguments(self, parser):
        parser.add_argument("--dir", default="sample_manuals")

    def handle(self, *args, **opts):
        for name, role, pw in DEMO_USERS:
            u, created = User.objects.get_or_create(username=name, defaults={"role": role})
            if created or u.role != role:
                u.role = role
            u.set_password(pw)
            u.is_staff = role == "admin"
            u.save()
        admin = User.objects.get(username="admin")
        base = opts["dir"]
        with open(os.path.join(base, "machine_manual_index.csv"), newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        for r in rows:
            machine, _ = Machine.objects.get_or_create(
                machine_id=r["machine_id"], defaults={"model": r["model"], "name": r["machine_name"]})
            if Manual.objects.filter(document_id=r["document_id"], revision=r["revision"]).exists():
                self.stdout.write(f"skip {r['document_id']} (already indexed)")
                continue
            path = os.path.join(base, "Manuals", r["pdf_filename"])
            with open(path, "rb") as fh:
                m = services.ingest_manual(machine, r["document_id"], r["revision"], r["pdf_filename"],
                                           File(fh, name=r["pdf_filename"]), admin)
            self.stdout.write(self.style.SUCCESS(
                f"indexed {m.document_id} rev {m.revision}: {m.passages.count()} passages / {m.page_count} pages"))
        self.stdout.write("Demo logins -> admin/Admin@123  engineer/Engineer@123  supervisor/Supervisor@123")
