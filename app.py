import os
import random
import re
import secrets
import sqlite3
import json
import pymupdf

from collections import Counter
from io import BytesIO
from dotenv import load_dotenv

load_dotenv()

from werkzeug.utils import secure_filename

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    abort,
    send_file,
    Response,
    Blueprint,
    jsonify
)

from ai_service import (
    generate_summary,
    answer_question,
    generate_quiz
)

from database import (
    get_db_connection,
    init_db
)

from planner_routes import (
    planner_bp,
    init_study_planner
)


# ==========================================
# APPLICATION CONFIGURATION
# ==========================================

app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024
app.config["MAX_FORM_MEMORY_SIZE"] = 2 * 1024 * 1024
app.config["MAX_FORM_PARTS"] = 1000

app.secret_key = (
    os.environ.get("SECRET_KEY")
    or secrets.token_hex(32)
)

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

init_db()


# ==========================================
# CSRF SECURITY
# ==========================================

def csrf_token():

    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)

    return session["csrf_token"]


app.jinja_env.globals["csrf_token"] = csrf_token


def check_csrf():

    token = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")

    if (
        not token
        or not expected
        or not secrets.compare_digest(token, expected)
    ):

        abort(
            400,
            description="Invalid security token. Refresh the page."
        )


# ==========================================
# STUDY TRACKER DATABASE
# ==========================================

