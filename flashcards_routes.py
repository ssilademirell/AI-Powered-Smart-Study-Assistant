import re
from contextlib import closing

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from database import get_db_connection
from security import check_csrf

flashcards_bp = Blueprint("flashcards", __name__)

ALLOWED_COUNTS = (5, 10, 15, 20, 30)


def generate_flashcards(content, max_cards=10):

    cards = []
    seen = set()
    used_terms = set()

    def add_card(question, answer):

        question = re.sub(r"\s+", " ", question).strip()

        answer = re.sub(r"\s+", " ", answer).strip()

        key = question.casefold()

        if not question or not answer:
            return False

        if key in seen:
            return False

        if len(cards) >= max_cards:
            return False

        seen.add(key)

        cards.append({"question": question, "answer": answer})

        return True

    # Remove slide numbering

    text = re.sub(
        r"(?im)^[ \t]*(?:slide|page|slayt|sayfa)"
        r"[ \t]*\d+[ \t]*[:.\-–—]?[ \t]*",
        "",
        content or "",
    )

    lines = [re.sub(r"\s+", " ", line).strip(" •–-") for line in text.splitlines()]

    # Definition cards

    for line in lines:
        match = re.match(
            r"^(.{2,70}?)\s+"
            r"(?:is defined as|refers to|is|are|means)\s+"
            r"(.{10,500})$",
            line,
            re.IGNORECASE,
        )

        if match:
            term, definition = match.groups()

            if len(term.split()) <= 8 and term.casefold() not in used_terms:
                if add_card("Define: " + term, definition):
                    used_terms.add(term.casefold())

        if len(cards) >= max_cards:
            return cards

    # Explanation cards

    for line in lines:
        if ":" not in line:
            continue

        if re.search(r"https?://|www\.|@", line):
            continue

        term, definition = (part.strip() for part in line.split(":", 1))

        if (
            2 <= len(term) <= 70
            and 20 <= len(definition) <= 500
            and len(term.split()) <= 8
            and any(c.isalpha() for c in term)
            and term.casefold() not in used_terms
        ):
            if add_card("Explain: " + term, definition):
                used_terms.add(term.casefold())

        if len(cards) >= max_cards:
            return cards

    # Fill-in-the-blank cards

    stop_words = {
        "about",
        "which",
        "their",
        "these",
        "those",
        "there",
        "where",
        "would",
        "could",
        "should",
        "because",
        "another",
        "however",
        "example",
        "following",
        "through",
        "without",
        "during",
        "between",
        "something",
        "information",
        "different",
        "including",
        "document",
        "chapter",
        "section",
        "usually",
    }

    used_answers = set()
    used_sentences = set()

    sentences = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text).strip()) + lines

    for sentence in sentences:
        sentence = sentence.strip(" •–-")

        if not 45 <= len(sentence) <= 300:
            continue

        if sentence.casefold() in used_sentences:
            continue

        if re.search(r"https?://|www\.|@", sentence):
            continue

        words = re.findall(r"\b[^\W\d_]{5,}\b", sentence)

        candidates = [
            word
            for word in words
            if word.casefold() not in stop_words and word.casefold() not in used_answers
        ]

        if not candidates:
            continue

        keyword = max(candidates, key=len)

        question = re.sub(
            r"\b" + re.escape(keyword) + r"\b", "________", sentence, flags=re.IGNORECASE
        )

        if add_card(question, keyword):
            used_answers.add(keyword.casefold())

            used_sentences.add(sentence.casefold())

        if len(cards) >= max_cards:
            break

    return cards


# ==========================================
# FLASHCARDS PAGE
# ==========================================


