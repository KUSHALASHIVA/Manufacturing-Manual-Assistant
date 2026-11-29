import os
import tempfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from assistant import services
from assistant.models import Machine, Manual, Passage, Query, User
from assistant.rag import embed, retrieval, store


class Base(TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp()
        p = mock.patch.dict(os.environ, {"EMBEDDING_BACKEND": "hash", "VECTOR_BACKEND": "numpy",
                                         "VECTOR_DIR": tmp, "LLM_PROVIDER": "none"})
        p.start()
        self.addCleanup(p.stop)
        self.admin = User.objects.create_user("adm", password="x", role="admin")
        self.eng = User.objects.create_user("eng", password="x", role="engineer")
        self.eng2 = User.objects.create_user("eng2", password="x", role="engineer")
        self.sup = User.objects.create_user("sup", password="x", role="supervisor")
        self.a = Machine.objects.create(machine_id="M-A", model="HP-200", name="Press")
        self.b = Machine.objects.create(machine_id="M-B", model="AC-90", name="Compressor")
        self.pa = self._passage(self.a, "A-OPS", "E17 alarm means low hydraulic pressure below 110 bar for 5 seconds.")
        self.pb = self._passage(self.b, "B-OPS", "E17 alarm means high discharge temperature above 95 degrees C.")
        services.index_passages([self.pa, self.pb])

    def _passage(self, machine, doc, text):
        m = Manual.objects.create(machine=machine, document_id=doc, revision="1.0",
                                  file=f"manuals/{doc}.pdf", page_count=1)
        return Passage.objects.create(manual=m, machine_id=machine.machine_id, page_number=1, text=text)


class RequiredChecks(Base):
    """The two automated checks demanded by the brief."""

    def test_engineer_cannot_upload_manuals(self):
        self.client.force_login(self.eng)
        pdf = SimpleUploadedFile("x.pdf", b"%PDF-1.4 fake", content_type="application/pdf")
        before = Manual.objects.count()
        r = self.client.post("/api/manuals/", {"machine_id": "M-A", "document_id": "NEW", "revision": "1.0",
                                               "file": pdf})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Manual.objects.count(), before)

    def test_retrieval_excludes_other_machine(self):
        emb = embed.get_embedder()
        st = store.get_store(emb.name)
        hits = retrieval.retrieve("What does E17 mean?", "M-A", services.current_recs("M-A"), emb, st)
        self.assertTrue(hits)
        self.assertTrue(all(h.rec.machine_id == "M-A" for h in hits))
        self.assertNotIn(self.pb.id, [h.rec.id for h in hits])

    def test_retrieval_excludes_other_machine_even_if_store_misbehaves(self):
        emb = embed.get_embedder()
        st = store.get_store(emb.name)
        with mock.patch.object(st, "search", return_value=[(self.pb.id, 0.99), (self.pa.id, 0.5)]):
            hits = retrieval.retrieve("E17", "M-A", services.current_recs("M-A"), emb, st)
        self.assertNotIn(self.pb.id, [h.rec.id for h in hits])


class RolesAndPersistence(Base):
    def test_ask_is_engineer_only(self):
        for u in (self.sup, self.admin):
            self.client.force_login(u)
            r = self.client.post("/api/ask/", {"machine_id": "M-A", "question": "What does E17 mean?"},
                                 content_type="application/json")
            self.assertEqual(r.status_code, 403)

    def test_answer_is_grounded_and_persisted(self):
        self.client.force_login(self.eng)
        r = self.client.post("/api/ask/", {"machine_id": "M-A", "question": "What does E17 mean?"},
                             content_type="application/json")
        self.assertEqual(r.status_code, 201)
        d = r.json()
        self.assertEqual(d["status"], "answered")
        self.assertTrue(d["sources"])
        self.assertTrue(all(s["machine_id"] == "M-A" for s in d["sources"]))
        q = Query.objects.get(pk=d["id"])
        self.assertEqual((q.machine_id, q.user_id, q.status), (self.a.id, self.eng.id, "answered"))

    def test_question_about_other_machine_is_refused(self):
        self.client.force_login(self.eng)
        d = self.client.post("/api/ask/", {"machine_id": "M-A", "question": "What is the AC-90 E17?"},
                             content_type="application/json").json()
        self.assertEqual(d["status"], "insufficient_evidence")
        self.assertEqual(d["sources"], [])

    def test_unrelated_question_is_insufficient(self):
        self.client.force_login(self.eng)
        d = self.client.post("/api/ask/", {"machine_id": "M-A", "question": "Who won the cricket world cup?"},
                             content_type="application/json").json()
        self.assertEqual(d["status"], "insufficient_evidence")

    def test_history_is_private_and_supervisor_sees_all(self):
        self.client.force_login(self.eng)
        self.client.post("/api/ask/", {"machine_id": "M-A", "question": "What does E17 mean?"},
                         content_type="application/json")
        self.client.force_login(self.eng2)
        self.assertEqual(self.client.get("/api/history/").json(), [])
        self.assertEqual(self.client.get("/api/log/").status_code, 403)
        self.client.force_login(self.sup)
        self.assertEqual(len(self.client.get("/api/log/").json()["results"]), 1)
        self.assertEqual(self.client.get("/api/history/").status_code, 403)
