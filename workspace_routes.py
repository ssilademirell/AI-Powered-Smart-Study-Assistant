import json
from contextlib import closing
from datetime import date, timedelta
from difflib import SequenceMatcher

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from ai_service import generate_quiz_batch
from availability import limits_for, rebalance
from database import get_db_connection
from learning import insights, overview, prioritize, review_progress, rows
from quiz_logic import build_quiz_results
from security import check_csrf
from source_sets import set_labels
from study_runs import finish, load_run, start_run, submit_step
from study_sources import (
    excerpt_around,
    highlighted_copy,
    revision_pdf,
    source_pages,
    verify,
)

workspace = Blueprint("workspace", __name__)


@workspace.before_request
def require_student():
    if "user_id" not in session:
        return redirect(url_for("login"))
    if request.method == "POST":
        check_csrf()


def own_course(conn, cid):
    course = conn.execute(
        "SELECT * FROM courses WHERE id=? AND user_id=?", (cid, session["user_id"])
    ).fetchone()
    if not course:
        abort(404)
    return insights(conn, dict(course))


@workspace.get("/find-materials")
def find_materials():
    term = request.args.get("q", "").strip()[:120]
    with closing(get_db_connection()) as conn:
        conn.create_function(
            "fold", 1, lambda text: (text or "").casefold().replace("i\u0307", "i")
        )
        matches = rows(
            conn,
            """SELECT m.id,m.filename,m.course_id,m.page_count,c.name AS course_name
            FROM materials m JOIN courses c ON m.course_id=c.id
            WHERE c.user_id=? AND (?='' OR instr(fold(m.filename),fold(?))
                OR instr(fold(c.name),fold(?)) OR instr(fold(c.code),fold(?)))
            ORDER BY coalesce(last_opened,uploaded_at) DESC,m.id DESC LIMIT 12""",
            session["user_id"],
            term,
            term,
            term,
            term,
        )
    return render_template("_matches.html", matches=matches)


@workspace.get("/<any(progress,mistakes,exams):section>")
def report(section):
    with closing(get_db_connection()) as conn:
        data = overview(conn, session["user_id"])
        cid = request.args.get("course_id", type=int)
        if cid is not None:
            data["courses"] = [c for c in data["courses"] if c["id"] == cid]
            if not data["courses"]:
                abort(404)
        if section == "exams":
            data["courses"].sort(
                key=lambda c: c["exam"]["exam_date"] if c["exam"] else "9999-12-31"
            )
        elif section == "mistakes":
            data["courses"].sort(
                key=lambda c: (len(c["pending"]), len(c["rechecks"])), reverse=True
            )
        data["past"] = rows(
            conn,
            """SELECT r.*, c.name, count(s.id) AS total,
            sum(s.correct) AS score,sum(s.kind='question') AS questions
            FROM study_runs r JOIN courses c ON c.id=r.course_id JOIN run_steps s ON s.run_id=r.id
            WHERE c.user_id=? AND r.finished IS NOT NULL AND (? IS NULL OR c.id=?)
            GROUP BY r.id ORDER BY r.finished DESC LIMIT 12""",
            session["user_id"],
            cid,
            cid,
        )
    return render_template("report.html", section=section, **data)


@workspace.post("/courses/<int:cid>/sessions")
def begin(cid):
    mode = request.form.get("mode", "focus")
    minutes = request.form.get("minutes", 15, type=int)
    count = request.form.get("count", 10, type=int)
    if mode not in ("focus", "exam", "cards", "retry") or count not in (5, 10, 15, 20, 30):
        abort(400)
    if minutes not in ((0, 5, 10, 15, 30, 60) if mode == "exam" else (5, 15, 30, 60)):
        abort(400)
    with closing(get_db_connection()) as conn, conn:
        course = own_course(conn, cid)
        if mode == "retry" and request.form.get("due"):
            course["pending"] = []
        if mode == "retry" and request.form.get("scope") == "mistakes":
            course["rechecks"] = []
        if mode == "retry" and "qid" in request.form:
            key = (request.form.get("qid", type=int), request.form.get("pos", type=int))
            for group in ("pending", "rechecks"):
                course[group] = [q for q in course[group] if (q["qid"], q["idx"]) == key]
        rid = start_run(
            conn, course, mode, minutes, count, request.form.get("material_id", type=int)
        )
    if not rid:
        flash("No matching activities yet. Add a material or complete a quiz first.", "error")
        return redirect(url_for("materials", course_id=cid))
    return redirect(url_for("workspace.run", rid=rid))


