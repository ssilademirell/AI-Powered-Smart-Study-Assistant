"""Student-owned learning data. Retakes never change first-attempt accuracy."""

from datetime import date

from attempts import question_bank, topic_progress


def rows(conn, sql, *args):
    return [dict(row) for row in conn.execute(sql, args)]


def insights(conn, course):
    cid = course["id"]
    today = date.today()
    topics = rows(
        conn,
        "SELECT title,completed FROM study_topics WHERE course_id=? ORDER BY length(title) DESC",
        cid,
    )
    bank, trend = question_bank(conn, cid, [t["title"] for t in topics])
    stats = topic_progress(bank)
    mistakes = [q for q in bank if q["missed"]]
    ranked = sorted(stats.values(), key=lambda t: (-t["open"], t["now"]))
    pending = sorted(
        (q for q in mistakes if not q["current"]),
        key=lambda q: (stats[q["topic"]]["now"], -q["attempts"], -q["qid"]),
    )
    rechecks = sorted((q for q in bank if q["due"]), key=lambda q: q["next_review"])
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
        WHERE p.course_id=? AND p.exam_date>=? AND t.completed=0 ORDER BY study_date,t.id""",
        cid,
        today.isoformat(),
    )
    materials = rows(
        conn,
        """SELECT id, filename, page_count, last_opened, uploaded_at,length(content) AS size FROM materials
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
        rechecks=rechecks,
        current=sum(q["current"] for q in bank),
        untested=[
            t["title"]
            for t in topics
            if not any(
                t["title"].casefold() in name.casefold() or name.casefold() in t["title"].casefold()
                for name in stats
            )
        ],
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


def review_progress(conn, course_id, *, quiz_id=None, step_ids=()):
    """Only show a follow-up date while this attempt still determines it."""
    bank, _ = question_bank(conn, course_id, [])
    step_ids = set(step_ids)
    next_checks = []
    for q in bank:
        last = q["last_event"]
        matches = last["id"] in step_ids if last["type"] == "session" else last["id"] == quiz_id
        if matches and q["recovered"]:
            next_checks.append(q["next_review"])
    if next_checks:
        return dict(
            original=sum(q["is_correct"] for q in bank),
            current=sum(q["current"] for q in bank),
            total=len(bank),
            follow_up=min(next_checks),
        )


def recommend(course):
    """Rank urgency and actionable work. Show the two most useful reasons."""
    exam, pending, cards, tasks = (course[k] for k in ("exam", "pending", "cards", "tasks"))
    due = [t for t in tasks if t["study_date"] <= date.today().isoformat()]
    reasons, priority = [], 0
    if pending:
        priority += 35 + min(20, 4 * len(pending))
        reasons.append(
            f"{len(pending)} missed question{'s' if len(pending) != 1 else ''} to revisit"
        )
    if course["rechecks"]:
        priority += 24
        reasons.append(f"{len(course['rechecks'])} follow-up checks due")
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
        priority += round(20 * (1 - course["current"] / len(course["bank"])))
    if pending:
        title = "Review " + pending[0]["topic"]
    elif course["rechecks"]:
        title = "Revisit " + course["rechecks"][0]["topic"]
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
        reason=" · ".join(reasons[:2]) or "Build on your latest material",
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
        [
            dict(m, course_id=c["id"], course_name=c["name"])
            for c in courses
            for m in c["materials"]
        ],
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
    for course in courses:
        course["review_id"] = next(
            (reviews[q["latest"]] for q in course["pending"] if q["latest"] in reviews), None
        )
    unfinished = rows(
        conn,
        """SELECT q.id,q.kind,q.question_count,q.draft,m.filename,c.name,c.id AS course_id
        FROM quizzes q JOIN materials m ON q.material_id=m.id JOIN courses c ON m.course_id=c.id
        WHERE c.user_id=? AND q.completed=0 AND coalesce(q.kind,'')!='diagnostic' AND q.id NOT IN (SELECT review_quiz_id FROM quiz_reviews)
        ORDER BY q.id DESC""",
        user_id,
    )
    next_miss = max(
        pending,
        key=lambda q: (q["last_event"]["time"], q["last_event"]["order"], q["qid"]),
        default=None,
    )
    latest = next_miss["latest"] if next_miss else None
    return dict(
        courses=courses,
        focus=focus,
        upcoming=upcoming,
        recent=recent,
        active=active,
        unfinished=unfinished,
        next_task=min(tasks, key=lambda t: (t["study_date"], t["id"]), default=None),
        pending=pending,
        next_miss=next_miss,
        latest=latest,
        review_id=reviews.get(latest),
        followups=sum(len(c["rechecks"]) for c in courses),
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
