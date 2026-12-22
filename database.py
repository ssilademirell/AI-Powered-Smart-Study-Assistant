import sqlite3
from pathlib import Path

from task_progress import link_existing_tasks

DATABASE = Path(__file__).resolve().parent / "study.db"


def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS courses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            code TEXT NOT NULL,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id)
                REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS materials (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            content TEXT NOT NULL,
            pdf_data BLOB NOT NULL,
            page_count INTEGER NOT NULL,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (course_id)
                REFERENCES courses(id) ON DELETE CASCADE
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS summaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            material_id INTEGER NOT NULL,
            language TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (material_id)
                REFERENCES materials(id) ON DELETE CASCADE
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            material_id INTEGER NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            language TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (material_id)
                REFERENCES materials(id) ON DELETE CASCADE
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS quizzes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            material_id INTEGER NOT NULL,
            language TEXT NOT NULL,
            difficulty TEXT NOT NULL,
            question_count INTEGER NOT NULL,
            questions TEXT NOT NULL,
            student_answers TEXT,
            score INTEGER,
            completed INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (material_id)
                REFERENCES materials(id) ON DELETE CASCADE
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS quiz_reviews (
            source_quiz_id INTEGER PRIMARY KEY,
            review_quiz_id INTEGER NOT NULL UNIQUE,
            FOREIGN KEY (source_quiz_id)
                REFERENCES quizzes(id) ON DELETE CASCADE,
            FOREIGN KEY (review_quiz_id)
                REFERENCES quizzes(id) ON DELETE CASCADE
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS study_topics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (course_id)
                REFERENCES courses(id)
                ON DELETE CASCADE
        )
    """)

    conn.commit()
    conn.close()
    init_flashcards()
    init_study_planner()
    upgrade_workspace()


def init_flashcards():

    conn = get_db_connection()

    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS flashcards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                material_id INTEGER NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                mastered INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                UNIQUE(material_id, question),

                FOREIGN KEY (material_id)
                    REFERENCES materials(id)
                    ON DELETE CASCADE
            )
        """)

        conn.commit()

    finally:
        conn.close()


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


def upgrade_workspace():
    """Additive migrations also run on databases from the original prototype."""
    conn = get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""CREATE TABLE IF NOT EXISTS source_sets (
            id INTEGER PRIMARY KEY, course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
            selection TEXT NOT NULL, UNIQUE(course_id, selection)
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS source_members (
            set_id INTEGER NOT NULL REFERENCES source_sets(id) ON DELETE CASCADE,
            material_id INTEGER NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
            PRIMARY KEY(set_id, material_id)
        )""")
        conn.execute("""CREATE TRIGGER IF NOT EXISTS remove_related_sets BEFORE DELETE ON materials
            BEGIN DELETE FROM source_sets WHERE id IN
            (SELECT set_id FROM source_members WHERE material_id=OLD.id); END""")
        conn.execute("""CREATE TABLE IF NOT EXISTS weekly_limits (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            weekday INTEGER NOT NULL CHECK(weekday BETWEEN 0 AND 6),
            minutes INTEGER NOT NULL CHECK(minutes BETWEEN 0 AND 720),
            PRIMARY KEY(user_id, weekday)
        )""")
        bundle = "INTEGER REFERENCES source_sets(id) ON DELETE CASCADE"
        additions = {
            "summaries": {"format": "TEXT NOT NULL DEFAULT 'Detailed'", "set_id": bundle},
            "chat_history": {
                "scope": "TEXT",
                "is_general": "INTEGER NOT NULL DEFAULT 0",
                "quote": "TEXT",
                "page": "INTEGER",
                "set_id": bundle,
                "citation_id": "INTEGER REFERENCES materials(id) ON DELETE CASCADE",
            },
            "quizzes": {
                "finished_at": "TEXT",
                "draft": "TEXT",
                "set_id": bundle,
                "kind": "TEXT DEFAULT 'quiz'",
                "origin": "INTEGER REFERENCES quizzes(id) ON DELETE CASCADE",
                "origin_position": "INTEGER",
            },
            "study_plan_tasks": {
                "topic_id": "INTEGER REFERENCES study_topics(id) ON DELETE SET NULL"
            },
            "materials": {"last_opened": "TEXT"},
            "flashcards": {
                "interval_days": "INTEGER DEFAULT 0",
                "due_at": "TEXT",
                "reviews": "INTEGER NOT NULL DEFAULT 0",
            },
        }
        for table, columns in additions.items():
            names = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
            for column, definition in columns.items():
                if column not in names:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                    if column == "topic_id":
                        link_existing_tasks(conn)
                    if column == "due_at":
                        conn.execute("""UPDATE flashcards SET interval_days=7,
                            due_at=datetime('now','+7 days') WHERE mastered=1""")
        conn.execute("""CREATE TABLE IF NOT EXISTS study_runs (
            id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
            mode TEXT NOT NULL CHECK(mode IN ('focus','exam','cards')),
            minutes INTEGER NOT NULL,
            started INTEGER NOT NULL,
            deadline INTEGER,
            finished INTEGER
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS run_steps (
            id INTEGER PRIMARY KEY,
            run_id INTEGER NOT NULL REFERENCES study_runs(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            material_id INTEGER REFERENCES materials(id) ON DELETE CASCADE,
            quiz_id INTEGER REFERENCES quizzes(id) ON DELETE CASCADE,
            position INTEGER,
            arrangement TEXT,
            card_id INTEGER REFERENCES flashcards(id) ON DELETE CASCADE,
            task_id INTEGER REFERENCES study_plan_tasks(id) ON DELETE CASCADE,
            minutes INTEGER NOT NULL,
            response TEXT,
            correct INTEGER,
            answered INTEGER
        )""")
        # A single sequence disambiguates attempts in the same second across quizzes and sessions.
        conn.execute("""CREATE TABLE IF NOT EXISTS attempt_order (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            quiz_id INTEGER UNIQUE REFERENCES quizzes(id) ON DELETE CASCADE,
            step_id INTEGER UNIQUE REFERENCES run_steps(id) ON DELETE CASCADE
        )""")
        conn.execute("""CREATE TRIGGER IF NOT EXISTS order_quiz AFTER UPDATE OF completed ON quizzes
            WHEN NEW.completed=1 AND OLD.completed=0
            BEGIN INSERT INTO attempt_order(quiz_id) VALUES(NEW.id); END""")
        conn.execute("""CREATE TRIGGER IF NOT EXISTS order_step AFTER UPDATE OF answered ON run_steps
            WHEN NEW.correct IS NOT NULL AND OLD.answered IS NULL
            BEGIN INSERT INTO attempt_order(step_id) VALUES(NEW.id); END""")
        conn.execute("CREATE INDEX IF NOT EXISTS member_material ON source_members(material_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS runs_by_course ON study_runs(course_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS summary_history ON summaries(material_id, set_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS chat_by_material ON chat_history(material_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS tasks_by_topic ON study_plan_tasks(topic_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS run_order ON run_steps(run_id,id)")
        conn.execute("CREATE INDEX IF NOT EXISTS course_materials ON materials(course_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS material_quizzes ON quizzes(material_id)")
        conn.commit()
    finally:
        conn.close()
