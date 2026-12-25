import json
import os
import random
import secrets
import sqlite3
from io import BytesIO

from dotenv import load_dotenv

load_dotenv()

from contextlib import closing

from flask import (
    Flask,
    Response,
    abort,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from adaptive_quiz import build_set, difficulty_for
from ai_service import (
    SUMMARY_FORMATS,
    answer_question,
    generate_quiz,
    generate_summary,
    notice_language,
)
from availability import limits_for, week_view
from course_setup import add_materials, extract_topics, parse_pdf, store_topics
from database import get_db_connection, init_db
from database import init_flashcards as init_flashcards
from database import init_study_planner as init_study_planner
from flashcards_routes import flashcards_bp
from learning import insights, overview, review_progress
from planner_routes import planner_bp
from quiz_logic import (
    _option_letters,
    build_quiz_results,
    calculate_quiz_percentage,
    missed_quiz_questions,
    validate_and_score_quiz,
)
from security import check_csrf, csrf_token
from source_sets import (
    alternatives,
    combined_text,
    course_digest,
    course_sources,
    find_passage,
    load_sources,
    selection,
    set_labels,
    store_set,
)
from study_runs import session_preview
from task_progress import set_topic_done
from workspace_routes import workspace

# ==========================================
# APPLICATION CONFIGURATION
# ==========================================

app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = 52 * 1024 * 1024
app.config["MAX_FORM_MEMORY_SIZE"] = 2 * 1024 * 1024
app.config["MAX_FORM_PARTS"] = 1000

app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

init_db()


# ==========================================
# CSRF SECURITY
# ==========================================

app.jinja_env.globals["csrf_token"] = csrf_token
app.register_blueprint(flashcards_bp)
app.register_blueprint(planner_bp)
app.register_blueprint(workspace)
app.jinja_env.globals["formats"] = SUMMARY_FORMATS


@app.after_request
def remember_material(response):
    args = request.view_args or {}
    if (
        request.endpoint in {"view_material", "assistant", "summary"}
        and response.status_code == 200
        and "material_id" in args
    ):
        conn = get_db_connection()
        try:
            conn.execute(
                "UPDATE materials SET last_opened=strftime('%Y-%m-%d %H:%M:%f','now') WHERE id=?",
                (args["material_id"],),
            )
            conn.commit()
        finally:
            conn.close()
    return response


def init_study_tracker():
    # Existing callers can initialize all tables using the original entry point.
    init_db()


# ==========================================
@app.route("/")
def home():

    return redirect(url_for("dashboard" if "user_id" in session else "login"))


# ==========================================
# REGISTER
# ==========================================


@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":
        check_csrf()

        name = request.form.get("name", "").strip()

        email = request.form.get("email", "").strip().lower()

        password = request.form.get("password", "")

        confirm_password = request.form.get("confirm_password", "")

        if not name or not email or not password:
            flash("Please fill in all fields.", "error")

            return redirect(url_for("register"))

        if "@" not in email or len(email) > 254 or len(name) > 100:
            flash("Please enter valid account information.", "error")

            return redirect(url_for("register"))

        if len(password) < 8 or len(password) > 128:
            flash("Password must be between 8 and 128 characters.", "error")

            return redirect(url_for("register"))

        if password != confirm_password:
            flash("Passwords do not match.", "error")

            return redirect(url_for("register"))

        hashed_password = generate_password_hash(password, method="pbkdf2:sha256:600000")

        conn = get_db_connection()

        try:
            conn.execute(
                """
                INSERT INTO users
                (
                    name,
                    email,
                    password
                )
                VALUES (?, ?, ?)
            """,
                (name, email, hashed_password),
            )

            conn.commit()

        except sqlite3.IntegrityError:
            flash("This email is already registered.", "error")

            return redirect(url_for("register"))

        finally:
            conn.close()

        flash("Account created successfully! Please sign in.", "success")

        return redirect(url_for("login"))

    return render_template("register.html")


# ==========================================
# LOGIN
# ==========================================


@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":
        check_csrf()

        email = request.form.get("email", "").strip().lower()

        password = request.form.get("password", "")

        conn = get_db_connection()

        user = conn.execute(
            """
            SELECT *
            FROM users
            WHERE email = ?
        """,
            (email,),
        ).fetchone()

        conn.close()

        if user and check_password_hash(user["password"], password):
            session.clear()

            session["user_id"] = user["id"]
            session["user_name"] = user["name"]

            return redirect(url_for("dashboard"))

        flash("Incorrect email or password.", "error")

    return render_template("login.html")


# ==========================================
# LOGOUT
# ==========================================


@app.route("/logout", methods=["POST"])
def logout():

    check_csrf()

    session.clear()

    return redirect(url_for("login"))


# ==========================================
# DASHBOARD
# ==========================================


@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))
    conn = get_db_connection()
    try:
        uid = session["user_id"]
        limits = limits_for(conn, uid)
        workload = week_view(conn, uid, limits)[0] if limits else None
        data = overview(conn, uid)
        if data["focus"]:
            data["focus"]["preview"] = session_preview(data["focus"])
        return render_template("dashboard.html", workload=workload, **data)
    finally:
        conn.close()


