"""Validate course selections and retain the exact source set of each AI result."""

import math
import re

from flask import abort

from study_sources import grounded_answer, source_pages, verify


def load_sources(conn, primary, extra_ids, user_id):
    try:
        ids = {int(value) for value in extra_ids} | {primary}
    except (TypeError, ValueError):
        abort(400)
    if len(ids) > 5 or any(not mid or mid < 1 or mid > 2**63 - 1 for mid in ids):
        abort(400)
    placeholders = ",".join("?" for _ in ids)
    rows = conn.execute(
        f"""SELECT m.* FROM materials m JOIN courses c ON c.id=m.course_id
        WHERE c.user_id=? AND m.id IN ({placeholders}) ORDER BY m.id""",
        (user_id, *ids),
    ).fetchall()
    if len(rows) != len(ids) or len({row["course_id"] for row in rows}) != 1:
        abort(404)
    return sorted(rows, key=lambda r: r["id"] != primary)


def selection(sources):
    return ",".join(str(i) for i in sorted(m["id"] for m in sources))


def store_set(conn, sources):
    if len(sources) == 1:
        return None
    params = (sources[0]["course_id"], selection(sources))
    conn.execute("INSERT OR IGNORE INTO source_sets(course_id,selection) VALUES(?,?)", params)
    sid = conn.execute(
        "SELECT id FROM source_sets WHERE course_id=? AND selection=?", params
    ).fetchone()[0]
    conn.executemany(
        "INSERT OR IGNORE INTO source_members(set_id,material_id) VALUES(?,?)",
        [(sid, m["id"]) for m in sources],
    )
    return sid


def alternatives(conn, material):
    return conn.execute(
        """SELECT id, filename,page_count FROM materials WHERE course_id=?
         AND id!=? ORDER BY id DESC""",
        (material["course_id"], material["id"]),
    ).fetchall()


def combined_text(sources):
    if len(sources) == 1:
        return sources[0]["content"]
    return "\n\n".join(
        f"Document {i} ({m['filename']})\n{m['content']}" for i, m in enumerate(sources, 1)
    )


def find_passage(reply, sources, language):
    # Resolve the evidence by matching the text, never by trusting a model-supplied file ID.
    excerpt = reply.partition("EVIDENCE:")[2]
    if excerpt and reply.partition("EVIDENCE:")[0].strip() != "NO_EVIDENCE":
        for material in sources:
            quote, page = verify(excerpt, source_pages(material))
            if quote:
                return reply.partition("EVIDENCE:")[0].strip(), quote, page, material["id"]
    return (*grounded_answer(reply, sources[0], language), None)


def set_labels(conn, records):
    """Look up all history labels in bounded batches, without reading PDF bytes."""
    ids = list({r["set_id"] for r in records if r["set_id"]})
    labels = {}
    for start in range(0, len(ids), 500):
        batch = ids[start : start + 500]
        placeholders = ",".join("?" for _ in batch)
        for sid, name in conn.execute(
            f"""SELECT s.set_id,m.filename FROM source_members s JOIN materials m
            ON m.id=s.material_id WHERE s.set_id IN ({placeholders}) ORDER BY s.set_id,m.id""",
            batch,
        ):
            labels.setdefault(sid, []).append(name)
    return {sid: " · ".join(names) for sid, names in labels.items()}


_WORD = re.compile(r"[a-zçğıöşü0-9]{3,}")
_STOP = {
    "the", "and", "for", "what", "how", "why", "does", "with", "this", "that", "are", "was", "from",
    "into", "can", "you", "explain", "between", "difference", "which", "when", "use", "used", "about",
    "nedir", "nasıl", "neden", "için", "ile", "bir", "arasındaki", "fark", "farkı", "açıkla", "olan",
}


def course_sources(conn, material, question, limit=5, budget=100000):
    """Pick the course materials that best match the question, within the prompt budget."""
    terms = set(_WORD.findall(question.casefold())) - _STOP
    rows = conn.execute(
        "SELECT * FROM materials WHERE course_id=? ORDER BY id", (material["course_id"],)
    ).fetchall()

    def score(row):
        text = row["content"].casefold()
        return (sum(math.log1p(text.count(term)) for term in terms), row["id"] == material["id"])

    picked, size = [], 0
    for row in sorted(rows, key=score, reverse=True):
        if len(picked) == limit:
            break
        cost = len(row["content"]) + 60
        if size + cost <= budget:
            picked.append(row)
            size += cost
    return picked or [r for r in rows if r["id"] == material["id"]]


def course_digest(rows, budget=100000):
    """Fit every material of a course into one prompt, giving each a fair share of the budget."""
    texts = {row["id"]: row["content"].strip() for row in rows}
    remaining = budget - 60 * len(rows)
    left = len(rows)
    share = {}
    for row in sorted(rows, key=lambda r: len(texts[r["id"]])):
        take = min(len(texts[row["id"]]), max(remaining // left, 0))
        share[row["id"]] = texts[row["id"]][:take]
        remaining -= take
        left -= 1
    condensed = any(len(share[i]) < len(texts[i]) for i in texts)
    body = "\n\n".join(
        f"Document {i} ({row['filename']})\n{share[row['id']]}" for i, row in enumerate(rows, 1)
    )
    return body, condensed