def init_study_tracker():

    conn = get_db_connection()

    try:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS study_topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                course_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (course_id)
                    REFERENCES courses(id)
                    ON DELETE CASCADE
            )
        """)

        conn.commit()

    finally:
        conn.close()


init_study_tracker()


# ==========================================
# FLASHCARDS DATABASE
# ==========================================

flashcards_bp = Blueprint("flashcards", __name__)

ALLOWED_COUNTS = (5, 10, 15, 20, 30)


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


# ==========================================
# AUTOMATIC FLASHCARD GENERATOR
# ==========================================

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

        key = question.casefold()

        if not question or not answer:
            return False

        if key in seen:
            return False

        if len(cards) >= max_cards:
            return False

        seen.add(key)

        cards.append({
            "question": question,
            "answer": answer
        })

        return True

    # Remove slide numbering

    text = re.sub(
        r"(?im)^[ \t]*(?:slide|page|slayt|sayfa)"
        r"[ \t]*\d+[ \t]*[:.\-–—]?[ \t]*",
        "",
        content or ""
    )

    lines = [
        re.sub(r"\s+", " ", line).strip(" •–-")
        for line in text.splitlines()
    ]

    # Definition cards

    for line in lines:

        match = re.match(
            r"^(.{2,70}?)\s+"
            r"(?:is defined as|refers to|is|are|means)\s+"
            r"(.{10,500})$",
            line,
            re.IGNORECASE
        )

        if match:

            term, definition = match.groups()

            if (
                len(term.split()) <= 8
                and term.casefold() not in used_terms
            ):

                if add_card(
                    "Define: " + term,
                    definition
                ):

                    used_terms.add(term.casefold())

        if len(cards) >= max_cards:
            return cards

    # Explanation cards

    for line in lines:

        if ":" not in line:
            continue

        if re.search(r"https?://|www\.|@", line):
            continue

        term, definition = (
            part.strip()
            for part in line.split(":", 1)
        )

        if (
            2 <= len(term) <= 70
            and 20 <= len(definition) <= 500
            and len(term.split()) <= 8
            and any(c.isalpha() for c in term)
            and term.casefold() not in used_terms
        ):

            if add_card(
                "Explain: " + term,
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

    used_answers = set()
    used_sentences = set()

    sentences = re.split(
        r"(?<=[.!?])\s+",
        re.sub(r"\s+", " ", text).strip()
    ) + lines

    for sentence in sentences:

        sentence = sentence.strip(" •–-")

        if not 45 <= len(sentence) <= 300:
            continue

        if sentence.casefold() in used_sentences:
            continue

        if re.search(r"https?://|www\.|@", sentence):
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


# ==========================================
# FLASHCARDS PAGE
# ==========================================

@flashcards_bp.route(
    "/flashcards",
    methods=["GET", "POST"]
)
def flashcards_home():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        check_csrf()

    fields = (
        request.form
        if request.method == "POST"
        else request.args
    )

    material_id = fields.get(
        "material_id",
        type=int
    )

    card_count = fields.get(
        "card_count",
        10,
        type=int
    )

    if card_count not in ALLOWED_COUNTS:
        card_count = 10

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
        """, (
            session["user_id"],
        )).fetchall()

        if (
            material_id is None
            and materials
            and request.method == "GET"
        ):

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
                session["user_id"]
            )).fetchone()

            if selected_material is None:
                abort(404)

        # Generate flashcards

        if request.method == "POST":

            if selected_material is None:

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
                """, (
                    material_id,
                )).fetchone()[0]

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

                app.logger.warning(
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

        # Load saved flashcards

        cards = []

        if selected_material is not None:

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


# ==========================================
# SAVE FLASHCARD PROGRESS
# ==========================================

@flashcards_bp.route(
    "/flashcards/<int:card_id>/progress",
    methods=["POST"]
)
def save_flashcard_progress(card_id):

    if "user_id" not in session:

        return jsonify({
            "success": False
        }), 401

    check_csrf()

    mastered = request.form.get(
        "mastered",
        type=int
    )

    if mastered not in (0, 1):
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

        if card is None:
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


# ==========================================
# FLASHCARDS INITIALIZATION
# ==========================================

init_flashcards()

app.register_blueprint(flashcards_bp)


# ==========================================
# STUDY PLANNER INITIALIZATION
# ==========================================

init_study_planner()

app.register_blueprint(planner_bp)


# ==========================================
# NORMALIZE TOPIC TITLES
# ==========================================

def normalize_topic(text):

    text = re.sub(
        r"\s+",
        " ",
        str(text or "")
    ).strip()

    # Remove slide numbers

    text = re.sub(
        r"^(?:slide|page|slayt|sayfa)\s*"
        r"\d+\s*[:.\-–—]?\s*",
        "",
        text,
        flags=re.IGNORECASE
    )

    # Remove numbered headings

    text = re.sub(
        r"^\d+(?:\.\d+)*[.)]?\s+",
        "",
        text
    )

    # Remove continuation labels

    text = re.sub(
        r"\s*\((?:continued|cont\.?|devam)\)\s*$",
        "",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(
        r"\s*[-–—:]\s*(?:continued|cont\.?|devam)\s*$",
        "",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(
        r"\s+continued\s*$",
        "",
        text,
        flags=re.IGNORECASE
    )

    return text.strip(" •–-:;")


# ==========================================
# AUTOMATIC TOPIC EXTRACTION
# ==========================================

def extract_topics(
    content,
    pdf_data=None,
    max_topics=40
):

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
        "sorular"
    }

    def add_topic(text):

        if len(topics) >= max_topics:
            return

        text = normalize_topic(text)

        if len(text) < 3 or len(text) > 120:
            return

        if len(text.split()) > 12:
            return

        if not any(
            char.isalpha()
            for char in text
        ):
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

            with pymupdf.open(
                stream=pdf_data,
                filetype="pdf"
            ) as document:

                for item in document.get_toc():

                    add_topic(item[1])

                # Detect headings using font size

                if not topics:

                    for page in document:

                        lines = []
                        font_sizes = Counter()

                        blocks = page.get_text(
                            "dict"
                        )["blocks"]

                        for block in blocks:

                            for line in block.get(
                                "lines", []
                            ):

                                spans = line.get(
                                    "spans", []
                                )

                                if not spans:
                                    continue

                                text = " ".join(
                                    span["text"]
                                    for span in spans
                                ).strip()

                                if not text:
                                    continue

                                size = max(
                                    span["size"]
                                    for span in spans
                                )

                                bold = any(
                                    "bold" in span["font"].lower()
                                    or bool(
                                        span.get("flags", 0) & 16
                                    )
                                    for span in spans
                                )

                                font_sizes[
                                    round(size, 1)
                                ] += len(text)

                                lines.append(
                                    (text, size, bold)
                                )

                        if not font_sizes:
                            continue

                        normal_size = (
                            font_sizes.most_common(1)[0][0]
                        )

                        for text, size, bold in lines:

                            if size >= normal_size * 1.15:

                                add_topic(text)

                            elif (
                                bold
                                and size >= normal_size
                            ):

                                add_topic(text)

                        if len(topics) >= max_topics:
                            break

        except Exception as error:

            app.logger.warning(
                "Topic extraction failed: %s",
                type(error).__name__
            )

    # Fallback text extraction

    if len(topics) < 3:

        for line in (content or "").splitlines():

            line = line.strip()

            if not line:
                continue

            if (
                re.match(
                    r"^(slide|page|slayt|sayfa)\s*\d+",
                    line,
                    flags=re.IGNORECASE
                )
                or line.isupper()
                or line.endswith(":")
                or re.match(
                    r"^\d+(?:\.\d+)*[.)]?\s+",
                    line
                )
            ):

                add_topic(line)

            if len(topics) >= max_topics:
                break

    print(
        f"Extracted {len(topics)} unique topics.",
        flush=True
    )

    return topics


# ==========================================
# CLEAN DUPLICATE STUDY TOPICS
# ==========================================

def clean_duplicate_topics():

    conn = get_db_connection()

    try:

        topics = conn.execute("""
            SELECT *
            FROM study_topics
            ORDER BY id ASC
        """).fetchall()

        seen = {}
        removed_count = 0

        for topic in topics:

            title = normalize_topic(
                topic["title"]
            )

            if not title:
                continue

            key = (
                topic["course_id"],
                title.casefold()
            )

            if key in seen:

                original_id = seen[key]

                if topic["completed"]:

                    conn.execute("""
                        UPDATE study_topics
                        SET completed = 1
                        WHERE id = ?
                    """, (
                        original_id,
                    ))

                conn.execute("""
                    DELETE FROM study_topics
                    WHERE id = ?
                """, (
                    topic["id"],
                ))

                removed_count += 1

            else:

                seen[key] = topic["id"]

                conn.execute("""
                    UPDATE study_topics
                    SET title = ?
                    WHERE id = ?
                """, (
                    title,
                    topic["id"]
                ))

        conn.commit()

        print(
            f"Removed {removed_count} duplicate study topics.",
            flush=True
        )

    except Exception:

        conn.rollback()

        raise

    finally:
        conn.close()


# ==========================================
# HOME PAGE
# ==========================================

@app.route("/")
def home():

    return render_template(
        "index.html"
    )


# ==========================================
# REGISTER
# ==========================================

@app.route(
    "/register",
    methods=["GET", "POST"]
)
def register():

    if request.method == "POST":

        check_csrf()

        name = request.form.get(
            "name", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        )

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if not name or not email or not password:

            flash(
                "Please fill in all fields.",
                "error"
            )

            return redirect(
                url_for("register")
            )

        if (
            "@" not in email
            or len(email) > 254
            or len(name) > 100
        ):

            flash(
                "Please enter valid account information.",
                "error"
            )

            return redirect(
                url_for("register")
            )

        if len(password) < 8 or len(password) > 128:

            flash(
                "Password must be between 8 and 128 characters.",
                "error"
            )

            return redirect(
                url_for("register")
            )

        if password != confirm_password:

            flash(
                "Passwords do not match.",
                "error"
            )

            return redirect(
                url_for("register")
            )

        hashed_password = generate_password_hash(
            password,
            method="pbkdf2:sha256:600000"
        )

        conn = get_db_connection()

        try:

            conn.execute("""
                INSERT INTO users
                (
                    name,
                    email,
                    password
                )
                VALUES (?, ?, ?)
            """, (
                name,
                email,
                hashed_password
            ))

            conn.commit()

        except sqlite3.IntegrityError:

            flash(
                "This email is already registered.",
                "error"
            )

            return redirect(
                url_for("register")
            )

        finally:
            conn.close()

        flash(
            "Account created successfully! Please sign in.",
            "success"
        )

        return redirect(
            url_for("login")
        )

    return render_template(
        "register.html"
    )


# ==========================================
# LOGIN
# ==========================================

@app.route(
    "/login",
    methods=["GET", "POST"]
)
def login():

    if request.method == "POST":

        check_csrf()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        )

        conn = get_db_connection()

        user = conn.execute("""
            SELECT *
            FROM users
            WHERE email = ?
        """, (
            email,
        )).fetchone()

        conn.close()

        if user and check_password_hash(
            user["password"],
            password
        ):

            session.clear()

            session["user_id"] = user["id"]
            session["user_name"] = user["name"]

            return redirect(
                url_for("dashboard")
            )

        flash(
            "Incorrect email or password.",
            "error"
        )

    return render_template(
        "login.html"
    )


# ==========================================
# LOGOUT
# ==========================================

@app.route(
    "/logout",
    methods=["POST"]
)
def logout():

    check_csrf()

    session.clear()

    return redirect(
        url_for("login")
    )


# ==========================================
# DASHBOARD
# ==========================================

@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    user_id = session["user_id"]

    conn = get_db_connection()

    try:

        # Total courses

        course_count = conn.execute("""
            SELECT COUNT(*)
            FROM courses
            WHERE user_id = ?
        """, (
            user_id,
        )).fetchone()[0]

        # Completed quizzes

        completed_quiz_count = conn.execute("""
            SELECT COUNT(*)
            FROM quizzes
            JOIN materials
                ON materials.id = quizzes.material_id
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
            AND quizzes.completed = 1
        """, (
            user_id,
        )).fetchone()[0]

        # Total study topics

        total_topic_count = conn.execute("""
            SELECT COUNT(*)
            FROM study_topics
            JOIN courses
                ON courses.id = study_topics.course_id
            WHERE courses.user_id = ?
        """, (
            user_id,
        )).fetchone()[0]

        # Completed study topics

        completed_topic_count = conn.execute("""
            SELECT COUNT(*)
            FROM study_topics
            JOIN courses
                ON courses.id = study_topics.course_id
            WHERE courses.user_id = ?
            AND study_topics.completed = 1
        """, (
            user_id,
        )).fetchone()[0]

        # Total flashcards

        flashcard_count = conn.execute("""
            SELECT COUNT(*)
            FROM flashcards
            JOIN materials
                ON materials.id = flashcards.material_id
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
        """, (
            user_id,
        )).fetchone()[0]

        # Mastered flashcards

        mastered_flashcard_count = conn.execute("""
            SELECT COUNT(*)
            FROM flashcards
            JOIN materials
                ON materials.id = flashcards.material_id
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
            AND flashcards.mastered = 1
        """, (
            user_id,
        )).fetchone()[0]

        # Total study plans

        study_plan_count = conn.execute("""
            SELECT COUNT(*)
            FROM study_plans
            JOIN courses
                ON courses.id = study_plans.course_id
            WHERE courses.user_id = ?
        """, (
            user_id,
        )).fetchone()[0]

        # Total study sessions

        total_session_count = conn.execute("""
            SELECT COUNT(*)
            FROM study_plan_tasks
            JOIN study_plans
                ON study_plans.id = study_plan_tasks.plan_id
            JOIN courses
                ON courses.id = study_plans.course_id
            WHERE courses.user_id = ?
        """, (
            user_id,
        )).fetchone()[0]

        # Completed study sessions

        completed_session_count = conn.execute("""
            SELECT COUNT(*)
            FROM study_plan_tasks
            JOIN study_plans
                ON study_plans.id = study_plan_tasks.plan_id
            JOIN courses
                ON courses.id = study_plans.course_id
            WHERE courses.user_id = ?
            AND study_plan_tasks.completed = 1
        """, (
            user_id,
        )).fetchone()[0]

        next_study_task = conn.execute("""
            SELECT task.plan_id,
                   task.title,
                   task.study_date,
                   task.duration,
                   courses.name AS course_name
            FROM study_plan_tasks AS task
            JOIN study_plans ON study_plans.id = task.plan_id
            JOIN courses ON courses.id = study_plans.course_id
            WHERE courses.user_id = ?
              AND task.completed = 0
            ORDER BY task.study_date, task.id
            LIMIT 1
        """, (user_id,)).fetchone()

        next_quiz_review = get_next_quiz_review(conn, user_id)

    finally:
        conn.close()

    study_progress = round(
        completed_topic_count
        / total_topic_count
        * 100
    ) if total_topic_count else 0

    planner_progress = round(
        completed_session_count
        / total_session_count
        * 100
    ) if total_session_count else 0

    return render_template(
        "dashboard.html",
        name=session["user_name"],
        course_count=course_count,
        completed_quiz_count=completed_quiz_count,
        total_topic_count=total_topic_count,
        completed_topic_count=completed_topic_count,
        study_progress=study_progress,
        flashcard_count=flashcard_count,
        mastered_flashcard_count=mastered_flashcard_count,
        study_plan_count=study_plan_count,
        total_session_count=total_session_count,
        completed_session_count=completed_session_count,
        planner_progress=planner_progress,
        next_study_task=next_study_task,
        next_quiz_review=next_quiz_review,
    )


# ==========================================
# MY COURSES
# ==========================================

@app.route(
    "/courses",
    methods=["GET", "POST"]
)
def courses():

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    if request.method == "POST":

        check_csrf()

        name = request.form.get(
            "name", ""
        ).strip()

        code = request.form.get(
            "code", ""
        ).strip()

        description = request.form.get(
            "description", ""
        ).strip()

        if not name or not code:

            flash(
                "Course name and code are required.",
                "error"
            )

            return redirect(
                url_for("courses")
            )

        if (
            len(name) > 100
            or len(code) > 30
            or len(description) > 500
        ):

            flash(
                "Course information is too long.",
                "error"
            )

            return redirect(
                url_for("courses")
            )

        conn = get_db_connection()

        try:

            conn.execute("""
                INSERT INTO courses
                (
                    user_id,
                    name,
                    code,
                    description
                )
                VALUES (?, ?, ?, ?)
            """, (
                session["user_id"],
                name,
                code,
                description
            ))

            conn.commit()

        finally:
            conn.close()

        flash(
            "Course added successfully!",
            "success"
        )

        return redirect(
            url_for("courses")
        )

    conn = get_db_connection()

    user_courses = conn.execute("""
        SELECT courses.*,
        (
            SELECT COUNT(*)
            FROM materials
            WHERE materials.course_id = courses.id
        ) AS material_count
        FROM courses
        WHERE user_id = ?
        ORDER BY id DESC
    """, (
        session["user_id"],
    )).fetchall()

    conn.close()

    return render_template(
        "courses.html",
        courses=user_courses,
        name=session["user_name"]
    )


# ==========================================
# DELETE COURSE
# ==========================================

@app.route(
    "/courses/delete/<int:course_id>",
    methods=["POST"]
)
def delete_course(course_id):

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    check_csrf()

    conn = get_db_connection()

    try:

        result = conn.execute("""
            DELETE FROM courses
            WHERE id = ?
            AND user_id = ?
        """, (
            course_id,
            session["user_id"]
        ))

        deleted = result.rowcount

        conn.commit()

    finally:
        conn.close()

    if deleted:

        flash(
            "Course deleted successfully.",
            "success"
        )

    else:

        flash(
            "Course not found.",
            "error"
        )

    return redirect(
        url_for("courses")
    )


# ==========================================
# STUDY MATERIALS
# ==========================================

def save_course_material(course_id, filename, content, pdf_data, page_count):
    conn = get_db_connection()
    try:
        conn.execute("""
            INSERT INTO materials (course_id, filename, content, pdf_data, page_count)
            VALUES (?, ?, ?, ?, ?)
        """, (course_id, filename, content, pdf_data, page_count))
        conn.commit()
    finally:
        conn.close()


def save_written_note(course_id):
    title = request.form.get("note_title", "").strip()
    content = request.form.get("note_content", "")

    if not title:
        flash("Please enter a title for the note.", "error")
    elif len(title) > 100:
        flash("Note titles must be 100 characters or fewer.", "error")
    elif not content.strip():
        flash("Please enter some text for the note.", "error")
    elif len(content) > 100_000:
        flash("Notes must be 100,000 characters or fewer.", "error")
    else:
        # A text note has no PDF attachment or pages in the existing schema.
        save_course_material(course_id, title, content, b"", 0)
        flash("Written note saved successfully!", "success")

    return redirect(url_for("materials", course_id=course_id))


@app.route(
    "/courses/<int:course_id>/materials",
    methods=["GET", "POST"]
)
def materials(course_id):

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    conn = get_db_connection()

    course = conn.execute("""
        SELECT *
        FROM courses
        WHERE id = ?
        AND user_id = ?
    """, (
        course_id,
        session["user_id"]
    )).fetchone()

    conn.close()

    if not course:
        abort(404)

    if request.method == "POST":

        check_csrf()

        material_type = request.form.get("material_type", "pdf")
        if material_type == "text":
            return save_written_note(course_id)
        if material_type != "pdf":
            abort(400, description="Unsupported material type.")

        file = request.files.get(
            "pdf_file"
        )

        if not file or not file.filename:

            flash(
                "Please select a PDF file.",
                "error"
            )

            return redirect(url_for(
                "materials",
                course_id=course_id
            ))

        filename = secure_filename(
            file.filename
        )

        if not filename.lower().endswith(".pdf"):

            flash(
                "Only PDF files are allowed.",
                "error"
            )

            return redirect(url_for(
                "materials",
                course_id=course_id
            ))

        pdf_data = file.read()

        if not pdf_data:

            flash(
                "The selected PDF is empty.",
                "error"
            )

            return redirect(url_for(
                "materials",
                course_id=course_id
            ))

        if len(pdf_data) > 10 * 1024 * 1024:

            flash(
                "Maximum file size is 10 MB.",
                "error"
            )

            return redirect(url_for(
                "materials",
                course_id=course_id
            ))

        try:

            with pymupdf.open(
                stream=pdf_data,
                filetype="pdf"
            ) as document:

                if (
                    not document.is_pdf
                    or document.needs_pass
                ):

                    raise ValueError(
                        "Invalid or encrypted PDF"
                    )

                page_count = len(document)

                if page_count > 200:

                    raise ValueError(
                        "Maximum 200 pages allowed"
                    )

                text_parts = []
                total_length = 0

                for page in document:

                    page_text = page.get_text()

                    total_length += len(page_text)

                    if total_length > 500000:

                        raise ValueError(
                            "PDF text is too long"
                        )

                    text_parts.append(page_text)

                content = "\n".join(
                    text_parts
                )

        except Exception as error:

            app.logger.warning(
                "PDF processing failed: %s",
                type(error).__name__
            )

            flash(
                "The PDF could not be processed. "
                "Check the file format and size.",
                "error"
            )

            return redirect(url_for(
                "materials",
                course_id=course_id
            ))

        if not content.strip():

            flash(
                "No readable text was found in this PDF.",
                "error"
            )

            return redirect(url_for(
                "materials",
                course_id=course_id
            ))

        save_course_material(course_id, filename, content, pdf_data, page_count)

        flash(
            "PDF uploaded successfully!",
            "success"
        )

        return redirect(url_for(
            "materials",
            course_id=course_id
        ))

    conn = get_db_connection()

    course_materials = conn.execute("""
        SELECT id,
               filename,
               page_count,
               uploaded_at,
               CASE WHEN page_count = 0 THEN 'text' ELSE 'pdf' END AS material_type,
               content AS preview
        FROM materials
        WHERE course_id = ?
        ORDER BY id DESC
    """, (
        course_id,
    )).fetchall()

    conn.close()

    return render_template(
        "materials.html",
        course=course,
        materials=course_materials,
        name=session["user_name"]
    )


# ==========================================
# DELETE STUDY MATERIAL
# ==========================================

@app.route(
    "/materials/delete/<int:material_id>",
    methods=["POST"]
)
def delete_material(material_id):

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    check_csrf()

    conn = get_db_connection()

    try:

        material = conn.execute("""
            SELECT materials.id,
                   materials.course_id
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE materials.id = ?
            AND courses.user_id = ?
        """, (
            material_id,
            session["user_id"]
        )).fetchone()

        if not material:
            abort(404)

        course_id = material["course_id"]

        conn.execute("""
            DELETE FROM materials
            WHERE id = ?
        """, (
            material_id,
        ))

        conn.commit()

    finally:
        conn.close()

    flash(
        "Material deleted successfully.",
        "success"
    )

    return redirect(url_for(
        "materials",
        course_id=course_id
    ))


# ==========================================
# VIEW ORIGINAL MATERIAL
# ==========================================

@app.route(
    "/materials/view/<int:material_id>"
)
def view_material(material_id):

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    conn = get_db_connection()

    material = conn.execute("""
        SELECT materials.filename,
               materials.pdf_data,
               materials.page_count,
               materials.content
        FROM materials
        JOIN courses
            ON courses.id = materials.course_id
        WHERE materials.id = ?
        AND courses.user_id = ?
    """, (
        material_id,
        session["user_id"]
    )).fetchone()

    conn.close()

    if not material:
        abort(404)

    if material["page_count"] == 0:
        return Response(
            material["content"],
            mimetype="text/plain",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    return send_file(
        BytesIO(material["pdf_data"]),
        mimetype="application/pdf",
        as_attachment=False,
        download_name=material["filename"]
    )


# ==========================================
# GENERATE SUMMARY
# ==========================================

@app.route(
    "/materials/<int:material_id>/summary",
    methods=["GET", "POST"]
)
def summary(material_id):

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    conn = get_db_connection()

    material = conn.execute("""
        SELECT materials.id,
               materials.filename,
               materials.content,
               materials.page_count,
               materials.course_id,
               courses.name AS course_name
        FROM materials
        JOIN courses
            ON courses.id = materials.course_id
        WHERE materials.id = ?
        AND courses.user_id = ?
    """, (
        material_id,
        session["user_id"]
    )).fetchone()

    conn.close()

    if not material:
        abort(404)

    if request.method == "POST":

        check_csrf()

        language = request.form.get(
            "language",
            "English"
        )

        if language not in [
            "English",
            "Turkish"
        ]:

            language = "English"

        try:

            content = (material["content"] or "").strip()

            if not content:
                flash(
                    "The study material is empty.",
                    "error"
                )
                return redirect(url_for(
                    "summary",
                    material_id=material_id
                ))

            if len(content) > 100000:

                flash(
                    "This document is too long for a single summary.",
                    "error"
                )

                return redirect(url_for(
                    "summary",
                    material_id=material_id
                ))

            result = generate_summary(
                content,
                language
            )

            if not result or not result.strip():

                raise ValueError(
                    "Empty AI response"
                )

            conn = get_db_connection()

            try:

                conn.execute("""
                    INSERT INTO summaries
                    (
                        material_id,
                        language,
                        content
                    )
                    VALUES (?, ?, ?)
                """, (
                    material_id,
                    language,
                    result
                ))

                conn.commit()

            finally:
                conn.close()

            flash(
                "Summary generated successfully!",
                "success"
            )

        except Exception as error:

            app.logger.warning(
                "Summary generation failed: %s",
                type(error).__name__
            )

            flash(
                "AI service is temporarily unavailable. "
                "Please try again later.",
                "error"
            )

        return redirect(url_for(
            "summary",
            material_id=material_id
        ))

    conn = get_db_connection()

    saved_summaries = conn.execute("""
        SELECT *
        FROM summaries
        WHERE material_id = ?
        ORDER BY id DESC
    """, (
        material_id,
    )).fetchall()

    conn.close()

    return render_template(
        "summary.html",
        material=material,
        summaries=saved_summaries,
        name=session["user_name"]
    )


# ==========================================
# SUMMARIES HOME
# ==========================================

@app.route("/summaries")
def summaries_home():

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    conn = get_db_connection()

    try:

        user_materials = conn.execute("""
            SELECT materials.id,
                   materials.filename,
                   materials.page_count,
                   courses.name AS course_name,
                   (
                       SELECT COUNT(*)
                       FROM summaries
                       WHERE summaries.material_id = materials.id
                   ) AS summary_count
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
            ORDER BY materials.id DESC
        """, (
            session["user_id"],
        )).fetchall()

        saved_summaries = conn.execute("""
            SELECT summaries.*,
                   materials.filename,
                   courses.name AS course_name
            FROM summaries
            JOIN materials
                ON materials.id = summaries.material_id
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
            ORDER BY summaries.id DESC
        """, (
            session["user_id"],
        )).fetchall()

    finally:
        conn.close()

    return render_template(
        "summaries.html",
        materials=user_materials,
        summaries=saved_summaries,
        name=session["user_name"]
    )


# ==========================================
# AI ASSISTANT HOME
# ==========================================

@app.route("/assistant")
def assistant_home():

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    conn = get_db_connection()

    user_materials = conn.execute("""
        SELECT materials.id,
               materials.filename,
               materials.page_count,
               courses.name AS course_name
        FROM materials
        JOIN courses
            ON courses.id = materials.course_id
        WHERE courses.user_id = ?
        ORDER BY materials.id DESC
    """, (
        session["user_id"],
    )).fetchall()

    conn.close()

    return render_template(
        "assistant.html",
        material=None,
        materials=user_materials,
        messages=[],
        name=session["user_name"]
    )


# ==========================================
# AI ASSISTANT CHAT
# ==========================================

@app.route(
    "/assistant/<int:material_id>",
    methods=["GET", "POST"]
)
def assistant(material_id):

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    conn = get_db_connection()

    try:

        material = conn.execute("""
            SELECT materials.id,
                   materials.filename,
                   materials.content,
                   materials.page_count,
                   materials.course_id,
                   courses.name AS course_name
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE materials.id = ?
            AND courses.user_id = ?
        """, (
            material_id,
            session["user_id"]
        )).fetchone()

        if not material:
            abort(404)

        messages = conn.execute("""
            SELECT *
            FROM chat_history
            WHERE material_id = ?
            ORDER BY id ASC
        """, (
            material_id,
        )).fetchall()

        user_materials = conn.execute("""
            SELECT materials.id,
                   materials.filename,
                   materials.page_count,
                   courses.name AS course_name
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
            ORDER BY materials.id DESC
        """, (
            session["user_id"],
        )).fetchall()

    finally:
        conn.close()

    if request.method == "POST":

        check_csrf()

        question = request.form.get(
            "question", ""
        ).strip()

        language = request.form.get(
            "language",
            "English"
        )

        if language not in [
            "English",
            "Turkish"
        ]:

            language = "English"

        if not question:

            flash(
                "Please enter a question.",
                "error"
            )

            return redirect(url_for(
                "assistant",
                material_id=material_id
            ))

        if len(question) > 2000:

            flash(
                "Your question is too long.",
                "error"
            )

            return redirect(url_for(
                "assistant",
                material_id=material_id
            ))

        if len(material["content"]) > 100000:

            flash(
                "This document is too long for AI processing.",
                "error"
            )

            return redirect(url_for(
                "assistant",
                material_id=material_id
            ))

        history = ""

        for message in messages[-5:]:

            history += (
                f"Student: {message['question']}\n"
                f"Assistant: {message['answer']}\n"
            )

        try:

            answer = answer_question(
                material["content"],
                question,
                language,
                history[-20000:]
            )

            if not answer or not answer.strip():

                raise ValueError(
                    "Empty AI response"
                )

            conn = get_db_connection()

            try:

                conn.execute("""
                    INSERT INTO chat_history
                    (
                        material_id,
                        question,
                        answer,
                        language
                    )
                    VALUES (?, ?, ?, ?)
                """, (
                    material_id,
                    question,
                    answer,
                    language
                ))

                conn.commit()

            finally:
                conn.close()

        except Exception as error:

            app.logger.warning(
                "AI assistant error: %s",
                type(error).__name__
            )

            flash(
                "AI service is temporarily unavailable. "
                "Please try again later.",
                "error"
            )

        return redirect(url_for(
            "assistant",
            material_id=material_id
        ))

    return render_template(
        "assistant.html",
        material=material,
        materials=user_materials,
        messages=messages,
        name=session["user_name"]
    )


# ==========================================
# CLEAR CHAT HISTORY
# ==========================================

@app.route(
    "/assistant/<int:material_id>/clear",
    methods=["POST"]
)
def clear_chat(material_id):

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    check_csrf()

    conn = get_db_connection()

    try:

        material = conn.execute("""
            SELECT materials.id
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE materials.id = ?
            AND courses.user_id = ?
        """, (
            material_id,
            session["user_id"]
        )).fetchone()

        if not material:
            abort(404)

        conn.execute("""
            DELETE FROM chat_history
            WHERE material_id = ?
        """, (
            material_id,
        ))

        conn.commit()

    finally:
        conn.close()

    flash(
        "Chat history cleared.",
        "success"
    )

    return redirect(url_for(
        "assistant",
        material_id=material_id
    ))


# ==========================================
# QUICK PRACTICE
# ==========================================

@app.route(
    "/quizzes",
    methods=["GET", "POST"]
)
def quizzes_home():

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    if request.method == "POST":

        check_csrf()

        material_id = request.form.get(
            "material_id",
            type=int
        )

        count = request.form.get(
            "question_count",
            5,
            type=int
        )

        difficulty = request.form.get(
            "difficulty",
            "Medium"
        )

        language = request.form.get(
            "language",
            "English"
        )

        if count not in [5, 10, 15, 20]:

            count = 5

        if difficulty not in [
            "Easy",
            "Medium",
            "Hard"
        ]:

            difficulty = "Medium"

        if language not in [
            "English",
            "Turkish"
        ]:

            language = "English"

        conn = get_db_connection()

        material = conn.execute("""
            SELECT materials.*
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE materials.id = ?
            AND courses.user_id = ?
        """, (
            material_id,
            session["user_id"]
        )).fetchone()

        conn.close()

        if not material:

            flash(
                "Please select a valid document.",
                "error"
            )

            return redirect(
                url_for("quizzes_home")
            )

        if len(material["content"]) > 100000:

            flash(
                "This document is too long.",
                "error"
            )

            return redirect(
                url_for("quizzes_home")
            )

        max_gen_attempts = 3
        questions = None
        last_error = None

        for attempt in range(1, max_gen_attempts + 1):
            try:
                candidate = generate_quiz(
                    material["content"],
                    count,
                    difficulty,
                    language
                )

                if not isinstance(candidate, list) or not candidate:
                    raise ValueError("Invalid quiz structure")

                validated_questions = []
                for item in candidate:
                    if not isinstance(item, dict):
                        raise ValueError("Invalid question item")

                    q_text = item.get("question")
                    options = item.get("options")
                    correct_idx = item.get("correct_index")

                    if not isinstance(q_text, str) or not q_text.strip():
                        raise ValueError("Missing question text")

                    if (
                        not isinstance(options, list)
                        or len(options) != 4
                        or not all(isinstance(opt, str) and opt.strip() for opt in options)
                        or len({opt.strip().casefold() for opt in options}) != 4
                    ):
                        raise ValueError("Invalid options list")

                    if (
                        isinstance(correct_idx, bool)
                        or not isinstance(correct_idx, int)
                        or not (0 <= correct_idx < len(options))
                    ):
                        raise ValueError("Invalid correct_index")

                    validated_questions.append({
                        "question": q_text.strip(),
                        "options": [opt.strip() for opt in options],
                        "correct_index": correct_idx,
                        "explanation": str(item.get("explanation") or "").strip()
                    })

                questions = validated_questions
                break

            except Exception as error:
                last_error = error
                app.logger.warning(
                    "Quiz generation attempt %d/%d failed: %s",
                    attempt,
                    max_gen_attempts,
                    type(error).__name__
                )

        if not questions:
            app.logger.warning(
                "Quiz generation exhausted after %d attempts: %s",
                max_gen_attempts,
                type(last_error).__name__ if last_error else "Unknown"
            )
            flash(
                "Quiz could not be generated after multiple attempts. "
                "Please try again.",
                "error"
            )
            return redirect(
                url_for("quizzes_home")
            )

        conn = get_db_connection()

        try:

            cursor = conn.execute("""
                INSERT INTO quizzes
                (
                    material_id,
                    language,
                    difficulty,
                    question_count,
                    questions
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                material_id,
                language,
                difficulty,
                len(questions),
                json.dumps(
                    questions,
                    ensure_ascii=False
                )
            ))

            quiz_id = cursor.lastrowid

            conn.commit()

        finally:
            conn.close()

        return redirect(url_for(
            "take_quiz",
            quiz_id=quiz_id
        ))

    conn = get_db_connection()

    try:

        user_materials = conn.execute("""
            SELECT materials.id,
                   materials.filename,
                   materials.page_count,
                   courses.name AS course_name
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
            ORDER BY materials.id DESC
        """, (
            session["user_id"],
        )).fetchall()

        quiz_history = conn.execute("""
            SELECT quizzes.id,
                   quizzes.language,
                   quizzes.difficulty,
                   quizzes.question_count,
                   quizzes.score,
                   quizzes.completed,
                   quizzes.created_at,
                   materials.filename,
                   review.source_quiz_id AS review_of
            FROM quizzes
            JOIN materials
                ON materials.id = quizzes.material_id
            JOIN courses
                ON courses.id = materials.course_id
            LEFT JOIN quiz_reviews AS review
                ON review.review_quiz_id = quizzes.id
            WHERE courses.user_id = ?
            ORDER BY quizzes.id DESC
        """, (
            session["user_id"],
        )).fetchall()

    finally:
        conn.close()

    return render_template(
        "quizzes.html",
        materials=user_materials,
        quizzes=quiz_history,
        selected_material=request.args.get(
            "material_id",
            type=int
        ),
        name=session["user_name"]
    )