@app.route("/courses", methods=["GET", "POST"])
def courses():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        check_csrf()

        name = request.form.get("name", "").strip()

        code = request.form.get("code", "").strip()

        description = request.form.get("description", "").strip()

        if not name or not code:
            flash("Course name and code are required.", "error")

            return redirect(url_for("courses"))

        if len(name) > 100 or len(code) > 30 or len(description) > 500:
            flash("Course information is too long.", "error")

            return redirect(url_for("courses"))

        conn = get_db_connection()

        try:
            course_id = conn.execute(
                """
                INSERT INTO courses
                (
                    user_id,
                    name,
                    code,
                    description
                )
                VALUES (?, ?, ?, ?)
            """,
                (session["user_id"], name, code, description),
            ).lastrowid

            conn.commit()

        finally:
            conn.close()

        flash("Course added successfully!", "success")
        return redirect(url_for("materials", course_id=course_id, _anchor="add"))

    conn = get_db_connection()

    user_courses = conn.execute(
        """
        SELECT courses.*,
        (
            SELECT COUNT(*)
            FROM materials
            WHERE materials.course_id = courses.id
        ) AS material_count
        FROM courses
        WHERE user_id = ?
        ORDER BY id DESC
    """,
        (session["user_id"],),
    ).fetchall()

    conn.close()

    return render_template("courses.html", courses=user_courses, name=session["user_name"])


# ==========================================
# DELETE COURSE
# ==========================================