@workspace.route("/sessions/<int:rid>", methods=["GET", "POST"])
def run(rid):
    uid = session["user_id"]
    with closing(get_db_connection()) as conn, conn:
        if request.method == "POST":
            conn.execute("BEGIN IMMEDIATE")
        run = load_run(conn, uid, rid)
        if request.method == "POST":
            if request.form.get("finish"):
                finish(conn, rid)
            else:
                submit_step(
                    conn, uid, run, request.form.get("step_id", type=int), request.form.get("value")
                )
            return redirect(url_for("workspace.run", rid=rid))
        recovery = None
        if run["finished"] and run["score"]:
            recovery = review_progress(
                conn, run["course_id"], step_ids=[s["id"] for s in run["steps"] if s["correct"]]
            )
    return render_template(
        "run.html", run=run, step=run["current"], quiet=not run["finished"], recovery=recovery
    )


@workspace.post("/study-planner/<int:pid>/reorganize")
def reorganize(pid):
    with closing(get_db_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        plan = conn.execute(
            """SELECT p.* FROM study_plans p JOIN courses c ON c.id=p.course_id
            WHERE p.id=? AND c.user_id=?""",
            (pid, session["user_id"]),
        ).fetchone()
        if not plan:
            abort(404)
        limits = limits_for(conn, session["user_id"])
        if limits:
            try:
                rebalance(conn, session["user_id"], limits)
                flash("Rebalanced unfinished work across all upcoming exams.", "success")
            except ValueError as error:
                flash(str(error), "error")
            return redirect(url_for("planner.planner_home", plan_id=pid))
        course = own_course(conn, plan["course_id"])
        today = date.today()
        exam = date.fromisoformat(plan["exam_date"])
        cap = plan["daily_minutes"]
        tasks = rows(
            conn, "SELECT * FROM study_plan_tasks WHERE plan_id=? ORDER BY study_date,id", pid
        )
        remaining = prioritize([t for t in tasks if not t["completed"]], course)
        days = (exam - today).days
        capacity = {(today + timedelta(days=i)).isoformat(): cap for i in range(min(days, 365))}
        for t in tasks:
            if t["completed"] and t["study_date"] in capacity:
                capacity[t["study_date"]] -= t["duration"]
        changes = []
        for task in remaining:
            slots = list(capacity)
            if task["title"] == "Final Review & Quick Practice":
                slots.reverse()
            slot = next((d for d in slots if capacity[d] >= task["duration"]), None)
            if not slot:
                flash(
                    "These tasks no longer fit before the exam. Your original plan is unchanged. Create a plan with more study time.",
                    "error",
                )
                break
            capacity[slot] -= task["duration"]
            changes.append((slot, task["id"]))
        else:
            conn.executemany("UPDATE study_plan_tasks SET study_date=? WHERE id=?", changes)
            flash("Replanned unfinished work. Matching weak topics come first.", "success")
    return redirect(url_for("planner.planner_home", plan_id=pid))


@workspace.get("/summaries/<int:sid>/revision.pdf")
def download(sid):
    with closing(get_db_connection()) as conn:
        summary = conn.execute(
            """SELECT s.*,m.filename FROM summaries s JOIN materials m ON m.id=s.material_id
            JOIN courses c ON c.id=m.course_id WHERE s.id=? AND c.user_id=?""",
            (sid, session["user_id"]),
        ).fetchone()
        if not summary:
            abort(404)
        return send_file(
            revision_pdf(
                dict(
                    summary,
                    filename=set_labels(conn, [summary]).get(
                        summary["set_id"], summary["filename"]
                    ),
                )
            ),
            mimetype="application/pdf",
            as_attachment=True,
            download_name=f"revision-{sid}.pdf",
        )


def own_quiz(conn, qid):
    q = conn.execute(
        """SELECT q.* FROM quizzes q JOIN materials m ON m.id=q.material_id
        JOIN courses c ON c.id=m.course_id WHERE q.id=? AND c.user_id=?""",
        (qid, session["user_id"]),
    ).fetchone()
    if not q:
        abort(404)
    return q


@workspace.post("/quizzes/<int:qid>/draft")
def save_draft(qid):
    with closing(get_db_connection()) as conn, conn:
        quiz = own_quiz(conn, qid)
        values = {}
        for i, q in enumerate(json.loads(quiz["questions"])):
            answer = request.form.get(f"question_{i}", type=int)
            if answer is not None and 0 <= answer < len(q["options"]):
                values[str(i)] = answer
        conn.execute(
            "UPDATE quizzes SET draft=? WHERE id=? AND completed=0", (json.dumps(values), qid)
        )
    return "", 204


@workspace.post("/quizzes/<int:qid>/<int:pos>/<any(card,similar):action>")
def practice(qid, pos, action):
    with closing(get_db_connection()) as conn, conn:
        quiz = own_quiz(conn, qid)
        items = build_quiz_results(quiz)
        if not quiz["completed"] or pos >= len(items) or items[pos]["correct"] < 0:
            abort(404)
        item = items[pos]
        mid = item["source_id"] or quiz["material_id"]
        if action == "card":
            answer = item["options"][item["correct"]] + "\n" + item["explanation"]
            inserted = conn.execute(
                "INSERT OR IGNORE INTO flashcards(material_id,question,answer) VALUES(?,?,?)",
                (mid, item["question"], answer),
            ).rowcount
            flash(
                "Added to your flashcards." if inserted else "Already in your flashcards.",
                "success",
            )
            return redirect(url_for("flashcards.flashcards_home", material_id=mid))
        material = conn.execute("SELECT * FROM materials WHERE id=?", (mid,)).fetchone()
        try:
            target = item["options"][item["correct"]]
            variant = generate_quiz_batch(
                material["content"],
                1,
                quiz["difficulty"],
                quiz["language"],
                variant={
                    "topic": item["topic"],
                    "question": item["question"],
                    "concept": item["explanation"],
                    "target_answer": target,
                },
            )[0]
            if (
                variant["options"][variant["correct_index"]].strip().casefold()
                != target.strip().casefold()
            ):
                raise ValueError("Different answer target")
            if (
                SequenceMatcher(
                    None, variant["question"].casefold(), item["question"].casefold()
                ).ratio()
                > 0.85
            ):
                raise ValueError("Duplicate prompt")
            variant["quote"], variant["page"] = verify(variant.get("quote"), source_pages(material))
            if not variant["quote"]:
                raise ValueError("Unverified quote")
            variant["topic"] = item["topic"] or variant.get("topic")
            variant["source_id"] = mid
            variant["source_name"] = material["filename"]
        except Exception as error:
            current_app.logger.warning("Variant unavailable: %s", type(error).__name__)
            flash(
                "No new question was available. You can still review the saved question.", "error"
            )
            return redirect(url_for("quiz_result", quiz_id=qid))
        new_id = conn.execute(
            """INSERT INTO quizzes(material_id,language,difficulty,question_count,questions,kind,origin,origin_position)
             VALUES(?,?,?,1,?,'variant',?,?)""",
            (mid, quiz["language"], quiz["difficulty"], json.dumps([variant]), qid, pos),
        ).lastrowid
        return redirect(url_for("take_quiz", quiz_id=new_id))


@workspace.get("/sources/chat/<int:message_id>")
@workspace.get("/sources/quiz/<int:qid>/<int:pos>")
def open_passage(message_id=None, qid=None, pos=None):
    with closing(get_db_connection()) as conn:
        if message_id is not None:
            item = conn.execute(
                """SELECT h.* FROM chat_history h JOIN materials m ON m.id=h.material_id
                JOIN courses c ON c.id=m.course_id WHERE h.id=? AND c.user_id=?""",
                (message_id, session["user_id"]),
            ).fetchone()
            if not item:
                abort(404)
            mid = item["citation_id"] or item["material_id"]
        else:
            quiz = own_quiz(conn, qid)
            items = build_quiz_results(quiz)
            if not quiz["completed"] or pos >= len(items):
                abort(404)
            item = items[pos]
            mid = item["source_id"] or quiz["material_id"]
        material = conn.execute(
            """SELECT m.pdf_data,m.filename,m.content,m.page_count FROM materials m JOIN courses c ON c.id=m.course_id
            WHERE m.id=? AND c.user_id=?""",
            (mid, session["user_id"]),
        ).fetchone()
        if not material or not item["quote"]:
            abort(404)
        if request.args.get("context") == "1":
            page = item["page"]
            content = material["content"]
            if page:
                content = next((text for n, text in source_pages(material) if n == page), "")
            passage = excerpt_around(content, item["quote"])
            if not passage:
                abort(404)
            return dict(passage, filename=material["filename"], page=page)
        copy = highlighted_copy(material, item["page"], item["quote"])
    if copy is None:
        return redirect(
            url_for("view_material", material_id=mid, _anchor=f"page={item['page'] or 1}")
        )
    response = send_file(copy, mimetype="application/pdf", download_name="source.pdf")
    response.headers["Cache-Control"] = "no-store, private"
    return response
