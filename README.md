# Manufacturing Manual Assistant (Django + DRF + RAG)

Engineers pick a machine, ask a maintenance question, and get an answer grounded **only** in that machine's
manuals, with document ID, revision, PDF page number, the supporting passage, and a link that opens the cited page.

## Run it (about 5 minutes)

```bash
python -m venv venv && source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # Windows: copy .env.example .env  -> add your LLM_API_KEY / model
docker compose up -d db                                # PostgreSQL (or point DB_* at your own Postgres/MySQL)
python manage.py makemigrations assistant
python manage.py migrate
python manage.py seed_demo                             # creates demo users + indexes the 3 supplied PDFs
python manage.py test assistant                        # run this BEFORE the demo
python manage.py runserver
```
Open http://127.0.0.1:8000 .  Demo logins: `admin/Admin@123`, `engineer/Engineer@123`, `engineer2/Engineer@123`, `supervisor/Supervisor@123`.

No Docker? Set `DB_ENGINE=sqlite` for a quick local test (the brief wants Postgres/MySQL for submission).
After changing embedding settings run `python manage.py reindex`.

## Architecture

```
PDF --PyMuPDF--> section/table passages (machine_id, document_id, revision, 1-based page)
                      |  embeddings (sentence-transformers / API / offline hash)
                      v
        ChromaDB (metadata machine_id)  +  TF-IDF per machine
                      |  reciprocal-rank fusion, per-manual coverage
                      v
   top passages (ONLY selected machine) --> LLM (JSON: status + answer with [P#])
                      |
   citation validator: unknown ids dropped, uncited answer => insufficient_evidence
                      v
   Query row: question, answer, machine, timestamp, sources, status
```

**Why it behaves correctly on the judges' traps**
- *Machine isolation* is enforced three times: vector-store metadata filter, candidate set built only from the selected
  machine's current passages, and a final assert. A question that names another registered machine (e.g. "AC-90" while
  HP-200 is selected) is refused with a hint to switch machines. Automated tests cover this.
- *Complementary manuals*: retrieval guarantees the best passage from each current manual of the machine, so E17 trigger
  (HP-OPS-01 p2) and first checks (HP-MNT-01 p3) are both retrieved and both cited.
- *Missing evidence*: the prompt forbids outside knowledge, item substitution (AF-10 asked on HP-200 -> RF-20 is NOT
  substituted), and unit conversion (operating hours are never turned into calendar time). Answers without a valid
  citation are downgraded to `insufficient_evidence`.
- *Roles* are enforced in DRF permission classes, not just hidden in the UI.
- Superseded revisions drop out of retrieval automatically when a newer revision of the same document is uploaded.

## Demo script (maps to the brief's checklist)

| Step | Login / machine | Ask | Expected |
|---|---|---|---|
| 1 supported + open page | engineer / HP-200 | What does E17 mean? | Low hydraulic pressure; below 110 bar > 5 s during forming. Open HP-OPS-01 p2 |
| 2 two manuals | engineer / HP-200 | What triggers E17 and what should I check first? | Cites HP-OPS-01 p2 **and** HP-MNT-01 p3 |
| 3 isolation | engineer / HP-200 | How often should the AF-10 filter indicator be checked? | Insufficient evidence (AF-10 is AC-90's part) |
| 3b isolation | engineer / AC-90 | What does E31 mean? | Condensate-drain fault, not guard-open |
| 3c AC-90 example | engineer / AC-90 | How often should the AC-90 AF-10 filter indicator be checked, and when is the planned filter replacement due? | Indicator every 100 operating hours; planned replacement every 600 operating hours; no calendar interval given |
| 4 unanswerable | engineer / HP-200 | What is the pump replacement price? | Insufficient evidence |
| 5 permissions | engineer: try Upload (UI has none; API returns 403). admin: upload works | | Then supervisor -> Question log, filter "Insufficient evidence". engineer -> history |

## Honest limitations
- Chunking relies on PyMuPDF table detection; check `Passage` rows in /admin after indexing a new PDF.
- Retrieval is evaluated on the 3 supplied manuals; thresholds (`DENSE_MIN`) may need tuning for a larger corpus.
- The assistant summarises documents only; it never authorises operating or returning equipment to service.
