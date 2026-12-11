
import re
import secrets

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    abort,
    jsonify,
    current_app
)

from database import get_db_connection


flashcards_bp = Blueprint("flashcards", __name__)

ALLOWED_COUNTS = [5, 10, 15, 20, 30]


# DATABASE

def init_flashcards():

    conn = get_db_connection()

    try:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS flashcards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                material_id INTEGER NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                mastered INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                UNIQUE(material_id, question),

                FOREIGN KEY (material_id)
                    REFERENCES materials(id)
                    ON DELETE CASCADE
            )
        """)

        conn.commit()

    finally:

        conn.close()


# CSRF SECURITY

def check_flashcard_csrf():

    token = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")

    if (
        not token
        or not expected
        or not secrets.compare_digest(token, expected)
    ):

        abort(400)


# AUTOMATIC FLASHCARD GENERATION

def generate_flashcards(content, max_cards=10):

    cards = []
    seen = set()
    used_terms = set()

    def add_card(question, answer):

        question = re.sub(
            r"\s+", " ", question
        ).strip()

        answer = re.sub(
            r"\s+", " ", answer
        ).strip()

        if not question or not answer:
            return False

        if len(cards) >= max_cards:
            return False

        key = question.casefold()

        if key in seen:
            return False

        seen.add(key)

        cards.append({
            "question": question,
            "answer": answer
        })

        return True

    # Remove slide and page numbering

    text = re.sub(
        r"(?im)^[ \t]*(?:slide|page|slayt|sayfa)"
        r"[ \t]*\d+[ \t]*:?[ \t]*",
        "",
        content or ""
    )

    lines = text.splitlines()

    # Definition cards

    for line in lines:

        line = re.sub(
            r"\s+", " ", line
        ).strip(" •–-")

        match = re.match(
            r"^(.{2,70}?)\s+"
            r"(?:is defined as|refers to|is|are|means)\s+"
            r"(.{10,500})$",
            line,
            flags=re.IGNORECASE
        )

        if match:

            term = match.group(1).strip()
            definition = match.group(2).strip()

            if (
                len(term.split()) <= 8
                and term.casefold() not in used_terms
            ):

                if add_card(
                    f"Define: {term}",
                    definition
                ):

                    used_terms.add(term.casefold())

        if len(cards) >= max_cards:
            return cards

    # Term and explanation cards

    for line in lines:

        line = line.strip(" •–-")

        if ":" not in line:
            continue

        term, definition = line.split(":", 1)

        term = term.strip()
        definition = definition.strip()

        if (
            2 <= len(term) <= 70
            and 20 <= len(definition) <= 500
            and len(term.split()) <= 8
            and term.casefold() not in used_terms
            and any(c.isalpha() for c in term)
            and not re.search(r"https?://", line)
        ):

            if add_card(
                f"Explain: {term}",
                definition
            ):

                used_terms.add(term.casefold())

        if len(cards) >= max_cards:
            return cards

    # Fill-in-the-blank cards

    stop_words = {
        "about", "which", "their", "these",
        "those", "there", "where", "would",
        "could", "should", "because", "another",
        "however", "example", "following",
        "through", "without", "during",
        "between", "something", "information",
        "different", "including", "document",
        "chapter", "section", "usually"
    }

    cleaned_text = re.sub(
        r"\s+", " ", text
    ).strip()

    sentences = re.split(
        r"(?<=[.!?])\s+",
        cleaned_text
    )

    sentences.extend(lines)

    used_answers = set()
    used_sentences = set()

    for sentence in sentences:

        sentence = re.sub(
            r"\s+", " ", sentence
        ).strip(" •–-")

        if not 45 <= len(sentence) <= 300:
            continue

        if sentence.casefold() in used_sentences:
            continue

        if re.search(
            r"https?://|www\.|@",
            sentence
        ):
            continue

        words = re.findall(
            r"\b[^\W\d_]{5,}\b",
            sentence
        )

        candidates = [
            word for word in words
            if word.casefold() not in stop_words
            and word.casefold() not in used_answers
        ]

        if not candidates:
            continue

        keyword = max(candidates, key=len)

        question = re.sub(
            r"\b" + re.escape(keyword) + r"\b",
            "________",
            sentence,
            flags=re.IGNORECASE
        )

        if add_card(question, keyword):

            used_answers.add(keyword.casefold())

            used_sentences.add(sentence.casefold())

        if len(cards) >= max_cards:
            break

    return cards


# FLASHCARDS HOME

@flashcards_bp.route(
    "/flashcards",
    methods=["GET", "POST"]
)
def flashcards_home():

    if "user_id" not in session:

        return redirect(url_for("login"))

    user_id = session["user_id"]

    conn = get_db_connection()

    try:

        materials = conn.execute("""
            SELECT materials.id,
                   materials.filename,
                   courses.name AS course_name
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
            ORDER BY materials.id DESC
        """, (user_id,)).fetchall()

        if request.method == "POST":

            check_flashcard_csrf()

            material_id = request.form.get(
                "material_id", type=int
            )

            card_count = request.form.get(
                "card_count", 10, type=int
            )

        else:

            material_id = request.args.get(
                "material_id", type=int
            )

            card_count = request.args.get(
                "card_count", 10, type=int
            )

        if card_count not in ALLOWED_COUNTS:

            card_count = 10

        if material_id is None and materials:

            material_id = materials[0]["id"]

        selected_material = None

        if material_id is not None:

            selected_material = conn.execute("""
                SELECT materials.id,
                       materials.filename,
                       materials.content,
                       courses.name AS course_name
                FROM materials
                JOIN courses
                    ON courses.id = materials.course_id
                WHERE materials.id = ?
                AND courses.user_id = ?
            """, (
                material_id,
                user_id
            )).fetchone()

            if not selected_material:

                abort(404)

        # GENERATE CARDS

        if request.method == "POST":

            if not selected_material:

                flash(
                    "Please select a study material.",
                    "error"
                )

                return redirect(url_for(
                    "flashcards.flashcards_home"
                ))

            try:

                generated_cards = generate_flashcards(
                    selected_material["content"],
                    max_cards=card_count
                )

                for card in generated_cards:

                    conn.execute("""
                        INSERT OR IGNORE INTO flashcards
                        (
                            material_id,
                            question,
                            answer,
                            mastered
                        )
                        VALUES (?, ?, ?, 0)
                    """, (
                        material_id,
                        card["question"],
                        card["answer"]
                    ))

                conn.commit()

                available_count = conn.execute("""
                    SELECT COUNT(*)
                    FROM flashcards
                    WHERE material_id = ?
                """, (material_id,)).fetchone()[0]

                if available_count == 0:

                    flash(
                        "No suitable flashcards could be generated.",
                        "error"
                    )

                elif available_count < card_count:

                    flash(
                        f"{available_count} of {card_count} "
                        "requested flashcards are available.",
                        "error"
                    )

                else:

                    flash(
                        f"Your {card_count} flashcards are ready!",
                        "success"
                    )

            except Exception as error:

                conn.rollback()

                current_app.logger.warning(
                    "Flashcard generation failed: %s",
                    type(error).__name__
                )

                flash(
                    "Flashcards could not be generated.",
                    "error"
                )

            return redirect(url_for(
                "flashcards.flashcards_home",
                material_id=material_id,
                card_count=card_count
            ))

        # LOAD SAVED CARDS

        cards = []

        if selected_material:

            rows = conn.execute("""
                SELECT id,
                       question,
                       answer,
                       mastered
                FROM flashcards
                WHERE material_id = ?
                ORDER BY id ASC
                LIMIT ?
            """, (
                material_id,
                card_count
            )).fetchall()

            cards = [
                dict(row)
                for row in rows
            ]

        return render_template(
            "flashcards.html",
            name=session["user_name"],
            materials=materials,
            selected_material=selected_material,
            cards=cards,
            card_count=card_count
        )

    finally:

        conn.close()


# SAVE FLASHCARD PROGRESS

@flashcards_bp.route(
    "/flashcards/<int:card_id>/progress",
    methods=["POST"]
)
def save_flashcard_progress(card_id):

    if "user_id" not in session:

        return jsonify({
            "success": False
        }), 401

    check_flashcard_csrf()

    mastered = request.form.get(
        "mastered", type=int
    )

    if mastered not in [0, 1]:

        abort(400)

    conn = get_db_connection()

    try:

        card = conn.execute("""
            SELECT flashcards.id
            FROM flashcards
            JOIN materials
                ON materials.id = flashcards.material_id
            JOIN courses
                ON courses.id = materials.course_id
            WHERE flashcards.id = ?
            AND courses.user_id = ?
        """, (
            card_id,
            session["user_id"]
        )).fetchone()

        if not card:

            abort(404)

        conn.execute("""
            UPDATE flashcards
            SET mastered = ?
            WHERE id = ?
        """, (
            mastered,
            card_id
        ))

        conn.commit()

        return jsonify({
            "success": True,
            "mastered": mastered
        })

    finally:

        conn.close()


# DASHBOARD CARD COUNT

@flashcards_bp.app_context_processor
def flashcard_dashboard_count():

    if "user_id" not in session:

        return {"flashcard_count": 0}

    if request.endpoint != "dashboard":

        return {}

    conn = get_db_connection()

    try:

        count = conn.execute("""
            SELECT COUNT(*)
            FROM flashcards
            JOIN materials
                ON materials.id = flashcards.material_id
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
        """, (
            session["user_id"],
        )).fetchone()[0]

        return {
            "flashcard_count": count
        }

    finally:

        conn.close()