# ==========================================
# GET USER QUIZ
# ==========================================

def get_user_quiz(quiz_id, conn=None):

    owns_connection = conn is None
    if owns_connection:
        conn = get_db_connection()

    try:

        return conn.execute("""
            SELECT quizzes.*,
                   materials.filename,
                   courses.name AS course_name,
                   previous_review.source_quiz_id AS review_of,
                   next_review.review_quiz_id AS focused_review_id
            FROM quizzes
            JOIN materials
                ON materials.id = quizzes.material_id
            JOIN courses
                ON courses.id = materials.course_id
            LEFT JOIN quiz_reviews AS previous_review
                ON previous_review.review_quiz_id = quizzes.id
            LEFT JOIN quiz_reviews AS next_review
                ON next_review.source_quiz_id = quizzes.id
            WHERE quizzes.id = ?
            AND courses.user_id = ?
        """, (
            quiz_id,
            session["user_id"]
        )).fetchone()

    finally:
        if owns_connection:
            conn.close()


# ==========================================
# TAKE QUIZ
# ==========================================

def calculate_quiz_percentage(score, total_questions):
    try:
        total = int(total_questions)
    except (TypeError, ValueError):
        return 0

    if total <= 0:
        return 0

    try:
        score_value = int(score)
    except (TypeError, ValueError):
        score_value = 0

    percentage = round(score_value * 100 / total)
    return max(0, min(100, percentage))


