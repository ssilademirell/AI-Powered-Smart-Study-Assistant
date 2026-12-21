"""Validate course selections and retain the exact source set of each AI result."""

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
    if excerpt:
        for material in sources:
            quote, page = verify(excerpt, source_pages(material))
            if quote:
                return reply.partition("EVIDENCE:")[0].strip(), quote, page, material["id"]
    return (*grounded_answer(reply, sources[0], language), None)


def set_labels(conn, records):
    labels = {}
    for record in records:
        sid = record["set_id"]
        if sid and sid not in labels:
            labels[sid] = " · ".join(
                r[0]
                for r in conn.execute(
                    """SELECT m.filename FROM materials m
                JOIN source_members s ON m.id=s.material_id WHERE s.set_id=? ORDER BY m.id""",
                    (sid,),
                )
            )
    return labels
