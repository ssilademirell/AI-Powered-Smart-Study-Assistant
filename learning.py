"""Student-owned learning data. Retakes never change first-attempt accuracy."""

from collections import Counter, defaultdict
from datetime import date

from quiz_logic import build_quiz_results


def rows(conn, sql, *args):
    return [dict(row) for row in conn.execute(sql, args)]


def topic_for(question, titles, fallback):
    if question["topic"]:
        return question["topic"]
    text = (question["question"] + " " + question["explanation"]).casefold()
    return next((title for title in titles if title.casefold() in text), fallback)


def question_bank(conn, course_id, titles):
    quizzes = rows(
        conn,
        """
        SELECT q.*, r.source_quiz_id AS parent, m.filename
        FROM quizzes q JOIN materials m ON m.id=q.material_id
        LEFT JOIN quiz_reviews r ON r.review_quiz_id=q.id
        WHERE m.course_id=? AND q.completed=1 ORDER BY q.id
    """,
        course_id,
    )
    bank, origins, trend = {}, {}, []
    for quiz in quizzes:
        missed = []
        if not quiz["parent"]:
            trend.append(quiz)
        for item in build_quiz_results(quiz):
            if item["correct"] < 0 or len(set(item["options"])) < 2 or not item["question"]:
                continue
            if quiz["parent"]:
                # Focused Review keeps the order of missed questions, shuffling only options.
                source = origins.get(quiz["parent"], [])
                if item["idx"] >= len(source):
                    continue
                key = source[item["idx"]]
                original = bank[key]
                original["attempts"] += 1
                original["recovered"] |= item["is_correct"]
            else:
                key = (quiz["id"], item["idx"])
                item.update(
                    qid=quiz["id"],
                    mid=quiz["material_id"],
                    filename=quiz["filename"],
                    topic=topic_for(item, titles, quiz["filename"]),
                    attempts=1,
                    recovered=False,
                    latest=quiz["id"],
                )
                bank[key] = item
            if not item["is_correct"]:
                bank[key]["latest"] = quiz["id"]
                missed.append(key)
        origins[quiz["id"]] = missed
    for attempt in conn.execute(
        """
        SELECT s.quiz_id, s.position, s.correct FROM run_steps s JOIN study_runs r ON r.id=s.run_id
        WHERE r.course_id=? AND s.correct IS NOT NULL AND (r.mode!='exam' OR r.finished IS NOT NULL)
    """,
        (course_id,),
    ):
        question = bank.get((attempt["quiz_id"], attempt["position"]))
        if question:
            question["attempts"] += 1
            question["recovered"] |= bool(attempt["correct"])
    return list(bank.values()), trend


def insights(conn, course):
    cid = course["id"]
    today = date.today()
    topics = rows(
        conn,
        "SELECT title,completed FROM study_topics WHERE course_id=? ORDER BY length(title) DESC",
        cid,
    )
    bank, trend = question_bank(conn, cid, [t["title"] for t in topics])
    stats = defaultdict(Counter)
    mistakes = []
    for q in bank:
        topic = stats[q["topic"]]
        topic["total"] += 1
        topic["correct"] += q["is_correct"]
        if not q["is_correct"]:
            mistakes.append(q)
            topic["open"] += not q["recovered"]
    for name, topic in stats.items():
        topic.setdefault("open", 0)
        topic["accuracy"] = round(100 * topic["correct"] / topic["total"])
        topic["name"] = name
        topic["status"] = (
            "More data needed"
            if topic["total"] < 3
            else "Needs review"
            if topic["accuracy"] < 65
            else "Developing"
            if topic["accuracy"] < 85
            else "Strong"
        )
    ranked = sorted(map(dict, stats.values()), key=lambda t: (-t["open"], t["accuracy"]))
    pending = sorted(
        (q for q in mistakes if not q["recovered"]),
        key=lambda q: (stats[q["topic"]]["accuracy"], -q["attempts"], -q["qid"]),
    )
    cards = rows(
        conn,
        """SELECT f.id, f.material_id, f.due_at FROM flashcards f
        JOIN materials m ON m.id=f.material_id WHERE m.course_id=?
        AND (due_at IS NULL OR due_at<=datetime('now')) ORDER BY due_at,f.id""",
        cid,
    )
    plans = rows(
        conn,
        """SELECT p.*, count(t.id) AS total, coalesce(sum(t.completed),0) AS done
        FROM study_plans p LEFT JOIN study_plan_tasks t ON t.plan_id=p.id
        WHERE p.course_id=? AND p.exam_date>=? GROUP BY p.id ORDER BY exam_date,p.id DESC""",
        cid,
        today.isoformat(),
    )
    for plan in plans:
        plan["days"] = (date.fromisoformat(plan["exam_date"]) - today).days
    tasks = rows(
        conn,
        """SELECT t.* FROM study_plan_tasks t JOIN study_plans p ON t.plan_id=p.id
        WHERE p.course_id=? AND t.completed=0 ORDER BY study_date,t.id""",
        cid,
    )
    materials = rows(
        conn,
        """SELECT id, filename, page_count, last_opened, uploaded_at FROM materials
        WHERE course_id=? ORDER BY coalesce(last_opened,uploaded_at) DESC,id DESC""",
        cid,
    )
    correct = sum(q["is_correct"] for q in bank)
    course.update(
        topics=topics,
        covered=sum(t["completed"] for t in topics),
        bank=bank,
        trend=sorted(
            trend, key=lambda q: (q["finished_at"] or q["created_at"], q["id"]), reverse=True
        ),
        mistakes=mistakes[::-1],
        pending=pending,
        stats=ranked,
        cards=cards,
        tasks=tasks,
        materials=materials,
        exam=plans[0] if plans else None,
        correct=correct,
        accuracy=round(100 * correct / len(bank)) if bank else None,
        overdue=sum(t["study_date"] < today.isoformat() for t in tasks),
    )
    recommend(course)
    return course