def _safe_json_list(raw_value):
    if not raw_value:
        return []

    try:
        parsed = json.loads(raw_value)
    except (TypeError, ValueError):
        return []

    return parsed if isinstance(parsed, list) else []


def _option_letters(count):
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return [
        letters[index] if index < len(letters) else str(index + 1)
        for index in range(count)
    ]


def build_quiz_results(quiz):
    questions = _safe_json_list(
        quiz["questions"]
    )

    answers = _safe_json_list(
        quiz["student_answers"]
    )

    results = []

    for index, question in enumerate(questions):

        if not isinstance(question, dict):
            question = {}

        options = question.get("options")
        if not isinstance(options, list):
            options = []
        options = [str(option) for option in options]

        correct_index = question.get("correct_index")
        if (
            isinstance(correct_index, int)
            and not isinstance(correct_index, bool)
            and 0 <= correct_index < len(options)
        ):
            correct = correct_index
        else:
            correct = -1

        raw_selected = answers[index] if index < len(answers) else -1
        if (
            isinstance(raw_selected, int)
            and not isinstance(raw_selected, bool)
            and 0 <= raw_selected < len(options)
        ):
            selected = raw_selected
        else:
            selected = -1

        is_unanswered = selected == -1

        results.append({

            "question": str(question.get("question") or ""),

            "options": options,

            "option_letters": _option_letters(len(options)),

            "selected": selected,

            "correct": correct,

            "explanation": str(question.get("explanation") or ""),

            "is_correct": (
                not is_unanswered
                and correct != -1
                and selected == correct
            ),

            "is_unanswered": is_unanswered

        })

    return results


