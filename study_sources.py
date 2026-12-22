"""Verify quotes against the student's own source. Never trust generated page numbers."""

from html import escape
from io import BytesIO

import pymupdf


def normalize(text):
    return " ".join(text.split())


def excerpt_around(content, quote):
    """Return text around an exact match. The template escapes all three parts."""
    before, match, after = normalize(content).partition(quote or "\0")
    if not match:
        return None
    left = before.split()
    right = after.split()
    return {
        "before": ("… " if len(left) > 52 else "") + " ".join(left[-52:]),
        "quote": match,
        "after": " ".join(right[:62]) + (" …" if len(right) > 62 else ""),
    }


def source_pages(material):
    if not material["page_count"]:
        return [(None, normalize(material["content"]))]
    try:
        with pymupdf.open(stream=material["pdf_data"], filetype="pdf") as doc:
            return [(page.number + 1, normalize(page.get_text())) for page in doc]
    except (ValueError, RuntimeError, pymupdf.FileDataError):
        return []


def verify(quote, pages):
    if isinstance(quote, str):
        quote = normalize(quote).strip('"“”')
        if 12 <= len(quote) <= 500:
            for number, text in pages:
                if quote in text:
                    return quote, number
    return None, None


def grounded_answer(reply, material, language):
    answer, marker, excerpt = reply.partition("EVIDENCE:")
    quote, page = verify(excerpt, source_pages(material)) if marker else (None, None)
    if answer.strip() == "NO_EVIDENCE" or (marker and not quote):
        message = (
            "Bu soruyu yanıtlamak için kaynakta yeterli bilgi bulamadım."
            if language == "Turkish"
            else "I couldn't verify an answer in this material."
        )
        return message, None, None
    return answer.strip(), quote, page


def revision_pdf(row):
    title = escape(row["filename"])
    content = escape(row["content"]).replace("\n", "<br>")
    html = f"""<style>body {{font: 11pt sans-serif; color:#182946;line-height:1.4}}
        h1 {{color:#194d49;font-size:20pt}} p {{color:#366f67}}</style>
        <p>SMART STUDY ASSISTANT &nbsp; / &nbsp; {escape(row["format"].upper())}</p>
        <h1>{title}</h1>{content}"""
    out = BytesIO()
    story = pymupdf.Story(html=html)
    writer = pymupdf.DocumentWriter(out)
    paper = pymupdf.paper_rect("a4")
    more = True
    while more:
        device = writer.begin_page(paper)
        more, _ = story.place(paper + (42, 42, -42, -42))
        story.draw(device)
        writer.end_page()
    writer.close()
    out.seek(0)
    return out


def highlighted_copy(material, page, quote):
    """Annotate an in-memory copy, retaining the original numbering and bytes on disk."""
    if not page or not quote or not material["pdf_data"]:
        return None
    try:
        with pymupdf.open(stream=material["pdf_data"], filetype="pdf") as doc:
            if not 1 <= page <= len(doc):
                return None
            sheet = doc[page - 1]
            if not verify(quote, [(page, normalize(sheet.get_text()))])[0]:
                return None
            hits = sheet.search_for(quote, quads=True)
            if not hits:
                return None
            sheet.add_highlight_annot(hits)
            return BytesIO(doc.tobytes())
    except (ValueError, RuntimeError, pymupdf.FileDataError):
        return None
