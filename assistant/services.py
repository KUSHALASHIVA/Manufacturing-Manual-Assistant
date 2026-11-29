"""Ingestion + question answering. Everything RAG-related that touches the database lives here."""
import os
import time

from django.conf import settings
from django.db import transaction

from .models import Machine, Manual, Passage, Query
from .rag import embed, extract, llm, retrieval, store


class UploadError(ValueError):
    pass


def _engine():
    emb = embed.get_embedder()
    return emb, store.get_store(emb.name)


def _rec(p):
    return retrieval.PassageRec(p.id, p.machine_id, p.manual_id, p.manual.document_id, p.manual.revision,
                                p.page_number, p.heading, p.text)


def current_recs(machine_id):
    """All searchable passages of CURRENT manuals of one machine (nothing from other machines)."""
    qs = Passage.objects.filter(machine_id=machine_id, manual__is_current=True).select_related("manual")
    return [_rec(p) for p in qs]


def index_passages(passages):
    emb, st = _engine()
    vecs = emb.embed([(p.heading + ". " if p.heading else "") + p.text for p in passages])
    st.upsert([p.id for p in passages], [p.machine_id for p in passages], vecs)


def reindex_all():
    ps = list(Passage.objects.all())
    if ps:
        index_passages(ps)
    return len(ps)


def ingest_manual(machine, document_id, revision, title, uploaded_file, user=None):
    head = uploaded_file.read(5)
    uploaded_file.seek(0)
    if head != b"%PDF-":
        raise UploadError("Only PDF files are accepted.")
    if uploaded_file.size > settings.MAX_PDF_BYTES:
        raise UploadError("PDF is too large.")
    if Manual.objects.filter(document_id=document_id, revision=revision).exists():
        raise UploadError(f"{document_id} revision {revision} is already registered.")

    manual, ids = None, []
    try:
        with transaction.atomic():
            manual = Manual(machine=machine, document_id=document_id, revision=revision,
                            title=title or document_id, uploaded_by=user)
            manual.file.save(os.path.basename(uploaded_file.name), uploaded_file, save=False)
            manual.save()
            chunks = extract.extract_passages(manual.file.path)
            if not chunks:
                raise UploadError("No extractable text found in this PDF (scanned file?).")
            manual.page_count = extract.page_count(manual.file.path)
            manual.save(update_fields=["page_count"])
            Passage.objects.bulk_create([
                Passage(manual=manual, machine_id=machine.machine_id, page_number=c["page_number"],
                        chunk_index=c["chunk_index"], heading=c["heading"][:200], text=c["text"])
                for c in chunks])
            passages = list(Passage.objects.filter(manual=manual))
            ids = [p.id for p in passages]
            index_passages(passages)
            # a newer revision of the same document supersedes the older ones
            old = Manual.objects.filter(document_id=document_id).exclude(pk=manual.pk)
            old.update(is_current=False)
    except Exception:
        if ids:
            try:
                _engine()[1].delete(ids)
            except Exception:
                pass
        if manual is not None and manual.file:
            manual.file.delete(save=False)
        raise
    return manual


# ---------------------------------------------------------------- answering
def insufficient_text(machine, extra=""):
    return (f"The available manuals for {machine.model} do not contain enough information "
            f"to answer this question." + (" " + extra if extra else ""))


def _source(h, n):
    r = h.rec
    return {"n": n, "machine_id": r.machine_id, "manual_id": r.manual_id, "document_id": r.document_id,
            "revision": r.revision, "page": r.page, "heading": r.heading, "passage": r.text,
            "url": f"/manuals/{r.manual_id}/pdf/#page={r.page}"}


def _generate(question, machine, hits):
    """Returns (status, answer_text, [cited hits in citation order])."""
    dense_min = float(os.environ.get("DENSE_MIN", "0.25"))
    if not hits or (max(h.lexical for h in hits) == 0 and max(h.dense for h in hits) < dense_min):
        return Query.INSUFFICIENT, insufficient_text(machine), []

    mdict = {"machine_id": machine.machine_id, "model": machine.model, "name": machine.name}
    status = raw_answer = None
    if os.environ.get("LLM_PROVIDER", "none").lower() in ("anthropic", "openai"):
        try:
            raw = llm.call_llm(llm.SYSTEM, llm.build_user_prompt(question, mdict, hits))
            status, raw_answer = llm.parse_llm_json(raw)
        except Exception:
            status = None  # network/parse problem -> extractive fallback below
    if status is None:
        status, raw_answer, _ = llm.extractive_answer(question, hits)
    text, order = llm.finalize_citations(raw_answer, len(hits))
    cited = [hits[i - 1] for i in order]

    if status == llm.STATUS_ANSWERED and not cited:        # an uncited answer is not evidence-backed
        return Query.INSUFFICIENT, insufficient_text(machine), []
    if status == llm.STATUS_INSUFFICIENT:
        if not text.lower().startswith("the available manuals"):
            text = insufficient_text(machine, text)
        return Query.INSUFFICIENT, text, cited
    return Query.ANSWERED, text, cited


def answer_question(user, machine, question):
    t0 = time.time()
    emb, st = _engine()
    provider = os.environ.get("LLM_PROVIDER", "none").lower()
    engine = f"{emb.name}+{os.environ.get('LLM_MODEL') or 'extractive'}" if provider != "none" else f"{emb.name}+extractive"

    other = retrieval.other_machine_mentioned(
        question, Machine.objects.values_list("machine_id", "model"), machine.machine_id)
    hits, cited = [], []
    if other:
        status = Query.INSUFFICIENT
        text = insufficient_text(machine, f"The question refers to {other}, which is a different machine. "
                                          f"Select {other} to ask about it.")
    else:
        recs = current_recs(machine.machine_id)
        hits = retrieval.retrieve(question, machine.machine_id, recs, emb, st) if recs else []
        status, text, cited = _generate(question, machine, hits)

    sources = [_source(h, i + 1) for i, h in enumerate(cited)]
    cited_ids = {h.rec.id for h in cited}
    considered = sorted({(h.rec.document_id, h.rec.page) for h in hits if h.rec.id not in cited_ids})
    return Query.objects.create(
        user=user, machine=machine, question=question, answer=text, status=status, sources=sources,
        considered=[{"document_id": d, "page": p} for d, p in considered], engine=engine,
        latency_ms=int((time.time() - t0) * 1000))