@flashcards_bp.route("/flashcards", methods=["GET", "POST"])
def flashcards_home():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        check_csrf()

    fields = request.form if request.method == "POST" else request.args

    material_id = fields.get("material_id", type=int)

    card_count = fields.get("card_count", 10, type=int)

    if card_count not in ALLOWED_COUNTS:
        card_count = 10

    conn = get_db_connection()

    try:
        materials = conn.execute(
            """
            SELECT materials.id, materials.course_id, materials.page_count,
                   materials.filename,
                   courses.name AS course_name
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
            ORDER BY materials.id DESC
        """,
            (session["user_id"],),
        ).fetchall()

        courses = conn.execute(
            """SELECT c.id, c.name, c.code, COUNT(m.id) AS material_count
            FROM courses c JOIN materials m ON m.course_id = c.id
            WHERE c.user_id = ? GROUP BY c.id ORDER BY c.name""",
            (session["user_id"],),
        ).fetchall()
        deck_course = None
        if fields.get("scope") == "course":
            deck_course = conn.execute(
                "SELECT id, name, code FROM courses WHERE id = ? AND user_id = ?",
                (fields.get("course_id", type=int), session["user_id"]),
            ).fetchone()
            if deck_course is None:
                abort(404)
            material_id = None

        if deck_course and request.method == "POST":
            rows = conn.execute(
                "SELECT id, content FROM materials WHERE course_id = ? ORDER BY id",
                (deck_course["id"],),
            ).fetchall()
            per = max(1, card_count // max(1, len(rows)))
            added = found = 0
            for row in rows:
                for card in generate_flashcards(row["content"], max_cards=per):
                    found += 1
                    added += conn.execute(
                        """INSERT OR IGNORE INTO flashcards (material_id, question, answer)
                           VALUES (?, ?, ?)""",
                        (row["id"], card["question"], card["answer"]),
                    ).rowcount
            conn.commit()
            if added:
                flash(f"Added {added} new card{'s' if added != 1 else ''} across the course.", "success")
            elif found:
                flash("All generated cards are already in this deck.", "success")
            else:
                flash("No definitions found in this course yet.", "error")
            return redirect(
                url_for(
                    "flashcards.flashcards_home",
                    scope="course",
                    course_id=deck_course["id"],
                    card_count=card_count,
                )
            )

        if material_id is None and materials and request.method == "GET" and not deck_course:
            material_id = materials[0]["id"]

        selected_material = None

        if material_id is not None:
            selected_material = conn.execute(
                """
                SELECT materials.id,
                       materials.filename,
                       materials.content, materials.course_id,
                       courses.name AS course_name
                FROM materials
                JOIN courses
                    ON courses.id = materials.course_id
                WHERE materials.id = ?
                AND courses.user_id = ?
            """,
                (material_id, session["user_id"]),
            ).fetchone()

            if selected_material is None:
                abort(404)

        # Generate flashcards

        if request.method == "POST":
            if selected_material is None:
                flash("Please select a study material.", "error")

                return redirect(url_for("flashcards.flashcards_home"))

            try:
                generated_cards = generate_flashcards(
                    selected_material["content"], max_cards=card_count
                )

                added = 0
                for card in generated_cards:
                    added += conn.execute(
                        """INSERT OR IGNORE INTO flashcards (material_id, question, answer)
                           VALUES (?, ?, ?)""",
                        (material_id, card["question"], card["answer"]),
                    ).rowcount
                conn.commit()
                if added:
                    flash(
                        f"Added {added} new card{'s' if added != 1 else ''} to your deck.",
                        "success",
                    )
                elif generated_cards:
                    flash("All generated cards are already in this deck.", "success")
                else:
                    flash(
                        "No definitions found. Try a longer note or save a quiz question.", "error"
                    )

            except Exception as error:
                conn.rollback()

                current_app.logger.warning("Flashcard generation failed: %s", type(error).__name__)

                flash("Flashcards could not be generated.", "error")

            return redirect(
                url_for(
                    "flashcards.flashcards_home", material_id=material_id, card_count=card_count
                )
            )

        # Load saved flashcards

        cards = []

        if deck_course is not None:
            rows = conn.execute(
                """
                SELECT f.id, f.question, f.answer, f.mastered, f.due_at, f.interval_days,
                       (f.due_at IS NULL OR f.due_at<=datetime('now')) AS due, m.filename
                FROM flashcards f JOIN materials m ON m.id = f.material_id
                WHERE m.course_id = ?
                ORDER BY COALESCE(f.due_at, ''), f.id
            """,
                (deck_course["id"],),
            ).fetchall()
            cards = [dict(row) for row in rows]

        elif selected_material is not None:
            rows = conn.execute(
                """
                SELECT id,
                       question,
                       answer,
                       mastered, due_at, interval_days, (due_at IS NULL OR due_at<=datetime('now')) AS due
                FROM flashcards
                WHERE material_id = ?
                ORDER BY COALESCE(due_at, ''), id
            """,
                (material_id,),
            ).fetchall()

            cards = [dict(row) for row in rows]

        return render_template(
            "flashcards.html",
            name=session["user_name"],
            materials=materials,
            courses=courses,
            deck_course=deck_course,
            selected_material=selected_material,
            cards=cards,
            due_count=sum(c["due"] for c in cards),
            card_count=card_count,
        )

    finally:
        conn.close()


def rate_card(conn, card_id, rating, user_id):
    card = conn.execute(
        """
        SELECT f.* FROM flashcards f JOIN materials m ON f.material_id=m.id
        JOIN courses c ON c.id=m.course_id WHERE f.id=? AND c.user_id=?
    """,
        (card_id, user_id),
    ).fetchone()
    if not card:
        abort(404)
    previous = card["interval_days"] or 0
    intervals = {
        "Again": 0,
        "Hard": max(1, round(previous * 1.2)),
        "Good": max(3, previous * 2),
        "Easy": max(7, previous * 3),
    }
    if rating not in intervals:
        abort(400)
    days = min(365, intervals[rating])
    delay = f"+{days} days" if days else "+10 minutes"
    conn.execute(
        """UPDATE flashcards SET interval_days=?, due_at=datetime('now',?),
        reviews=reviews+1, mastered=? WHERE id=?""",
        (days, delay, int(rating in ("Easy", "Good")), card_id),
    )


@flashcards_bp.post("/flashcards/<int:card_id>/progress")
def save_flashcard_progress(card_id):
    if "user_id" not in session:
        abort(401)
    check_csrf()
    rating = request.form.get("rating") or {"0": "Again", "1": "Good"}.get(
        request.form.get("mastered")
    )
    with closing(get_db_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        rate_card(conn, card_id, rating, session["user_id"])
        card = conn.execute(
            "SELECT mastered,due_at FROM flashcards WHERE id=?", (card_id,)
        ).fetchone()
        return jsonify(success=True, **dict(card))
