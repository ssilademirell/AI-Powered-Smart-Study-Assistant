"""Reconstruct each question's history while preserving its first score."""

from collections import defaultdict
from datetime import date, datetime, timedelta

from quiz_logic import build_quiz_results


def topic_for(question, titles, fallback):
    if question["topic"]:
        return question["topic"]
    text = (question["question"] + " " + question["explanation"]).casefold()
    return next((title for title in titles if title.casefold() in text), fallback)


def record_state(question, events, today):
    # Legacy rows predate attempt_order. Use their UTC timestamps first.
    events.sort(key=lambda event: (event["time"], event["order"], event["id"]))
    last = events[-1]
    missed = [event for event in events if not event["right"]]
    wins = 0
    for event in reversed(events):
        if not event["right"]:
            break
        wins += 1
    question.update(
        attempts=len(events),
        missed=bool(missed),
        recovered=bool(missed and last["right"]),
        reopened=not last["right"] and any(e["right"] for e in events[:-1]),
        current=last["right"],
        last_event=last,
        latest=last["id"] if last["type"] == "quiz" else None,
        history=events,
        due=False,
        next_review=None,
        checked=False,
    )
    if missed and wins:
        days = (1, 3, 7, 14, 30)[min(wins - 1, 4)]
        due = datetime.fromtimestamp(last["time"]).date() + timedelta(days=days)
        question.update(
            due=due <= today,
            next_review=due.isoformat(),
            checked=any(e["type"] == "variant" for e in events[-wins:]),
        )


def question_bank(conn, course_id, titles):
    quizzes = conn.execute(
        """
        SELECT q.*, r.source_quiz_id AS parent, m.filename, a.id AS seq,
               CAST(strftime('%s',coalesce(q.finished_at,q.created_at)) AS INTEGER) AS stamp
        FROM quizzes q JOIN materials m ON m.id=q.material_id
        LEFT JOIN quiz_reviews r ON r.review_quiz_id=q.id
        LEFT JOIN attempt_order a ON a.quiz_id=q.id
        WHERE m.course_id=? AND q.completed=1 ORDER BY q.id
    """,
        (course_id,),
    )
    bank, origins, trend, references = {}, {}, [], {}
    events = defaultdict(list)
    for row in quizzes:
        quiz = dict(row)
        qid = quiz["id"]
        missed = []
        if not quiz["parent"] and not quiz["origin"]:
            trend.append(
                {
                    k: quiz[k]
                    for k in (
                        "id",
                        "filename",
                        "score",
                        "question_count",
                        "finished_at",
                        "created_at",
                        "kind",
                        "difficulty",
                    )
                }
            )
        for item in build_quiz_results(quiz):
            if item["correct"] < 0 or len(set(item["options"])) < 2 or not item["question"]:
                continue
            index = item["idx"]
            if quiz["parent"]:
                # A focused review preserves the source order of missed questions.
                source = origins.get(quiz["parent"], [])
                if index >= len(source):
                    continue
                key = source[index]
            elif quiz["origin"]:
                key = references.get((quiz["origin"], quiz["origin_position"]))
                if key is None:
                    continue
            else:
                key = (qid, index)
                filename = item["source_name"] or quiz["filename"]
                item.update(
                    qid=qid,
                    diagnostic=quiz["kind"] == "diagnostic",
                    course_id=course_id,
                    mid=item["source_id"] or quiz["material_id"],
                    filename=filename,
                    topic=topic_for(item, titles, filename),
                )
                bank[key] = item
            references[(qid, index)] = key
            if not item["is_correct"]:
                missed.append(key)
            events[key].append(
                dict(
                    time=quiz["stamp"] or 0,
                    order=quiz["seq"] or 0,
                    id=qid,
                    type="variant" if quiz["origin"] else "quiz",
                    right=item["is_correct"],
                )
            )
        origins[qid] = missed
    for step in conn.execute(
        """
        SELECT s.*,a.id AS seq FROM run_steps s JOIN study_runs r ON r.id=s.run_id
        LEFT JOIN attempt_order a ON a.step_id=s.id
        WHERE r.course_id=? AND s.correct IS NOT NULL AND (r.mode!='exam' OR r.finished IS NOT NULL)
    """,
        (course_id,),
    ):
        key = references.get((step["quiz_id"], step["position"]))
        if key is not None:
            events[key].append(
                dict(
                    time=step["answered"] or 0,
                    order=step["seq"] or 0,
                    id=step["id"],
                    type="session",
                    right=bool(step["correct"]),
                )
            )
    today = date.today()
    for key, question in bank.items():
        record_state(question, events[key], today)
    return list(bank.values()), trend


def topic_progress(bank):
    groups = defaultdict(list)
    for q in bank:
        groups[q["topic"]].append(q)
    result = {}
    for title, questions in groups.items():
        correct = sum(q["is_correct"] for q in questions)
        current = sum(q["current"] for q in questions)
        total = len(questions)
        accuracy = round(100 * current / total)
        status = "Strong"
        if total < 3:
            status = "More data needed"
        elif accuracy < 65:
            status = "Needs review"
        elif accuracy < 85:
            status = "Developing"
        result[title] = dict(
            name=title,
            total=total,
            correct=correct,
            accuracy=round(100 * correct / total),
            open=total - current,
            current=current,
            now=accuracy,
            status=status,
            due=sum(q["due"] for q in questions),
        )
    return result
