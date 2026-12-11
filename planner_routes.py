import re
import secrets
import unicodedata

from datetime import date, timedelta

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    abort
)

from database import get_db_connection


planner_bp = Blueprint("planner", __name__)


# ==========================================
# DATABASE
# ==========================================

def init_study_planner():

    conn = get_db_connection()

    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS study_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                course_id INTEGER NOT NULL,
                exam_date TEXT NOT NULL,
                daily_minutes INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (course_id)
                    REFERENCES courses(id)
                    ON DELETE CASCADE
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS study_plan_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                study_date TEXT NOT NULL,
                duration INTEGER NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (plan_id)
                    REFERENCES study_plans(id)
                    ON DELETE CASCADE
            )
        """)

        conn.commit()

    finally:
        conn.close()


# ==========================================
# CSRF SECURITY
# ==========================================

def check_planner_csrf():

    token = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")

    if (
        not token
        or not expected
        or not secrets.compare_digest(token, expected)
    ):
        abort(400)


# ==========================================
# CLEAN TOPIC TITLES
# ==========================================

def clean_topic(title):

    title = unicodedata.normalize(
        "NFKC",
        str(title or "")
    )

    title = "".join(
        char for char in title
        if unicodedata.category(char) != "Cf"
    )

    title = re.sub(r"\s+", " ", title).strip()

    title = re.sub(
        r"^(slide|page|slayt|sayfa)\s*"
        r"\d+\s*[:.\-–—]?\s*",
        "",
        title,
        flags=re.IGNORECASE
    )

    title = re.sub(
        r"^\d+(?:\.\d+)*[.)]?\s+",
        "",
        title
    )

    title = re.sub(
        r"\s*\((continued|cont\.?|devam)\)\s*$",
        "",
        title,
        flags=re.IGNORECASE
    )

    title = re.sub(
        r"\s*[-–—:]?\s+(continued|devam)\s*$",
        "",
        title,
        flags=re.IGNORECASE
    )

    return title.strip(" •–-:;")


# ==========================================
# REMOVE DUPLICATE TOPICS
# ==========================================

def unique_topics(rows):

    topics = {}

    ignored = {
        "contents",
        "table of contents",
        "agenda",
        "outline",
        "references",
        "thank you",
        "copyright",
        "questions",
        "the end",
        "summary",
        "içindekiler",
        "kaynakça",
        "teşekkürler",
        "sorular"
    }

    for row in rows:

        title = clean_topic(row["title"])

        if not title:
            continue

        if len(title) < 3 or len(title) > 120:
            continue

        if not any(c.isalpha() for c in title):
            continue

        key = title.casefold()

        if key in ignored:
            continue

        if re.fullmatch(
            r"(slide|page|slayt|sayfa)\s*\d*",
            title,
            re.IGNORECASE
        ):
            continue

        if key not in topics:

            topics[key] = {
                "title": title,
                "completed": bool(row["completed"])
            }

        elif row["completed"]:

            topics[key]["completed"] = True

    return [
        topic["title"]
        for topic in topics.values()
        if not topic["completed"]
    ]


# ==========================================
# GENERATE TOPIC-BASED STUDY SCHEDULE
# ==========================================

def generate_study_schedule(
    topics,
    exam_date,
    daily_minutes
):

    today = date.today()

    available_days = (exam_date - today).days

    if available_days <= 0:
        raise ValueError(
            "Exam date must be in the future."
        )

    if not topics:
        return [], False

    schedule = []

    # Estimate 30 minutes for each topic

    target_minutes = 30

    # Reserve one day for final review
    # if the available time allows it.

    study_days = available_days

    reserve_review = (
        available_days > 1
        and len(topics) * 10
        <= (available_days - 1) * daily_minutes
    )

    if reserve_review:
        study_days -= 1

    total_available_minutes = (
        study_days * daily_minutes
    )

    if len(topics) * 10 > total_available_minutes:

        raise ValueError(
            "Not enough study time. Increase your "
            "daily study time or choose a later exam date."
        )

    # Calculate minutes per topic

    topic_minutes = min(
        target_minutes,
        total_available_minutes // len(topics)
    )

    # Adjust for daily time limits

    while (
        topic_minutes > 10
        and (daily_minutes // topic_minutes)
        * study_days < len(topics)
    ):
        topic_minutes -= 1

    topics_per_day = max(
        1,
        daily_minutes // topic_minutes
    )

    if topics_per_day * study_days < len(topics):

        raise ValueError(
            "Your available study time is too short. "
            "Please increase your daily study duration."
        )

    compressed = topic_minutes < target_minutes

    # Number of days required

    required_days = (
        len(topics) + topics_per_day - 1
    ) // topics_per_day

    topic_index = 0

    for day_index in range(required_days):

        study_date = today + timedelta(
            days=day_index
        )

        daily_topics = topics[
            topic_index:
            topic_index + topics_per_day
        ]

        for title in daily_topics:

            schedule.append({
                "title": title,
                "study_date": study_date.isoformat(),
                "duration": topic_minutes
            })

        topic_index += len(daily_topics)

    # Final revision before exam

    if reserve_review:

        schedule.append({
            "title": "Final Review & Quick Practice",
            "study_date": (
                exam_date - timedelta(days=1)
            ).isoformat(),
            "duration": daily_minutes
        })

    return schedule, compressed


# ==========================================
# STUDY PLANNER PAGE
# ==========================================

@planner_bp.route(
    "/study-planner",
    methods=["GET", "POST"]
)
def planner_home():

    if "user_id" not in session:
        return redirect(url_for("login"))

    user_id = session["user_id"]

    if request.method == "POST":
        check_planner_csrf()

    conn = get_db_connection()

    try:

        courses = conn.execute("""
            SELECT id, name, code
            FROM courses
            WHERE user_id = ?
            ORDER BY id DESC
        """, (user_id,)).fetchall()

        # ==================================
        # CREATE STUDY PLAN
        # ==================================

        if request.method == "POST":

            course_id = request.form.get(
                "course_id",
                type=int
            )

            exam_date_text = request.form.get(
                "exam_date", ""
            )

            daily_minutes = request.form.get(
                "daily_minutes",
                60,
                type=int
            )

            course = conn.execute("""
                SELECT id, name
                FROM courses
                WHERE id = ?
                AND user_id = ?
            """, (
                course_id,
                user_id
            )).fetchone()

            if not course:
                abort(404)

            if daily_minutes not in [
                30, 60, 90, 120, 180
            ]:

                flash(
                    "Please select a valid study duration.",
                    "error"
                )

                return redirect(url_for(
                    "planner.planner_home"
                ))

            try:

                exam_date = date.fromisoformat(
                    exam_date_text
                )

            except ValueError:

                flash(
                    "Please select a valid exam date.",
                    "error"
                )

                return redirect(url_for(
                    "planner.planner_home"
                ))

            available_days = (
                exam_date - date.today()
            ).days

            if not 1 <= available_days <= 365:

                flash(
                    "Select a future exam date "
                    "within one year.",
                    "error"
                )

                return redirect(url_for(
                    "planner.planner_home"
                ))

            # Get course topics from Study Tracker

            topic_rows = conn.execute("""
                SELECT title, completed
                FROM study_topics
                WHERE course_id = ?
                ORDER BY id ASC
            """, (course_id,)).fetchall()

            topics = unique_topics(topic_rows)

            if not topics:

                flash(
                    "No remaining topics found. "
                    "Extract topics from Study Tracker "
                    "or check your completed topics.",
                    "error"
                )

                return redirect(url_for(
                    "planner.planner_home"
                ))

            try:

                schedule, compressed = (
                    generate_study_schedule(
                        topics,
                        exam_date,
                        daily_minutes
                    )
                )

                cursor = conn.execute("""
                    INSERT INTO study_plans
                    (
                        course_id,
                        exam_date,
                        daily_minutes
                    )
                    VALUES (?, ?, ?)
                """, (
                    course_id,
                    exam_date.isoformat(),
                    daily_minutes
                ))

                plan_id = cursor.lastrowid

                for task in schedule:

                    conn.execute("""
                        INSERT INTO study_plan_tasks
                        (
                            plan_id,
                            title,
                            study_date,
                            duration,
                            completed
                        )
                        VALUES (?, ?, ?, ?, 0)
                    """, (
                        plan_id,
                        task["title"],
                        task["study_date"],
                        task["duration"]
                    ))

                conn.commit()

                flash(
                    "Your topic-based study plan is ready!",
                    "success"
                )

                if compressed:

                    flash(
                        "Limited time before your exam. "
                        "Some topics have shorter study "
                        "sessions than the recommended "
                        "30-minute estimate.",
                        "warning"
                    )

                return redirect(url_for(
                    "planner.planner_home",
                    plan_id=plan_id
                ))

            except ValueError as error:

                conn.rollback()

                flash(str(error), "error")

                return redirect(url_for(
                    "planner.planner_home"
                ))

            except Exception:

                conn.rollback()

                flash(
                    "Study plan could not be created.",
                    "error"
                )

                return redirect(url_for(
                    "planner.planner_home"
                ))

        # ==================================
        # LOAD SAVED PLANS
        # ==================================

        plans = conn.execute("""
            SELECT study_plans.*,
                   courses.name AS course_name,
                   (
                       SELECT COUNT(*)
                       FROM study_plan_tasks
                       WHERE plan_id = study_plans.id
                   ) AS task_count,
                   (
                       SELECT COUNT(*)
                       FROM study_plan_tasks
                       WHERE plan_id = study_plans.id
                       AND completed = 1
                   ) AS completed_count
            FROM study_plans
            JOIN courses
                ON courses.id = study_plans.course_id
            WHERE courses.user_id = ?
            ORDER BY study_plans.id DESC
        """, (user_id,)).fetchall()

        plan_id = request.args.get(
            "plan_id",
            type=int
        )

        if plan_id is None and plans:
            plan_id = plans[0]["id"]

        selected_plan = next(
            (
                plan for plan in plans
                if plan["id"] == plan_id
            ),
            None
        )

        if plan_id is not None and not selected_plan:
            abort(404)

        tasks = []

        if selected_plan:

            tasks = conn.execute("""
                SELECT *
                FROM study_plan_tasks
                WHERE plan_id = ?
                ORDER BY study_date ASC, id ASC
            """, (plan_id,)).fetchall()

        # ==================================
        # GROUP TOPICS BY STUDY DAY
        # ==================================

        grouped_days = {}

        for task in tasks:

            study_date = task["study_date"]

            if study_date not in grouped_days:

                grouped_days[study_date] = {
                    "date": study_date,
                    "tasks": [],
                    "duration": 0,
                    "completed": 0
                }

            grouped_days[study_date]["tasks"].append(
                dict(task)
            )

            grouped_days[study_date]["duration"] += (
                task["duration"]
            )

            grouped_days[study_date]["completed"] += (
                task["completed"]
            )

        days = list(grouped_days.values())

        for day in days:

            day["total"] = len(day["tasks"])

            day["all_completed"] = (
                day["total"] == day["completed"]
            )

            day["formatted_date"] = (
                date.fromisoformat(day["date"])
                .strftime("%d/%m/%Y")
            )

        # ==================================
        # CALCULATE PROGRESS
        # ==================================

        total_tasks = len(tasks)

        completed_tasks = sum(
            task["completed"]
            for task in tasks
        )

        remaining_tasks = (
            total_tasks - completed_tasks
        )

        progress = round(
            completed_tasks / total_tasks * 100
        ) if total_tasks else 0

        days_left = 0

        if selected_plan:

            days_left = max(
                0,
                (
                    date.fromisoformat(
                        selected_plan["exam_date"]
                    ) - date.today()
                ).days
            )

        return render_template(
            "study_planner.html",
            name=session["user_name"],
            courses=courses,
            plans=plans,
            selected_plan=selected_plan,
            tasks=tasks,
            days=days,
            total_tasks=total_tasks,
            completed_tasks=completed_tasks,
            remaining_tasks=remaining_tasks,
            progress=progress,
            days_left=days_left,
            today=date.today().isoformat(),
            tomorrow=(
                date.today() + timedelta(days=1)
            ).isoformat(),
            max_date=(
                date.today() + timedelta(days=365)
            ).isoformat()
        )

    finally:
        conn.close()


# ==========================================
# COMPLETE INDIVIDUAL TOPIC
# ==========================================

@planner_bp.route(
    "/study-planner/tasks/<int:task_id>/toggle",
    methods=["POST"]
)
def toggle_task(task_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    check_planner_csrf()

    completed = (
        1 if request.form.get("completed") == "1"
        else 0
    )

    conn = get_db_connection()

    try:

        task = conn.execute("""
            SELECT study_plan_tasks.*
            FROM study_plan_tasks
            JOIN study_plans
                ON study_plans.id =
                   study_plan_tasks.plan_id
            JOIN courses
                ON courses.id =
                   study_plans.course_id
            WHERE study_plan_tasks.id = ?
            AND courses.user_id = ?
        """, (
            task_id,
            session["user_id"]
        )).fetchone()

        if not task:
            abort(404)

        conn.execute("""
            UPDATE study_plan_tasks
            SET completed = ?
            WHERE id = ?
        """, (
            completed,
            task_id
        ))

        conn.commit()

        plan_id = task["plan_id"]

        if completed and not task["completed"]:

            flash(
                "Great job! Topic completed!",
                "planner_completed"
            )

    finally:
        conn.close()

    return redirect(url_for(
        "planner.planner_home",
        plan_id=plan_id
    ))


# ==========================================
# DELETE STUDY PLAN
# ==========================================

@planner_bp.route(
    "/study-planner/<int:plan_id>/delete",
    methods=["POST"]
)
def delete_plan(plan_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    check_planner_csrf()

    conn = get_db_connection()

    try:

        plan = conn.execute("""
            SELECT study_plans.id
            FROM study_plans
            JOIN courses
                ON courses.id = study_plans.course_id
            WHERE study_plans.id = ?
            AND courses.user_id = ?
        """, (
            plan_id,
            session["user_id"]
        )).fetchone()

        if not plan:
            abort(404)

        conn.execute("""
            DELETE FROM study_plans
            WHERE id = ?
        """, (plan_id,))

        conn.commit()

    finally:
        conn.close()

    flash(
        "Study plan deleted successfully.",
        "success"
    )

    return redirect(url_for(
        "planner.planner_home"
    ))