"""Set up materials locally. Quiz generation always requires a separate user action."""

import re
from collections import Counter
from contextlib import closing
from pathlib import Path

import pymupdf
from flask import current_app

from database import get_db_connection
from flashcards_routes import generate_flashcards


def parse_pdf(file):
    filename = Path(file.filename or "").name
    if not filename.casefold().endswith(".pdf"):
        raise ValueError("Only PDF files are allowed.")
    data = file.read()
    if not data or len(data) > 10 * 1024 * 1024:
        raise ValueError("Choose a non-empty PDF up to 10 MB.")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if not document.is_pdf or document.needs_pass or len(document) > 200:
                raise ValueError("Choose an unencrypted PDF of up to 200 pages.")
            parts = []
            length = 0
            for page in document:
                text = page.get_text()
                length += len(text)
                if length > 500000:
                    raise ValueError("PDF text exceeds 500,000 characters.")
                parts.append(text)
    except (RuntimeError, pymupdf.FileDataError, pymupdf.EmptyFileError) as error:
        raise ValueError("Unable to read the PDF. Check the file format.") from error
    content = "\n".join(parts)
    if not content.strip():
        raise ValueError("No readable text was found in this PDF.")
    return filename, content, data, len(parts)


def store_topics(conn, course_id, titles):
    known = {
        normalize_topic(r[0]).casefold()
        for r in conn.execute("SELECT title FROM study_topics WHERE course_id=?", (course_id,))
    }
    added = 0
    for title in titles:
        title = normalize_topic(title)
        if title and title.casefold() not in known:
            conn.execute(
                "INSERT INTO study_topics(course_id,title) VALUES(?,?)", (course_id, title)
            )
            known.add(title.casefold())
            added += 1
    return added


def add_materials(course_id, uploads):
    prepared = []
    for filename, content, data, pages in uploads:
        titles = extract_topics(content, data) or [Path(filename).stem[:100] if pages else filename]
        cards = generate_flashcards(content[:24000], max_cards=5)
        prepared.append((filename, content, data, pages, titles, cards))
    with closing(get_db_connection()) as conn, conn:
        for filename, content, data, pages, titles, cards in prepared:
            mid = conn.execute(
                """INSERT INTO materials(course_id,filename,content,pdf_data,page_count)
                    VALUES (?,?,?,?,?)""",
                (course_id, filename, content, data, pages),
            ).lastrowid
            store_topics(conn, course_id, titles)
            conn.executemany(
                "INSERT OR IGNORE INTO flashcards(material_id,question,answer) VALUES(?,?,?)",
                [(mid, card["question"], card["answer"]) for card in cards],
            )


def normalize_topic(text):

    text = re.sub(r"\s+", " ", str(text or "")).strip()

    # Remove slide numbers

    text = re.sub(
        r"^(?:slide|page|slayt|sayfa)\s*"
        r"\d+\s*[:.\-–—]?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )

    # Remove numbered headings

    text = re.sub(r"^\d+(?:\.\d+)*[.)]?\s+", "", text)

    # Remove continuation labels

    text = re.sub(r"\s*\((?:continued|cont\.?|devam)\)\s*$", "", text, flags=re.IGNORECASE)

    text = re.sub(r"\s*[-–—:]\s*(?:continued|cont\.?|devam)\s*$", "", text, flags=re.IGNORECASE)

    text = re.sub(r"\s+continued\s*$", "", text, flags=re.IGNORECASE)

    return text.strip(" •–-:;")


# ==========================================
# AUTOMATIC TOPIC EXTRACTION
# ==========================================


def extract_topics(content, pdf_data=None, max_topics=40):

    topics = []
    seen = set()

    ignored_titles = {
        "contents",
        "table of contents",
        "thank you",
        "questions",
        "references",
        "copyright",
        "agenda",
        "outline",
        "resources",
        "slide",
        "page",
        "summary",
        "end",
        "the end",
        "içindekiler",
        "kaynakça",
        "teşekkürler",
        "sorular",
    }

    def add_topic(text):

        if len(topics) >= max_topics:
            return

        text = normalize_topic(text)

        if len(text) < 3 or len(text) > 120:
            return

        if len(text.split()) > 12:
            return

        if not any(char.isalpha() for char in text):
            return

        if text.casefold() in ignored_titles:
            return

        if text.endswith((".", "?", "!", ",")):
            return

        if re.search(r"https?://|www\.|@", text):
            return

        key = text.casefold()

        if key in seen:
            return

        seen.add(key)

        topics.append(text)

    # PDF bookmarks

    if pdf_data:
        try:
            with pymupdf.open(stream=pdf_data, filetype="pdf") as document:
                for item in document.get_toc():
                    add_topic(item[1])

                # Detect headings using font size

                if not topics:
                    for page in document:
                        lines = []
                        font_sizes = Counter()

                        blocks = page.get_text("dict")["blocks"]

                        for block in blocks:
                            for line in block.get("lines", []):
                                spans = line.get("spans", [])

                                if not spans:
                                    continue

                                text = " ".join(span["text"] for span in spans).strip()

                                if not text:
                                    continue

                                size = max(span["size"] for span in spans)

                                bold = any(
                                    "bold" in span["font"].lower()
                                    or bool(span.get("flags", 0) & 16)
                                    for span in spans
                                )

                                font_sizes[round(size, 1)] += len(text)

                                lines.append((text, size, bold))

                        if not font_sizes:
                            continue

                        normal_size = font_sizes.most_common(1)[0][0]

                        for text, size, bold in lines:
                            if size >= normal_size * 1.15:
                                add_topic(text)

                            elif bold and size >= normal_size:
                                add_topic(text)

                        if len(topics) >= max_topics:
                            break

        except Exception as error:
            current_app.logger.warning("Topic extraction failed: %s", type(error).__name__)

    # Fallback text extraction

    if len(topics) < 3:
        for line in (content or "").splitlines():
            line = line.strip()

            if not line:
                continue

            if (
                re.match(r"^(slide|page|slayt|sayfa)\s*\d+", line, flags=re.IGNORECASE)
                or line.isupper()
                or line.endswith(":")
                or re.match(r"^\d+(?:\.\d+)*[.)]?\s+", line)
            ):
                add_topic(line)

            if len(topics) >= max_topics:
                break

    return topics
