"""PDF -> searchable passages (PyMuPDF). Page numbers are ONE-based PDF pages."""
import re

FOOTER = re.compile(r"\|\s*Page\s+\d+\s*$", re.I)


def is_heading(text: str) -> bool:
    return (len(text) <= 70 and "\n" not in text
            and not text.endswith((".", ":", ";", ","))
            and len(text.split()) <= 10)


def build_chunks(items, max_chars=900):
    """items: ordered (kind, text) tuples for ONE page, kind in {'heading', 'text', 'table', 'body'}.
    Returns [(heading, text)]. Sections keep their heading; tables stay whole."""
    sections, heading, body = [], "", []

    def flush():
        if body:
            sections.append((heading, "\n".join(body).strip()))

    for kind, text in items:
        if FOOTER.search(text):
            continue
        if kind == "heading" or (kind == "text" and is_heading(text)):
            if body:
                flush()
                heading, body = text, []
            else:  # consecutive headings / title lines -> merge
                heading = (heading + " - " + text) if heading else text
        else:
            body.append(text)
    flush()

    chunks = []
    for h, b in sections:
        if len(b) <= max_chars:
            chunks.append((h, b))
            continue
        piece = ""
        for sent in re.split(r"(?<=[.!?])\s+|\n", b):
            if piece and len(piece) + len(sent) > max_chars:
                chunks.append((h, piece.strip()))
                piece = ""
            piece += sent + " "
        if piece.strip():
            chunks.append((h, piece.strip()))
    return chunks


def _table_text(rows):
    rows = [[(c or "").replace("\n", " ").strip() for c in r] for r in rows]
    if len(rows) < 2:
        return " | ".join(" ".join(r) for r in rows)
    header = rows[0]
    return "\n".join("; ".join(f"{h}: {c}" for h, c in zip(header, r) if c) for r in rows[1:])


def _fitz():
    """PyMuPDF if it can be loaded; None if blocked/missing (e.g. Windows Application Control)."""
    try:
        import fitz
        fitz.Rect  # make sure the native part really loaded
        return fitz
    except Exception:
        return None


def _extract_pypdf(pdf_path, max_chars=900):
    """Pure-Python fallback (pypdf). Headings are detected from font size/bold."""
    from pypdf import PdfReader

    out = []
    for pno, page in enumerate(PdfReader(pdf_path).pages, start=1):
        floor = float(page.mediabox.height) * 0.07          # footer band: page labels
        frags = []

        def visit(text, cm, tm, font_dict, font_size, _f=frags):
            t = text.strip()
            if t and tm[5] > floor:
                name = str((font_dict or {}).get("/BaseFont", "")).lower()
                _f.append((float(font_size or 0) >= 12 and "bold" in name, t))

        page.extract_text(visitor_text=visit)
        items, run = [], []
        for is_head, t in frags:
            if is_head:
                if run:
                    items.append(("body", " ".join(run)))
                    run = []
                items.append(("heading", t))
            else:
                run.append(t)
        if run:
            items.append(("body", " ".join(run)))
        for i, (heading, text) in enumerate(build_chunks(items, max_chars)):
            out.append({"page_number": pno, "chunk_index": i, "heading": heading, "text": text})
    return out


def extract_passages(pdf_path, max_chars=900):
    """Return [{page_number (1-based), chunk_index, heading, text}] for a PDF."""
    fitz = _fitz()
    if fitz is None:
        return _extract_pypdf(pdf_path, max_chars)

    out = []
    with fitz.open(pdf_path) as doc:
        for pno, page in enumerate(doc, start=1):
            rects, items = [], []
            try:
                for t in page.find_tables().tables:
                    txt = _table_text(t.extract())
                    if txt:
                        rects.append(fitz.Rect(t.bbox))
                        items.append((t.bbox[1], "table", txt))
            except Exception:
                pass  # older PyMuPDF / no tables: fall back to plain blocks
            for b in page.get_text("blocks"):
                if b[6] != 0:
                    continue
                r = fitz.Rect(b[:4])
                area = r.get_area() or 1
                if any((r & tr).get_area() > 0.5 * area for tr in rects):
                    continue  # this block is inside a table we already captured
                txt = " ".join(b[4].split())
                if txt:
                    items.append((b[1], "text", txt))
            items.sort(key=lambda x: x[0])
            chunks = build_chunks([(k, t) for _, k, t in items], max_chars)
            for i, (heading, text) in enumerate(chunks):
                out.append({"page_number": pno, "chunk_index": i, "heading": heading, "text": text})
    return out


def page_count(pdf_path):
    fitz = _fitz()
    if fitz is None:
        from pypdf import PdfReader
        return len(PdfReader(pdf_path).pages)
    with fitz.open(pdf_path) as doc:
        return doc.page_count
