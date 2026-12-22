"""Time-boxed practice with saved, server-side progress and optional exam deadlines."""

import json
import random
import time
from datetime import date

from flask import abort

from flashcards_routes import rate_card
from learning import prioritize, rows
from quiz_logic import build_quiz_results
from study_sources import excerpt_around, normalize
from task_progress import set_task_done


def build_steps(course, mode, minutes, count=10, material=None, *, preview=False):
    steps = []
    budget = minutes
    seen = set()

    def add(kind, cost, **kwargs):
        nonlocal budget
        if mode == "focus" and cost > budget:
            return
        steps.append(dict(kind=kind, minutes=cost, **kwargs))
        budget -= cost

    def question(q):
        key = (q["qid"], q["idx"]) if mode == "retry" else q["question"].casefold()
        if key in seen:
            return
        seen.add(key)
        order = list(range(len(q["options"])))
        if not preview:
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
    if not preview:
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
        for q in priority:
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
    # Pair one difficult question with the passage it came from, before more drills.
    target = next((q for q in priority if q["quote"]), None)
    if target and budget:
        add("read", 1, material_id=target["mid"], quiz_id=target["qid"], position=target["idx"])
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
        if target and m["id"] == target["mid"]:
            continue
        duration = min(5, max(1, (m["size"] + 899) // 900), budget)
        add("read", duration, material_id=m["id"])
        if budget:
            add("recall", min(2, budget), material_id=m["id"])

    return steps


def session_preview(course):
    labels = {
        "question": "question",
        "card": "card",
        "task": "task",
        "read": "reading",
        "recall": "recall exercise",
    }
    preview = {}
    for minutes in (5, 15, 30, 60):
        steps = build_steps(course, "focus", minutes, preview=True)
        counts = {}
        for step in steps:
            kind = step["kind"]
            counts[kind] = counts.get(kind, 0) + 1
        parts = [f"{n} {labels[kind]}{'s' if n > 1 else ''}" for kind, n in counts.items()]
        estimate = sum(step["minutes"] for step in steps)
        if estimate < minutes:
            parts.append(f"~{estimate} min")
        preview[minutes] = " · ".join(parts)
    return preview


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
        if step["kind"] == "read" and not step.get("quiz_id"):
            last = conn.execute(
                """SELECT position,minutes FROM run_steps
                WHERE material_id=? AND kind='read' AND answered IS NOT NULL AND quiz_id IS NULL
                ORDER BY answered DESC,id DESC LIMIT 1""",
                (step["material_id"],),
            ).fetchone()
            start = (last["position"] or 0) + 160 * last["minutes"] if last else 0
            if start:
                content = conn.execute(
                    "SELECT content FROM materials WHERE id=?", (step["material_id"],)
                ).fetchone()[0]
                if start >= len(content.split()):
                    start = 0
            step["position"] = start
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
        material = conn.execute(
            "SELECT filename,content FROM materials WHERE id=?", (step["material_id"],)
        ).fetchone()
        step["filename"] = material["filename"]
        content = normalize(material["content"])
        if step["quiz_id"]:
            source = conn.execute("SELECT * FROM quizzes WHERE id=?", (step["quiz_id"],)).fetchone()
            q = build_quiz_results(source)[step["position"]]
            step["passage"] = excerpt_around(content, q["quote"])
            step["topic"] = q["topic"]
            step["page"] = q["page"]
        # Recall uses the same excerpt the student just read.
        reading = step
        if step["kind"] == "recall":
            reading = (
                conn.execute(
                    """SELECT position,minutes FROM run_steps WHERE run_id=?
                AND material_id=? AND kind='read' AND id<? ORDER BY id DESC LIMIT 1""",
                    (step["run_id"], step["material_id"], step["id"]),
                ).fetchone()
                or step
            )
        words = content.split()
        start = reading["position"] or 0
        if start >= len(words) or step["quiz_id"]:
            start = 0
        stop = start + 160 * reading["minutes"]
        step["reading"] = (
            ("… " if start else "")
            + " ".join(words[start:stop])
            + (" …" if stop < len(words) else "")
        )
        step["excerpt"] = bool(start or stop < len(words))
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
            set_task_done(conn, step["task_id"], 1)
    conn.execute(
        "UPDATE run_steps SET response=?, correct=?, answered=? WHERE id=?",
        (value, correct, int(time.time()), step_id),
    )
    if run["answered"] + 1 == run["total"]:
        finish(conn, run["id"])