def recommend(course):
    """Rank urgency and actionable work. All reasons are visible to the student."""
    exam, pending, cards, tasks = (course[k] for k in ("exam", "pending", "cards", "tasks"))
    due = [t for t in tasks if t["study_date"] <= date.today().isoformat()]
    reasons, priority = [], 0
    if pending:
        priority += 35 + min(20, 4 * len(pending))
        reasons.append(
            f"{len(pending)} missed question{'s' if len(pending) != 1 else ''} to revisit"
        )
    if exam:
        priority += max(0, 42 - 6 * exam["days"])
        reasons.append(
            "exam today"
            if not exam["days"]
            else f"exam in {exam['days']} day{'s' if exam['days'] != 1 else ''}"
        )
    if cards:
        priority += 12 + min(12, len(cards))
        reasons.append(f"{len(cards)} card{'s' if len(cards) != 1 else ''} due")
    if due:
        priority += 22 + min(10, 5 * course["overdue"])
        reasons.append(f"{len(due)} plan task{'s' if len(due) != 1 else ''} due")
    if course["bank"]:
        priority += (100 - course["accuracy"]) // 5
    if pending:
        title = "Review " + pending[0]["topic"]
    elif cards:
        title = "Refresh your flashcards"
    elif due:
        title = due[0]["title"]
    elif course["bank"]:
        title = "Practice " + course["stats"][0]["name"]
    else:
        title = (
            "Read " + course["materials"][0]["filename"]
            if course["materials"]
            else "Add a study material"
        )
    course.update(
        priority=priority,
        focus=title,
        reason=" · ".join(reasons) or "Build on your latest material",
    )


def overview(conn, user_id):
    courses = [
        insights(conn, c)
        for c in rows(conn, "SELECT * FROM courses WHERE user_id=? ORDER BY id DESC", user_id)
    ]
    available = [c for c in courses if c["materials"] or c["tasks"]]
    focus = max(available, key=lambda c: c["priority"], default=None)
    tasks = [dict(t, course_name=c["name"]) for c in courses for t in c["tasks"]]
    upcoming = sorted([c for c in courses if c["exam"]], key=lambda c: c["exam"]["days"])
    recent = sorted(
        [dict(m, course_name=c["name"]) for c in courses for m in c["materials"]],
        key=lambda m: (m["last_opened"] or m["uploaded_at"], m["id"]),
        reverse=True,
    )
    active = rows(
        conn,
        """SELECT r.*, c.name FROM study_runs r JOIN courses c ON c.id=r.course_id
        WHERE c.user_id=? AND r.finished IS NULL AND EXISTS (SELECT 1 FROM run_steps s WHERE s.run_id=r.id)
        ORDER BY r.id DESC""",
        user_id,
    )
    reviews = {
        r["source_quiz_id"]: r["review_quiz_id"]
        for r in conn.execute(
            """
        SELECT r.* FROM quiz_reviews r JOIN quizzes q ON q.id=r.review_quiz_id
        JOIN materials m ON m.id=q.material_id JOIN courses c ON c.id=m.course_id
        WHERE c.user_id=? AND q.completed=0""",
            (user_id,),
        )
    }
    pending = [q for c in courses for q in c["pending"]]
    latest = max((q["latest"] for q in pending), default=None)
    return dict(
        courses=courses,
        focus=focus,
        upcoming=upcoming,
        recent=recent,
        active=active,
        next_task=min(tasks, key=lambda t: (t["study_date"], t["id"]), default=None),
        pending=pending,
        latest=latest,
        review_id=reviews.get(latest),
        due_cards=sum(len(c["cards"]) for c in courses),
        overdue=sum(c["overdue"] for c in courses),
        today=date.today(),
    )


def prioritize(tasks, course):
    weak = [
        t["name"].casefold() for t in course["stats"] if t["open"] or t["status"] == "Needs review"
    ]

    def rank(task):
        title = task["title"].casefold()
        return next(
            (i for i, topic in enumerate(weak) if topic in title or title in topic), len(weak)
        )

    return sorted(tasks, key=rank)
