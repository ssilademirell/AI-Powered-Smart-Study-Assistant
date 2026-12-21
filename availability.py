"""Optional shared time budget for the student's active study plans."""

from collections import defaultdict
from datetime import date, timedelta

from learning import insights, prioritize, rows

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
FINAL = "Final Review & Quick Practice"


def limits_for(conn, uid):
    records = conn.execute(
        "SELECT minutes FROM weekly_limits WHERE user_id=? ORDER BY weekday", (uid,)
    ).fetchall()
    return [r[0] for r in records] if len(records) == 7 else None


def week_view(conn, uid, limits):
    today = date.today()
    days = {}
    for index in range(7):
        day = today + timedelta(days=index)
        days[day.isoformat()] = dict(
            label=day.strftime("%a %d"), limit=limits[day.weekday()], used=0, done=0, allocations=[]
        )
    for task in conn.execute(
        """SELECT c.id,c.name,t.study_date,sum(t.duration) minutes,
            sum(t.completed*t.duration) done FROM study_plan_tasks t
            JOIN study_plans p ON p.id=t.plan_id JOIN courses c ON p.course_id=c.id
            WHERE c.user_id=? AND t.study_date BETWEEN ? AND ?
            GROUP BY c.id,t.study_date ORDER BY t.study_date,c.name""",
        (uid, min(days), max(days)),
    ):
        slot = days[task["study_date"]]
        slot["used"] += task["minutes"]
        slot["done"] += task["done"]
        slot["allocations"].append((task["name"], task["minutes"]))
    return list(days.values())


def allocate(tasks, limits, today, by_size=False):
    """Try an interleaved schedule first, then size-first packing for tight weeks."""
    remaining = {}
    by_plan = defaultdict(int)
    for offset in range(365):
        day = today + timedelta(days=offset)
        remaining[day.isoformat()] = limits[day.weekday()]
    pending = []
    for t in tasks:
        day = t["study_date"]
        if t["completed"]:
            if day in remaining:
                remaining[day] -= t["duration"]
                by_plan[t["plan_id"], day] += t["duration"]
        else:
            pending.append(t)

    # Reserve final reviews as close to each deadline as possible. Earlier exams
    # come first. Alternate topics across plans sharing a deadline.
    def priority(t):
        if by_size:
            return (t["exam_date"], -t["duration"], t["rank"], t["id"])
        return (t["exam_date"], t["title"] != FINAL, t["rank"], -t["weak"], t["plan_id"])

    changes = []
    placed = defaultdict(list)
    for task in sorted(pending, key=priority):
        pid = task["plan_id"]
        duration = task["duration"]
        slots = reversed(remaining) if task["title"] == FINAL else iter(remaining)
        day = next(
            (
                d
                for d in slots
                if d < task["exam_date"]
                and remaining[d] >= duration
                and by_plan[pid, d] + duration <= task["daily_minutes"]
            ),
            None,
        )
        if day is None:
            return None
        remaining[day] -= duration
        by_plan[pid, day] += duration
        changes.append((day, task["id"]))
        placed[pid].append((task["title"] == FINAL, day))
    for schedule in placed.values():
        if any(final and day < max(d for _, d in schedule) for final, day in schedule):
            return None
    return changes


def rebalance(conn, uid, limits, new_plan=None):
    today = date.today()
    tasks = rows(
        conn,
        """SELECT t.*,p.daily_minutes,p.course_id,p.exam_date FROM study_plan_tasks t
        JOIN study_plans p ON p.id=t.plan_id JOIN courses c ON c.id=p.course_id
        WHERE c.user_id=? AND (p.exam_date>? OR (t.completed=1 AND t.study_date>=?))
        ORDER BY p.id,t.study_date,t.id""",
        uid,
        today.isoformat(),
        today.isoformat(),
    )
    groups = defaultdict(list)
    for t in tasks:
        if not t["completed"]:
            groups[t["plan_id"]].append(t)
    courses = {}
    for group in groups.values():
        cid = group[0]["course_id"]
        if cid not in courses:
            courses[cid] = insights(conn, {"id": cid})
        course = courses[cid]
        for rank, item in enumerate(prioritize(group, course)):
            item.update(rank=rank, weak=len(course["pending"]))
    # Only a newly generated plan can be compressed. Existing task lengths and
    # completed work must survive even when the requested week cannot fit.
    original = {t["id"]: t["duration"] for t in tasks if t["plan_id"] == new_plan}
    for cap in [None, 30, 20, 15, 10] if new_plan else [None]:
        if cap:
            for t in groups[new_plan]:
                t["duration"] = min(t["duration"], cap)
        for by_size in (False, True):
            changes = allocate(tasks, limits, today, by_size)
            if changes is None:
                continue
            conn.executemany("UPDATE study_plan_tasks SET study_date=? WHERE id=?", changes)
            resized = [
                (t["duration"], t["id"])
                for t in groups.get(new_plan, [])
                if t["duration"] != original[t["id"]]
            ]
            conn.executemany("UPDATE study_plan_tasks SET duration=? WHERE id=?", resized)
            return bool(resized)
    raise ValueError(
        "Could not fit all tasks before the exams. Allow more time on study days or reduce the workload. Your plans and availability are unchanged."
    )