def missed_quiz_questions(results):
    return [
        result for result in results
        if not result["is_correct"]
        and result["question"].strip()
        and result["correct"] >= 0
        and len(result["options"]) >= 2
        and len(set(result["options"])) == len(result["options"])
    ]


def get_next_quiz_review(conn, user_id):
    candidates = conn.execute("""
        SELECT quizzes.id, quizzes.questions, quizzes.student_answers,
               materials.filename, courses.name AS course_name,
               quiz_reviews.review_quiz_id
        FROM quizzes
        JOIN materials ON materials.id = quizzes.material_id
        JOIN courses ON courses.id = materials.course_id
        LEFT JOIN quiz_reviews ON quiz_reviews.source_quiz_id = quizzes.id
        LEFT JOIN quizzes AS review ON review.id = quiz_reviews.review_quiz_id
        WHERE courses.user_id = ?
          AND quizzes.completed = 1
          AND quizzes.score < quizzes.question_count
          AND (review.id IS NULL OR review.completed = 0)
        ORDER BY quizzes.id DESC
    """, (user_id,)).fetchall()

    for quiz in candidates:
        missed_count = len(missed_quiz_questions(build_quiz_results(quiz)))
        if missed_count:
            return {
                "id": quiz["id"],
                "filename": quiz["filename"],
                "course_name": quiz["course_name"],
                "review_id": quiz["review_quiz_id"],
                "missed_count": missed_count,
            }
    return None


