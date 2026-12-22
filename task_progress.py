"""Keep exam tasks and their course topics connected across all entry points."""

import re
import unicodedata
from datetime import date


def clean_topic(title):

    title = unicodedata.normalize("NFKC", str(title or ""))

    title = "".join(char for char in title if unicodedata.category(char) != "Cf")

    title = re.sub(r"\s+", " ", title).strip()

    title = re.sub(
        r"^(slide|page|slayt|sayfa)\s*"
        r"\d+\s*[:.\-–—]?\s*",
        "",
        title,
        flags=re.IGNORECASE,
    )

    title = re.sub(r"^\d+(?:\.\d+)*[.)]?\s+", "", title)

    title = re.sub(r"\s*\((continued|cont\.?|devam)\)\s*$", "", title, flags=re.IGNORECASE)

    title = re.sub(r"\s*[-–—:]?\s+(continued|devam)\s*$", "", title, flags=re.IGNORECASE)

    return title.strip(" •–-:;")


def link_existing_tasks(conn):
    """Link unambiguous headings in older databases without changing past scores."""
    topics = {}
    for row in conn.execute("SELECT id,course_id,title FROM study_topics"):
        key = (row["course_id"], clean_topic(row["title"]).casefold())
        topics[key] = row["id"] if key not in topics else None
    links = []
    for row in conn.execute("""SELECT t.id,t.title,p.course_id FROM study_plan_tasks t
            JOIN study_plans p ON p.id=t.plan_id WHERE t.title!='Final Review & Quick Practice'"""):
        topic = topics.get((row["course_id"], clean_topic(row["title"]).casefold()))
        if topic is not None:
            links.append((topic, row["id"]))
    conn.executemany("UPDATE study_plan_tasks SET topic_id=? WHERE id=?", links)


def set_task_done(conn, task_id, completed):
    conn.execute("UPDATE study_plan_tasks SET completed=? WHERE id=?", (completed, task_id))
    # Separate exams can schedule the same topic. Undo only clears its studied
    # flag when no other completed task is still linked to that topic.
    conn.execute(
        """UPDATE study_topics SET completed=EXISTS(
        SELECT 1 FROM study_plan_tasks WHERE topic_id=study_topics.id AND completed=1)
        WHERE id=(SELECT topic_id FROM study_plan_tasks WHERE id=?)""",
        (task_id,),
    )


def set_topic_done(conn, course_id, topic_id, completed):
    conn.execute(
        "UPDATE study_topics SET completed=? WHERE course_id=? AND id=?",
        (completed, course_id, topic_id),
    )
    conn.execute(
        """UPDATE study_plan_tasks SET completed=?
        WHERE topic_id=? AND plan_id IN
        (SELECT id FROM study_plans WHERE course_id=? AND exam_date>=?)""",
        (completed, topic_id, course_id, date.today().isoformat()),
    )