@app.route("/courses/delete/<int:course_id>", methods=["POST"])
def delete_course(course_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    check_csrf()

    conn = get_db_connection()

    try:
        result = conn.execute(
            """
            DELETE FROM courses
            WHERE id = ?
            AND user_id = ?
        """,
            (course_id, session["user_id"]),
        )

        deleted = result.rowcount

        conn.commit()

    finally:
        conn.close()

    if deleted:
        flash("Course deleted successfully.", "success")

    else:
        flash("Course not found.", "error")

    return redirect(url_for("courses"))


# ==========================================
# STUDY MATERIALS
# ==========================================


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
        add_materials(course_id, [(title, content, b"", 0)])
        flash("Written note saved successfully!", "success")

    return redirect(url_for("materials", course_id=course_id))


@app.route("/courses/<int:course_id>/materials", methods=["GET", "POST"])
def materials(course_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()

    course = conn.execute(
        """
        SELECT *
        FROM courses
        WHERE id = ?
        AND user_id = ?
    """,
        (course_id, session["user_id"]),
    ).fetchone()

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

        files = request.files.getlist("pdf_file")
        try:
            if not files or len(files) > 5:
                raise ValueError("Choose up to five PDF files.")
            uploads = [parse_pdf(file) for file in files]
            add_materials(course_id, uploads)
            flash(
                "PDF uploaded successfully!" if len(files) == 1 else f"Added {len(files)} PDFs.",
                "success",
            )
        except ValueError as error:
            flash(str(error), "error")
        return redirect(url_for("materials", course_id=course_id))

    conn = get_db_connection()

    course_materials = conn.execute(
        """
        SELECT id,
               filename,
               page_count,
               uploaded_at,
               CASE WHEN page_count = 0 THEN 'text' ELSE 'pdf' END AS material_type,
               substr(content,1,250) AS preview
        FROM materials
        WHERE course_id = ? AND (instr(lower(filename),lower(?)) OR instr(lower(content),lower(?)))
        ORDER BY id DESC
    """,
        (course_id, request.args.get("q", "").strip(), request.args.get("q", "").strip()),
    ).fetchall()
    course = insights(conn, dict(course))
    course["preview"] = session_preview(course)
    level = conn.execute(
        """SELECT q.id,q.score,q.language,q.completed,q.set_id,m.filename
        FROM quizzes q JOIN materials m ON m.id=q.material_id
        WHERE m.course_id=? AND q.kind='diagnostic' ORDER BY q.id DESC LIMIT 1""",
        (course_id,),
    ).fetchone()
    if level:
        course["level"] = dict(
            level, sources=set_labels(conn, [level]).get(level["set_id"], level["filename"])
        )

    conn.close()

    return render_template(
        "materials.html", course=course, materials=course_materials, name=session["user_name"]
    )


# ==========================================
# DELETE STUDY MATERIAL
# ==========================================


@app.route("/materials/delete/<int:material_id>", methods=["POST"])
def delete_material(material_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    check_csrf()

    conn = get_db_connection()

    try:
        material = conn.execute(
            """
            SELECT materials.id,
                   materials.course_id
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE materials.id = ?
            AND courses.user_id = ?
        """,
            (material_id, session["user_id"]),
        ).fetchone()

        if not material:
            abort(404)

        course_id = material["course_id"]

        conn.execute(
            """
            DELETE FROM materials
            WHERE id = ?
        """,
            (material_id,),
        )

        conn.commit()

    finally:
        conn.close()

    flash("Material deleted successfully.", "success")

    return redirect(url_for("materials", course_id=course_id))


# ==========================================
# VIEW ORIGINAL MATERIAL
# ==========================================


@app.route("/materials/view/<int:material_id>")
def view_material(material_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()

    material = conn.execute(
        """
        SELECT materials.filename,
               materials.pdf_data,
               materials.page_count,
               materials.content
        FROM materials
        JOIN courses
            ON courses.id = materials.course_id
        WHERE materials.id = ?
        AND courses.user_id = ?
    """,
        (material_id, session["user_id"]),
    ).fetchone()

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
        download_name=material["filename"],
    )


# ==========================================
# GENERATE SUMMARY
# ==========================================


@app.route("/materials/<int:material_id>/summary", methods=["GET", "POST"])
def summary(material_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()

    material = conn.execute(
        """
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
    """,
        (material_id, session["user_id"]),
    ).fetchone()

    conn.close()

    if not material:
        abort(404)

    if request.method == "POST":
        check_csrf()
        conn = get_db_connection()
        try:
            sources = load_sources(
                conn, material_id, request.form.getlist("extra_id"), session["user_id"]
            )
        finally:
            conn.close()

        language = request.form.get("language", "English")

        if language not in ["English", "Turkish"]:
            language = "English"

        try:
            content = combined_text(sources).strip()

            if not content:
                flash("The study material is empty.", "error")
                return redirect(url_for("summary", material_id=material_id))

            if len(content) > 100000:
                flash(
                    "The selected materials exceed 100,000 characters. Try fewer sources or a shorter note.",
                    "error",
                )

                return redirect(url_for("summary", material_id=material_id))

            style = request.form.get("format", "Detailed")
            if style not in SUMMARY_FORMATS:
                style = "Detailed"
            conn = get_db_connection()
            try:
                cached = conn.execute(
                    """SELECT s.id FROM summaries s LEFT JOIN source_sets g ON g.id=s.set_id
                    WHERE s.material_id=? AND s.language=? AND s.format=? AND g.selection IS ?
                    ORDER BY s.id DESC LIMIT 1""",
                    (
                        material_id,
                        language,
                        style,
                        selection(sources) if len(sources) > 1 else None,
                    ),
                ).fetchone()
            finally:
                conn.close()
            if cached and request.form.get("refresh") != "yes":
                flash("Opened your saved summary.", "success")
                return redirect(
                    url_for("summary", material_id=material_id, _anchor=f"summary-{cached['id']}")
                )
            result = (
                generate_summary(content, language)
                if style == "Detailed"
                else generate_summary(content, language, style)
            )

            if not result or not result.strip():
                raise ValueError("Empty AI response")

            conn = get_db_connection()

            try:
                conn.execute(
                    """
                    INSERT INTO summaries
                    (
                        material_id,
                        language, format,
                        content, set_id
                    )
                    VALUES (?, ?, ?, ?, ?)
                """,
                    (material_id, language, style, result, store_set(conn, sources)),
                )

                conn.commit()

            finally:
                conn.close()

            flash("Summary generated successfully!", "success")

        except Exception as error:
            app.logger.warning("Summary generation failed: %s", type(error).__name__)

            flash("AI service is temporarily unavailable. Please try again later.", "error")

        return redirect(url_for("summary", material_id=material_id))

    conn = get_db_connection()

    saved_summaries = conn.execute(
        """
        SELECT *
        FROM summaries
        WHERE material_id = ?
        ORDER BY id DESC
    """,
        (material_id,),
    ).fetchall()

    other_sources = alternatives(conn, material)
    labels = set_labels(conn, saved_summaries)
    conn.close()

    return render_template(
        "summary.html",
        other_sources=other_sources,
        labels=labels,
        material=material,
        summaries=saved_summaries,
        name=session["user_name"],
    )


# ==========================================
# SUMMARIES HOME
# ==========================================


@app.route("/summaries")
def summaries_home():

    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()

    try:
        user_materials = conn.execute(
            """
            SELECT materials.id,
                   materials.filename,
                   materials.page_count,
                   materials.course_id,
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
        """,
            (session["user_id"],),
        ).fetchall()

        saved_summaries = conn.execute(
            """
            SELECT summaries.*,
                   materials.filename,
                   materials.course_id,
                   courses.name AS course_name
            FROM summaries
            JOIN materials
                ON materials.id = summaries.material_id
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
            ORDER BY summaries.id DESC
        """,
            (session["user_id"],),
        ).fetchall()

        labels = set_labels(conn, saved_summaries)
        courses = conn.execute(
            """SELECT c.id, c.name, c.code, COUNT(m.id) AS material_count
            FROM courses c JOIN materials m ON m.course_id = c.id
            WHERE c.user_id = ? GROUP BY c.id ORDER BY c.name""",
            (session["user_id"],),
        ).fetchall()
        sizes = dict(
            conn.execute(
                """SELECT s.set_id, COUNT(*) FROM source_members s JOIN summaries x ON x.set_id = s.set_id
                JOIN materials m ON m.id = x.material_id JOIN courses c ON c.id = m.course_id
                WHERE c.user_id = ? GROUP BY s.set_id""",
                (session["user_id"],),
            ).fetchall()
        )
    finally:
        conn.close()

    counts = {c["id"]: c["material_count"] for c in courses}
    whole = {
        s["id"]
        for s in saved_summaries
        if s["set_id"] and sizes.get(s["set_id"], 0) >= counts.get(s["course_id"], 0)
    }
    return render_template(
        "summaries.html",
        labels=labels,
        courses=courses,
        whole=whole,
        materials=user_materials,
        summaries=saved_summaries,
        name=session["user_name"],
    )


@app.route("/summaries/course/<int:course_id>", methods=["GET", "POST"])
def course_summary(course_id):
    """Summarize all materials of one course together."""
    if "user_id" not in session:
        return redirect(url_for("login"))
    conn = get_db_connection()
    try:
        course = conn.execute(
            "SELECT id, name, code FROM courses WHERE id = ? AND user_id = ?",
            (course_id, session["user_id"]),
        ).fetchone()
        if not course:
            abort(404)
        rows = conn.execute(
            "SELECT * FROM materials WHERE course_id = ? ORDER BY id", (course_id,)
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        flash("Add a material to this course first.", "error")
        return redirect(url_for("summaries_home"))
    if len(rows) == 1:
        return redirect(url_for("summary", material_id=rows[0]["id"]))
    anchor, key = rows[0]["id"], selection(rows)
    content, condensed = course_digest(rows)

    if request.method == "POST":
        check_csrf()
        language = request.form.get("language", "English")
        if language not in ["English", "Turkish"]:
            language = "English"
        style = request.form.get("format", "Detailed")
        if style not in SUMMARY_FORMATS:
            style = "Detailed"
        conn = get_db_connection()
        try:
            cached = conn.execute(
                """SELECT s.id FROM summaries s JOIN source_sets g ON g.id = s.set_id
                WHERE s.material_id = ? AND s.language = ? AND s.format = ? AND g.selection = ?
                ORDER BY s.id DESC LIMIT 1""",
                (anchor, language, style, key),
            ).fetchone()
        finally:
            conn.close()
        if cached and request.form.get("refresh") != "yes":
            flash("Opened your saved summary.", "success")
            return redirect(
                url_for("course_summary", course_id=course_id, _anchor=f"summary-{cached['id']}")
            )
        try:
            result = generate_summary(content, language, style)
            if not result or not result.strip():
                raise ValueError("Empty AI response")
        except Exception as error:
            app.logger.warning("Course summary failed: %s", type(error).__name__)
            flash("AI service is temporarily unavailable. Please try again later.", "error")
            return redirect(url_for("course_summary", course_id=course_id))
        conn = get_db_connection()
        try:
            conn.execute(
                """INSERT INTO summaries (material_id, language, format, content, set_id)
                VALUES (?, ?, ?, ?, ?)""",
                (anchor, language, style, result, store_set(conn, rows)),
            )
            conn.commit()
        finally:
            conn.close()
        flash("Course summary generated successfully!", "success")
        return redirect(url_for("course_summary", course_id=course_id))

    conn = get_db_connection()
    try:
        saved = conn.execute(
            """SELECT s.* FROM summaries s JOIN source_sets g ON g.id = s.set_id
            WHERE s.material_id = ? AND g.selection = ? ORDER BY s.id DESC""",
            (anchor, key),
        ).fetchall()
    finally:
        conn.close()
    return render_template(
        "course_summary.html",
        course=course,
        materials=rows,
        condensed=condensed,
        formats=SUMMARY_FORMATS,
        summaries=saved,
        name=session["user_name"],
    )


# ==========================================
# AI ASSISTANT HOME
# ==========================================


@app.route("/assistant")
def assistant_home():

    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()

    user_materials = conn.execute(
        """
        SELECT materials.id,
               materials.filename,
               materials.page_count,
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

    conn.close()

    return render_template(
        "assistant.html",
        material=None,
        courses=courses,
        materials=user_materials,
        messages=[],
        name=session["user_name"],
    )


@app.route("/assistant/course")
@app.route("/assistant/course/<int:course_id>")
def course_assistant(course_id=None):
    """Open a chat over all materials of one course."""
    if "user_id" not in session:
        return redirect(url_for("login"))
    course_id = course_id or request.args.get("course_id", type=int)
    conn = get_db_connection()
    try:
        anchor = conn.execute(
            """SELECT MIN(m.id) FROM materials m JOIN courses c ON c.id = m.course_id
            WHERE c.id = ? AND c.user_id = ?""",
            (course_id, session["user_id"]),
        ).fetchone()[0]
    finally:
        conn.close()
    if not anchor:
        flash("Add a material to this course first.", "error")
        return redirect(url_for("courses"))
    return redirect(url_for("assistant", material_id=anchor, course=1))


# ==========================================
# AI ASSISTANT CHAT
# ==========================================


@app.route("/assistant/<int:material_id>", methods=["GET", "POST"])
def assistant(material_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()

    try:
        material = conn.execute(
            """
            SELECT materials.id,
                   materials.filename,
                   materials.content, materials.pdf_data,
                   materials.page_count,
                   materials.course_id,
                   courses.name AS course_name
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE materials.id = ?
            AND courses.user_id = ?
        """,
            (material_id, session["user_id"]),
        ).fetchone()

        if not material:
            abort(404)

        messages = conn.execute(
            """
            SELECT h.*,m.filename AS source_name,g.selection
            FROM chat_history h LEFT JOIN materials m ON m.id=h.citation_id
            LEFT JOIN source_sets g ON g.id=h.set_id
            WHERE h.material_id = ?
            ORDER BY h.id ASC
        """,
            (material_id,),
        ).fetchall()

        other_sources = alternatives(conn, material)
        course_count = len(other_sources) + 1
        labels = set_labels(conn, messages)
        if request.method == "POST":
            check_csrf()
            if request.form.get("course_wide") == "1":
                sources = course_sources(conn, material, request.form.get("question", ""))
            else:
                sources = load_sources(
                    conn, material_id, request.form.getlist("extra_id"), session["user_id"]
                )
        user_materials = conn.execute(
            """
            SELECT materials.id,
                   materials.filename,
                   materials.page_count,
                   courses.name AS course_name
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
            ORDER BY materials.id DESC
        """,
            (session["user_id"],),
        ).fetchall()

    finally:
        conn.close()

    latest = messages[-1] if messages else None
    scope = latest["scope"] if latest and latest["scope"] else "auto"
    language = latest["language"] if latest and latest["scope"] else "Auto"
    checked_ids = latest["selection"].split(",") if latest and latest["selection"] else []
    question = ""
    course_wide = request.args.get("course") == "1"

    if request.method == "POST":
        question = request.form.get("question", "").strip()

        language = request.form.get("language", "English")

        scope = "auto" if request.form.get("scope") == "auto" else "notes"
        checked_ids = request.form.getlist("extra_id")
        course_wide = request.form.get("course_wide") == "1"
        if language not in ("English", "Turkish", "Auto"):
            language = "English"

        if not question:
            flash("Please enter a question.", "error")

            return redirect(url_for("assistant", material_id=material_id))

        if len(question) > 2000:
            flash("Your question is too long.", "error")

            return redirect(url_for("assistant", material_id=material_id))

        content = combined_text(sources)
        if len(content) > 100000:
            flash(
                "The selected materials exceed 100,000 characters. Try fewer sources or a shorter note.",
                "error",
            )

            return redirect(url_for("assistant", material_id=material_id))

        history = ""

        key = selection(sources) if len(sources) > 1 else None
        relevant = [
            m
            for m in messages
            if m["selection"] == key and (scope == "auto" or not m["is_general"])
        ]
        for message in relevant[-5:]:
            history += f"Student: {message['question']}\nAssistant: {message['answer']}\n"

        try:
            options = {"allow_general": True} if scope == "auto" else {}
            reply = answer_question(content, question, language, history[-20000:], **options)
            if scope == "auto" and history and reply == "NO_EVIDENCE":
                # Earlier turns can make a new, unrelated question look note-specific.
                reply = answer_question(content, question, language, "", **options)
            is_general = scope == "auto" and reply.startswith("GENERAL:")
            if is_general:
                answer = reply.removeprefix("GENERAL:").strip()
                quote = page = citation_id = None
            else:
                answer, quote, page, citation_id = find_passage(
                    reply, sources, notice_language(language, question)
                )
            if not answer.strip():
                raise ValueError("Empty AI response")
        except Exception as error:
            app.logger.warning("AI assistant error: %s", type(error).__name__)
            flash("AI service unavailable. Your question is below. Please try again.", "error")
        else:
            conn = get_db_connection()

            try:
                conn.execute(
                    """
                    INSERT INTO chat_history
                    (
                        material_id,
                        question,
                        answer,
                        language,quote,page,citation_id,set_id,scope,is_general
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                    (
                        material_id,
                        question,
                        answer,
                        language,
                        quote,
                        page,
                        citation_id,
                        store_set(conn, sources),
                        scope,
                        is_general,
                    ),
                )

                conn.commit()

            finally:
                conn.close()
            return redirect(
                url_for("assistant", material_id=material_id, course=1 if course_wide else None)
            )

    return render_template(
        "assistant.html",
        material=material,
        course_wide=course_wide,
        course_count=course_count,
        materials=user_materials,
        messages=messages,
        other_sources=other_sources,
        labels=labels,
        checked_ids=checked_ids,
        scope=scope,
        answer_language=language,
        question=question,
        name=session["user_name"],
    )


# ==========================================
# CLEAR CHAT HISTORY
# ==========================================


@app.route("/assistant/<int:material_id>/clear", methods=["POST"])
def clear_chat(material_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    check_csrf()

    conn = get_db_connection()

    try:
        material = conn.execute(
            """
            SELECT materials.id
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE materials.id = ?
            AND courses.user_id = ?
        """,
            (material_id, session["user_id"]),
        ).fetchone()

        if not material:
            abort(404)

        conn.execute(
            """
            DELETE FROM chat_history
            WHERE material_id = ?
        """,
            (material_id,),
        )

        conn.commit()

    finally:
        conn.close()

    flash("Chat history cleared.", "success")

    return redirect(url_for("assistant", material_id=material_id))


# ==========================================
# QUICK PRACTICE
# ==========================================


@app.route("/quizzes", methods=["GET", "POST"])
def quizzes_home():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        check_csrf()

        material_id = request.form.get("material_id", type=int)

        count = request.form.get("question_count", 5, type=int)

        difficulty = request.form.get("difficulty", "Medium")

        language = request.form.get("language", "English")

        if count not in [5, 10, 15, 20]:
            count = 5

        if difficulty not in ["Easy", "Medium", "Hard", "Adaptive"]:
            difficulty = "Medium"

        if language not in ["English", "Turkish"]:
            language = "English"

        course_scope = request.form.get("scope") == "course"
        if not material_id and not course_scope:
            flash("Select a material to start.", "error")
            return redirect(url_for("quizzes_home"))
        diagnostic = request.form.get("kind") == "diagnostic"
        kind = "diagnostic" if diagnostic else "quiz"
        if diagnostic:
            count, difficulty = 5, "Medium"
        conn = get_db_connection()
        try:
            if course_scope and not diagnostic:
                rows = conn.execute(
                    """SELECT m.* FROM materials m JOIN courses c ON c.id = m.course_id
                    WHERE c.id = ? AND c.user_id = ? AND length(m.content) <= 100000
                    ORDER BY m.id""",
                    (request.form.get("course_id", type=int), session["user_id"]),
                ).fetchall()
                if not rows:
                    flash("Add a material to this course first.", "error")
                    return redirect(url_for("quizzes_home"))
                # Up to five materials per quiz, a different mix each time across the course.
                # A syllabus describes the course rather than teaching it, so skip it when possible.
                pool = [r for r in rows if "syllabus" not in r["filename"].casefold()] or rows
                sources = sorted(
                    random.sample(pool, min(5, len(pool), count)), key=lambda r: r["id"]
                )
                material_id = sources[0]["id"]
            else:
                sources = load_sources(
                    conn, material_id, request.form.getlist("extra_id"), session["user_id"]
                )
            cid = sources[0]["course_id"]
            course = insights(conn, {"id": cid})
        finally:
            conn.close()
        if any(len(m["content"]) > 100000 for m in sources):
            flash("Each quiz source must be under 100,000 characters.", "error")
            return redirect(url_for("materials", course_id=cid))
        try:
            questions, difficulty = build_set(
                generate_quiz, course, sources, count, difficulty, language, kind
            )
        except Exception as error:
            app.logger.warning("Quiz generation failed: %s", type(error).__name__)
            flash(
                "Quiz generation is unavailable. Start a focus session or try again later.", "error"
            )
            return redirect(
                url_for("materials", course_id=cid)
                if diagnostic
                else url_for("quizzes_home", material_id=material_id)
            )
        conn = get_db_connection()
        try:
            quiz_id = conn.execute(
                """INSERT INTO quizzes
                (material_id,language,difficulty,question_count,questions,kind,set_id)
                VALUES (?,?,?,?,?,?,?)""",
                (
                    material_id,
                    language,
                    difficulty,
                    len(questions),
                    json.dumps(questions, ensure_ascii=False),
                    kind,
                    store_set(conn, sources),
                ),
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

        return redirect(url_for("take_quiz", quiz_id=quiz_id))

    conn = get_db_connection()

    try:
        user_materials = conn.execute(
            """
            SELECT materials.id, materials.course_id,
                   materials.filename,
                   materials.page_count,
                   courses.name AS course_name
            FROM materials
            JOIN courses
                ON courses.id = materials.course_id
            WHERE courses.user_id = ?
            ORDER BY materials.id DESC
        """,
            (session["user_id"],),
        ).fetchall()

        quiz_history = conn.execute(
            """
            SELECT quizzes.id,quizzes.kind,quizzes.set_id,
                   quizzes.language,
                   quizzes.difficulty,
                   quizzes.question_count,
                   quizzes.score,
                   quizzes.completed,
                   quizzes.created_at,
                   materials.filename,
                   materials.course_id,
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
        """,
            (session["user_id"],),
        ).fetchall()

        labels = set_labels(conn, quiz_history)
        courses = conn.execute(
            """SELECT c.id, c.name, c.code, COUNT(m.id) AS material_count
            FROM courses c JOIN materials m ON m.course_id = c.id
            WHERE c.user_id = ? GROUP BY c.id ORDER BY c.name""",
            (session["user_id"],),
        ).fetchall()
    finally:
        conn.close()

    return render_template(
        "quizzes.html",
        labels=labels,
        courses=courses,
        materials=user_materials,
        quizzes=quiz_history,
        selected_material=next(
            (
                m["id"]
                for m in user_materials
                if m["id"] == request.args.get("material_id", type=int)
            ),
            user_materials[0]["id"] if user_materials else None,
        ),
        name=session["user_name"],
    )


# ==========================================
# GET USER QUIZ
# ==========================================


def get_user_quiz(quiz_id, conn=None):

    owns_connection = conn is None
    if owns_connection:
        conn = get_db_connection()

    try:
        return conn.execute(
            """
            SELECT quizzes.*,
                   coalesce((SELECT group_concat(m.filename,' · ') FROM source_members sm
                        JOIN materials m ON m.id=sm.material_id WHERE sm.set_id=quizzes.set_id),
                        materials.filename) AS filename, materials.course_id,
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
        """,
            (quiz_id, session["user_id"]),
        ).fetchone()

    finally:
        if owns_connection:
            conn.close()


# ==========================================
# TAKE QUIZ
# ==========================================


@app.route("/quizzes/<int:quiz_id>", methods=["GET", "POST"])
def take_quiz(quiz_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    quiz = get_user_quiz(quiz_id)

    if not quiz:
        abort(404)

    if quiz["completed"]:
        return redirect(url_for("quiz_result", quiz_id=quiz_id))

    questions = json.loads(quiz["questions"])

    if request.method == "POST":
        check_csrf()

        submitted_answers = [
            request.form.get(f"question_{index}", type=int) for index in range(len(questions))
        ]

        if any(answer is None for answer in submitted_answers):
            flash("Please answer all questions.", "error")
            return redirect(url_for("take_quiz", quiz_id=quiz_id))

        is_valid, result_or_msg, score = validate_and_score_quiz(questions, submitted_answers)

        if not is_valid:
            flash(result_or_msg, "error")
            return redirect(url_for("take_quiz", quiz_id=quiz_id))

        conn = get_db_connection()

        try:
            conn.execute(
                """
                UPDATE quizzes
                SET student_answers = ?,
                    score = ?,
                    completed = 1, finished_at=CURRENT_TIMESTAMP, draft=NULL
                WHERE id = ?
                AND completed = 0
            """,
                (json.dumps(result_or_msg), score, quiz_id),
            )

            conn.commit()

        finally:
            conn.close()

        return redirect(url_for("quiz_result", quiz_id=quiz_id))

    public_questions = [
        {
            "question": item["question"],
            "options": item["options"],
            "option_letters": _option_letters(len(item["options"])),
        }
        for item in questions
    ]

    return render_template(
        "quiz.html",
        quiz=quiz,
        questions=public_questions,
        draft=json.loads(quiz["draft"] or "{}"),
        name=session["user_name"],
    )


# ==========================================
# QUIZ RESULTS
# ==========================================


@app.route("/quizzes/<int:quiz_id>/result")
def quiz_result(quiz_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    quiz = get_user_quiz(quiz_id)

    if not quiz:
        abort(404)

    if not quiz["completed"]:
        return redirect(url_for("take_quiz", quiz_id=quiz_id))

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

    percentage = calculate_quiz_percentage(score, total_questions)

    quiz_view = dict(quiz)
    quiz_view["score"] = score
    quiz_view["question_count"] = total_questions

    recovery = None
    if score and (quiz["review_of"] or quiz["kind"] == "variant"):
        with closing(get_db_connection()) as conn:
            recovery = review_progress(conn, quiz["course_id"], quiz_id=quiz_id)
    return render_template(
        "quiz_result.html",
        recovery=recovery,
        recommended_level=difficulty_for([dict(current=q["is_correct"]) for q in results]),
        quiz=quiz_view,
        results=results,
        percentage=percentage,
        missed_count=len(missed_quiz_questions(results)),
        name=session["user_name"],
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
            questions.append(
                {
                    "question": result["question"],
                    "options": list(shuffled_options),
                    "correct_index": original_indexes.index(result["correct"]),
                    "explanation": result["explanation"],
                    "topic": result["topic"],
                    "source_id": result["source_id"],
                    "source_name": result["source_name"],
                    "quote": result["quote"],
                    "page": result["page"],
                }
            )

        review_id = conn.execute(
            """
            INSERT INTO quizzes (material_id, language, difficulty, question_count, questions,set_id)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            (
                quiz["material_id"],
                quiz["language"],
                quiz["difficulty"],
                len(questions),
                json.dumps(questions, ensure_ascii=False),
                quiz["set_id"],
            ),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO quiz_reviews (source_quiz_id, review_quiz_id)
            VALUES (?, ?)
        """,
            (quiz_id, review_id),
        )
        conn.commit()
    finally:
        conn.close()

    return redirect(url_for("take_quiz", quiz_id=review_id))


# ==========================================
# AUTOMATIC STUDY TRACKER
# ==========================================


@app.route("/study-tracker", methods=["GET", "POST"])
def study_tracker():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        check_csrf()

    conn = get_db_connection()

    try:
        courses = conn.execute(
            """
            SELECT *
            FROM courses
            WHERE user_id = ?
            ORDER BY id DESC
        """,
            (session["user_id"],),
        ).fetchall()

        if request.method == "POST":
            course_id = request.form.get("course_id", type=int)

        else:
            course_id = request.args.get("course_id", type=int)

        if course_id is None and courses:
            course_id = courses[0]["id"]

        selected_course = next((course for course in courses if course["id"] == course_id), None)

        materials = []

        if selected_course:
            materials = conn.execute(
                """
                SELECT id,
                       filename,
                       page_count
                FROM materials
                WHERE course_id = ?
                ORDER BY id DESC
            """,
                (course_id,),
            ).fetchall()

        # Process user actions

        if request.method == "POST":
            if selected_course is None:
                abort(404)

            action = request.form.get("action")

            # Extract topics

            if action == "add":
                title = request.form.get("title", "").strip()
                if not title or len(title) > 100:
                    abort(400)
                if not conn.execute(
                    "SELECT 1 FROM study_topics WHERE course_id=? AND title=? COLLATE NOCASE",
                    (course_id, title),
                ).fetchone():
                    conn.execute(
                        "INSERT INTO study_topics(course_id,title) VALUES (?,?)", (course_id, title)
                    )
                    conn.commit()
            elif action == "extract":
                material_id = request.form.get("material_id", type=int)

                material = conn.execute(
                    """
                    SELECT *
                    FROM materials
                    WHERE id = ?
                    AND course_id = ?
                """,
                    (material_id, course_id),
                ).fetchone()

                if not material:
                    flash("Please select a valid PDF.", "error")

                    return redirect(url_for("study_tracker", course_id=course_id))

                try:
                    extracted_topics = extract_topics(material["content"], material["pdf_data"])

                    if not extracted_topics:
                        flash("No clear topic headings were found.", "error")

                        return redirect(url_for("study_tracker", course_id=course_id))

                    added_count = store_topics(conn, course_id, extracted_topics)
                    conn.commit()

                    if added_count:
                        flash(f"{added_count} unique topics extracted successfully!", "success")

                    else:
                        flash("All unique topics are already saved.", "success")

                except Exception as error:
                    conn.rollback()

                    app.logger.warning("Topic extraction failed: %s", type(error).__name__)

                    flash("Topics could not be extracted.", "error")

            # Mark topic as completed

            elif action == "toggle":
                topic_id = request.form.get("topic_id", type=int)

                topic = conn.execute(
                    "SELECT completed FROM study_topics WHERE id=? AND course_id=?",
                    (topic_id, course_id),
                ).fetchone()
                if not topic:
                    abort(404)
                desired = request.form.get("completed", 1 - topic["completed"], type=int)
                if desired not in (0, 1):
                    abort(400)
                set_topic_done(conn, course_id, topic_id, desired)
                conn.commit()

            # Delete topic

            elif action == "delete":
                topic_id = request.form.get("topic_id", type=int)

                conn.execute(
                    """
                    DELETE FROM study_topics
                    WHERE id = ?
                    AND course_id = ?
                """,
                    (topic_id, course_id),
                )

                conn.commit()

            else:
                abort(400)

            return redirect(url_for("study_tracker", course_id=course_id))

        # Load saved topics

        topics = []

        if selected_course:
            topics = conn.execute(
                """
                SELECT *
                FROM study_topics
                WHERE course_id = ?
                ORDER BY id ASC
            """,
                (course_id,),
            ).fetchall()

        # Calculate progress

        total_topics = len(topics)

        completed_topics = sum(topic["completed"] for topic in topics)

        remaining_topics = total_topics - completed_topics

        progress = round(completed_topics / total_topics * 100) if total_topics else 0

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
            progress=progress,
        )

    finally:
        conn.close()


# ==========================================
# ERROR HANDLERS
# ==========================================


@app.errorhandler(400)
def handle_bad_request(error):

    app.logger.warning("Bad Request: %s", error.description)

    return ("Bad Request. Please refresh the page and try again.", 400)


@app.errorhandler(413)
def file_too_large(error):

    return ("File is too large. Maximum PDF size is 10 MB.", 413)


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=False, use_reloader=False)