def validate_and_score_quiz(questions, submitted_answers):
    if not questions or len(submitted_answers) != len(questions):
        return False, "Please answer all questions.", 0

    cleaned_answers = []
    score = 0

    for index, question in enumerate(questions):
        options = question.get("options", [])
        raw_val = submitted_answers[index]

        if raw_val is None or not isinstance(raw_val, int) or isinstance(raw_val, bool):
            return False, f"Question {index + 1} has an invalid answer format.", 0

        if raw_val < 0 or raw_val >= len(options):
            return False, f"Question {index + 1} has an invalid selection.", 0

        cleaned_answers.append(raw_val)
        if raw_val == question["correct_index"]:
            score += 1

    return True, cleaned_answers, score


@app.route(
    "/quizzes/<int:quiz_id>",
    methods=["GET", "POST"]
)
def take_quiz(quiz_id):

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    quiz = get_user_quiz(
        quiz_id
    )

    if not quiz:
        abort(404)

    if quiz["completed"]:

        return redirect(url_for(
            "quiz_result",
            quiz_id=quiz_id
        ))

    questions = json.loads(
        quiz["questions"]
    )

    if request.method == "POST":

        check_csrf()

        submitted_answers = [
            request.form.get(f"question_{index}", type=int)
            for index in range(len(questions))
        ]

        if any(answer is None for answer in submitted_answers):
            flash(
                "Please answer all questions.",
                "error"
            )
            return redirect(url_for(
                "take_quiz",
                quiz_id=quiz_id
            ))

        is_valid, result_or_msg, score = validate_and_score_quiz(
            questions,
            submitted_answers
        )

        if not is_valid:
            flash(
                result_or_msg,
                "error"
            )
            return redirect(url_for(
                "take_quiz",
                quiz_id=quiz_id
            ))

        conn = get_db_connection()

        try:

            conn.execute("""
                UPDATE quizzes
                SET student_answers = ?,
                    score = ?,
                    completed = 1
                WHERE id = ?
                AND completed = 0
            """, (
                json.dumps(result_or_msg),
                score,
                quiz_id
            ))

            conn.commit()

        finally:
            conn.close()

        return redirect(url_for(
            "quiz_result",
            quiz_id=quiz_id
        ))

    public_questions = [
        {
            "question": item["question"],
            "options": item["options"],
            "option_letters": _option_letters(len(item["options"]))
        }
        for item in questions
    ]

    return render_template(
        "quiz.html",
        quiz=quiz,
        questions=public_questions,
        name=session["user_name"]
    )


