"""Time-boxed practice with saved, server-side progress and optional exam deadlines."""

import json
import random
import time
from datetime import date

from flask import abort

from flashcards_routes import rate_card
from learning import prioritize, rows
from quiz_logic import build_quiz_results


def build_steps(course, mode, minutes, count=10, material=None):
    steps = []
    budget = minutes
    seen = set()

    def add(kind, cost, **kwargs):
        nonlocal budget
        if mode in ("focus", "retry") and cost > budget:
            return
        steps.append(dict(kind=kind, minutes=cost, **kwargs))
        budget -= cost

    def question(q):
        key = q["question"].casefold()
        if key in seen:
            return
        seen.add(key)
        order = list(range(len(q["options"])))
        random.shuffle(order)
        add(
            "question",
            2,
            material_id=q["mid"],
            quiz_id=q["qid"],
            position=q["idx"],
            arrangement=json.dumps(order),
        )

    bank = list(course["bank"])
    random.shuffle(bank)
    cards = [c for c in course["cards"] if not material or c["material_id"] == material]
    if mode == "exam":
        # Round robin across topics so one large chapter cannot crowd out the rest.
        topics = {}
        for q in bank:
            topics.setdefault(q["topic"], []).append(q)
        while topics and len(steps) < count:
            for key in list(topics):
                question(topics[key].pop())
                if not topics[key]:
                    del topics[key]
                if len(steps) == count:
                    break
        return steps
    if mode == "cards":
        for c in cards[:count]:
            add("card", 1, card_id=c["id"], material_id=c["material_id"])
        return steps

    priority = course["pending"] + course["rechecks"]
    if mode == "retry":
        for q in priority[:count]:
            question(q)
        return steps
    available = [q for q in bank if not q["recovered"] or q["due"]]
    if not priority and available and not cards:
        ranks = {t["name"]: i for i, t in enumerate(course["stats"])}
        question(min(available, key=lambda q: ranks[q["topic"]]))
    for q in priority[: max(1, minutes // 5)]:
        question(q)
    card_limit = max(1, minutes // 4)
    for c in cards[:card_limit]:
        add("card", 1, card_id=c["id"], material_id=c["material_id"])
    today = date.today().isoformat()
    for task in prioritize([t for t in course["tasks"] if t["study_date"] <= today], course):
        if task["duration"] <= budget:
            add("task", task["duration"], task_id=task["id"])
            break
    for q in priority + available:
        question(q)
        if budget < 3:
            break
    for c in cards[card_limit:]:
        if budget <= 0:
            break
        add("card", 1, card_id=c["id"], material_id=c["material_id"])
    # A short text warrants a short task. Never pad a run with duplicate questions.
    preferred = priority[0]["mid"] if priority else None
    for m in sorted(course["materials"], key=lambda m: m["id"] != preferred):
        if budget < 1:
            break
        duration = min(5, max(1, (m["size"] + 899) // 900), budget)
        add("read", duration, material_id=m["id"])
        if budget:
            add("recall", min(2, budget), material_id=m["id"])

    return steps


def start_run(conn, course, mode, minutes, count, material):
    steps = build_steps(course, mode, minutes, count, material)
    if not steps:
        return None
    if mode == "retry":
        mode = "focus"
        minutes = sum(step["minutes"] for step in steps)
    now = int(time.time())
    deadline = now + minutes * 60 if minutes and mode == "exam" else None
    rid = conn.execute(
        """INSERT INTO study_runs(course_id,mode,minutes,started,deadline)
        VALUES(?,?,?,?,?)""",
        (course["id"], mode, minutes, now, deadline),
    ).lastrowid
    for step in steps:
        conn.execute(
            """INSERT INTO run_steps(run_id,kind,material_id,quiz_id,position,
            arrangement,card_id,task_id,minutes) VALUES(?,?,?,?,?,?,?,?,?)""",
            [rid]
            + [
                step.get(k)
                for k in (
                    "kind",
                    "material_id",
                    "quiz_id",
                    "position",
                    "arrangement",
                    "card_id",
                    "task_id",
                    "minutes",
                )
            ],
        )
    return rid


def enrich(conn, step):
    if step["kind"] == "question":
        row = conn.execute("SELECT * FROM quizzes WHERE id=?", (step["quiz_id"],)).fetchone()
        q = build_quiz_results(row)[step["position"]]
        order = json.loads(step["arrangement"])
        step.update(
            question=q["question"],
            options=[q["options"][i] for i in order],
            solution=order.index(q["correct"]),
            explanation=q["explanation"],
            topic=q["topic"],
            source_name=q["source_name"],
            quote=q["quote"],
            page=q["page"],
        )
    elif step["kind"] == "card":
        step.update(
            conn.execute(
                "SELECT question,answer FROM flashcards WHERE id=?", (step["card_id"],)
            ).fetchone()
        )
    elif step["kind"] in ("read", "recall"):
        step.update(
            conn.execute(
                """SELECT filename, coalesce(
            (SELECT content FROM summaries WHERE material_id=m.id AND set_id IS NULL ORDER BY id DESC LIMIT 1),
            m.content) AS reading FROM materials m WHERE id=?""",
                (step["material_id"],),
            ).fetchone()
        )
        # A long source should not turn a five-minute break into a full lecture.
        words = step["reading"].split()
        limit = 160 * step["minutes"]
        if len(words) > limit:
            step["reading"] = " ".join(words[:limit]) + "…"
            step["excerpt"] = True
    else:
        step.update(
            conn.execute(
                "SELECT title FROM study_plan_tasks WHERE id=?", (step["task_id"],)
            ).fetchone()
        )
    return step


def load_run(conn, uid, rid):
    result = rows(
        conn,
        """SELECT r.*, c.name FROM study_runs r JOIN courses c ON c.id=r.course_id
        WHERE r.id=? AND c.user_id=?""",
        rid,
        uid,
    )
    if not result:
        abort(404)
    run = result[0]
    steps = rows(conn, "SELECT * FROM run_steps WHERE run_id=? ORDER BY id", rid)
    current = next((s for s in steps if s["answered"] is None), None)
    expired = run["deadline"] is not None and time.time() >= run["deadline"]
    if not run["finished"] and (not current or expired):
        finish(conn, rid)
        run["finished"] = int(time.time())
    if run["finished"]:
        current = None
        for s in steps:
            if s["kind"] == "question":
                enrich(conn, s)
    else:
        enrich(conn, current)
    run.update(
        steps=steps,
        current=current,
        total=len(steps),
        answered=sum(s["answered"] is not None for s in steps),
        questions=sum(s["kind"] == "question" for s in steps),
        score=sum(s["correct"] == 1 for s in steps),
        estimate=sum(s["minutes"] for s in steps),
    )
    return run


def finish(conn, rid):
    conn.execute(
        "UPDATE study_runs SET finished=? WHERE id=? AND finished IS NULL", (int(time.time()), rid)
    )


def submit_step(conn, uid, run, step_id, value):
    step = run["current"]
    if not step or step_id != step["id"]:
        return
    if run["deadline"] and time.time() >= run["deadline"]:
        finish(conn, run["id"])
        return
    correct = None
    if step["kind"] == "question":
        if value not in map(str, range(len(step["options"]))):
            abort(400)
        correct = int(int(value) == step["solution"])
    elif step["kind"] == "card":
        rate_card(conn, step["card_id"], value, uid)
    else:
        if value != "done":
            abort(400)
        if step["kind"] == "task":
            conn.execute("UPDATE study_plan_tasks SET completed=1 WHERE id=?", (step["task_id"],))
    conn.execute(
        "UPDATE run_steps SET response=?, correct=?, answered=? WHERE id=?",
        (value, correct, int(time.time()), step_id),
    )
    if run["answered"] + 1 == run["total"]:
        finish(conn, run["id"])