# ==========================================
# QUIZ RESULTS
# ==========================================

@app.route(
    "/quizzes/<int:quiz_id>/result"
)
def quiz_result(quiz_id):

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    quiz = get_user_quiz(
        quiz_id
    )

    if not quiz:
        abort(404)

    if not quiz["completed"]:

        return redirect(url_for(
            "take_quiz",
            quiz_id=quiz_id
        ))

    results = build_quiz_results(quiz)

    try:
        total_questions = int(quiz["question_count"])
    except (TypeError, ValueError):
        total_questions = 0

    if total_questions <= 0:
        total_questions = len(results)

    try:
        score = int(quiz["score"])
    except (TypeError, ValueError):
        score = 0

    percentage = calculate_quiz_percentage(
        score,
        total_questions
    )

    quiz_view = dict(quiz)
    quiz_view["score"] = score
    quiz_view["question_count"] = total_questions

    return render_template(
        "quiz_result.html",
        quiz=quiz_view,
        results=results,
        percentage=percentage,
        missed_count=len(missed_quiz_questions(results)),
        name=session["user_name"]
    )


@app.post("/quizzes/<int:quiz_id>/review")
def create_focused_review(quiz_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    check_csrf()
    conn = get_db_connection()
    try:
        # Create the quiz and its link as one transaction. Repeated requests
        # reuse the same review instead of creating duplicate attempts.
        conn.execute("BEGIN IMMEDIATE")
        quiz = get_user_quiz(quiz_id, conn)
        if not quiz:
            abort(404)
        if not quiz["completed"]:
            return redirect(url_for("take_quiz", quiz_id=quiz_id))
        if quiz["focused_review_id"] is not None:
            return redirect(url_for("take_quiz", quiz_id=quiz["focused_review_id"]))

        missed = missed_quiz_questions(build_quiz_results(quiz))
        if not missed:
            flash("There are no missed questions to review.", "success")
            return redirect(url_for("quiz_result", quiz_id=quiz_id))

        questions = []
        for result in missed:
            options = list(enumerate(result["options"]))
            random.shuffle(options)
            original_indexes, shuffled_options = zip(*options)
            questions.append({
                "question": result["question"],
                "options": list(shuffled_options),
                "correct_index": original_indexes.index(result["correct"]),
                "explanation": result["explanation"],
            })

        review_id = conn.execute("""
            INSERT INTO quizzes (material_id, language, difficulty, question_count, questions)
            VALUES (?, ?, ?, ?, ?)
        """, (quiz["material_id"], quiz["language"], quiz["difficulty"], len(questions),
              json.dumps(questions, ensure_ascii=False))).lastrowid
        conn.execute("""
            INSERT INTO quiz_reviews (source_quiz_id, review_quiz_id)
            VALUES (?, ?)
        """, (quiz_id, review_id))
        conn.commit()
    finally:
        conn.close()

    return redirect(url_for("take_quiz", quiz_id=review_id))


# ==========================================
# AUTOMATIC STUDY TRACKER
# ==========================================

@app.route(
    "/study-tracker",
    methods=["GET", "POST"]
)
def study_tracker():

    if "user_id" not in session:

        return redirect(
            url_for("login")
        )

    if request.method == "POST":

        check_csrf()

    conn = get_db_connection()

    try:

        courses = conn.execute("""
            SELECT *
            FROM courses
            WHERE user_id = ?
            ORDER BY id DESC
        """, (
            session["user_id"],
        )).fetchall()

        if request.method == "POST":

            course_id = request.form.get(
                "course_id",
                type=int
            )

        else:

            course_id = request.args.get(
                "course_id",
                type=int
            )

        if course_id is None and courses:

            course_id = courses[0]["id"]

        selected_course = next(
            (
                course
                for course in courses
                if course["id"] == course_id
            ),
            None
        )

        materials = []

        if selected_course:

            materials = conn.execute("""
                SELECT id,
                       filename,
                       page_count
                FROM materials
                WHERE course_id = ?
                ORDER BY id DESC
            """, (
                course_id,
            )).fetchall()

        # Process user actions

        if request.method == "POST":

            if selected_course is None:
                abort(404)

            action = request.form.get(
                "action"
            )

            # Extract topics

            if action == "extract":

                material_id = request.form.get(
                    "material_id",
                    type=int
                )

                material = conn.execute("""
                    SELECT *
                    FROM materials
                    WHERE id = ?
                    AND course_id = ?
                """, (
                    material_id,
                    course_id
                )).fetchone()

                if not material:

                    flash(
                        "Please select a valid PDF.",
                        "error"
                    )

                    return redirect(url_for(
                        "study_tracker",
                        course_id=course_id
                    ))

                try:

                    extracted_topics = extract_topics(
                        material["content"],
                        material["pdf_data"]
                    )

                    if not extracted_topics:

                        flash(
                            "No clear topic headings were found.",
                            "error"
                        )

                        return redirect(url_for(
                            "study_tracker",
                            course_id=course_id
                        ))

                    existing_topics = conn.execute("""
                        SELECT title
                        FROM study_topics
                        WHERE course_id = ?
                    """, (
                        course_id,
                    )).fetchall()

                    existing_titles = {
                        normalize_topic(
                            topic["title"]
                        ).casefold()
                        for topic in existing_topics
                    }

                    added_count = 0

                    for title in extracted_topics:

                        title = normalize_topic(
                            title
                        )

                        key = title.casefold()

                        if not title:
                            continue

                        if key in existing_titles:
                            continue

                        conn.execute("""
                            INSERT INTO study_topics
                            (
                                course_id,
                                title,
                                completed
                            )
                            VALUES (?, ?, 0)
                        """, (
                            course_id,
                            title
                        ))

                        existing_titles.add(key)

                        added_count += 1

                    conn.commit()

                    if added_count:

                        flash(
                            f"{added_count} unique topics "
                            "extracted successfully!",
                            "success"
                        )

                    else:

                        flash(
                            "All unique topics are already saved.",
                            "success"
                        )

                except Exception as error:

                    conn.rollback()

                    app.logger.warning(
                        "Topic extraction failed: %s",
                        type(error).__name__
                    )

                    flash(
                        "Topics could not be extracted.",
                        "error"
                    )

            # Mark topic as completed

            elif action == "toggle":

                topic_id = request.form.get(
                    "topic_id",
                    type=int
                )

                conn.execute("""
                    UPDATE study_topics
                    SET completed = 1 - completed
                    WHERE id = ?
                    AND course_id = ?
                """, (
                    topic_id,
                    course_id
                ))

                conn.commit()

            # Delete topic

            elif action == "delete":

                topic_id = request.form.get(
                    "topic_id",
                    type=int
                )

                conn.execute("""
                    DELETE FROM study_topics
                    WHERE id = ?
                    AND course_id = ?
                """, (
                    topic_id,
                    course_id
                ))

                conn.commit()

            else:
                abort(400)

            return redirect(url_for(
                "study_tracker",
                course_id=course_id
            ))

        # Load saved topics

        topics = []

        if selected_course:

            topics = conn.execute("""
                SELECT *
                FROM study_topics
                WHERE course_id = ?
                ORDER BY id ASC
            """, (
                course_id,
            )).fetchall()

        # Calculate progress

        total_topics = len(topics)

        completed_topics = sum(
            topic["completed"]
            for topic in topics
        )

        remaining_topics = (
            total_topics - completed_topics
        )

        progress = round(
            completed_topics
            / total_topics
            * 100
        ) if total_topics else 0

        return render_template(
            "study_tracker.html",
            name=session["user_name"],
            courses=courses,
            materials=materials,
            selected_course=selected_course,
            topics=topics,
            total_topics=total_topics,
            completed_topics=completed_topics,
            remaining_topics=remaining_topics,
            progress=progress
        )

    finally:
        conn.close()


# ==========================================
# ERROR HANDLERS
# ==========================================

@app.errorhandler(400)
def handle_bad_request(error):

    app.logger.warning(
        "Bad Request: %s",
        error.description
    )

    return (
        "Bad Request. Please refresh the page "
        "and try again.",
        400
    )


@app.errorhandler(413)
def file_too_large(error):

    return (
        "File is too large. Maximum PDF size is 10 MB.",
        413
    )


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":

    clean_duplicate_topics()

    app.run(
        host="127.0.0.1",
        port=5001,
        debug=True,
        use_reloader=False
    )
