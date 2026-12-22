import io
import json
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import pymupdf
import test_workspace

from adaptive_quiz import difficulty_for
from learning import overview


class StudyPathTests(unittest.TestCase):
    setUp = test_workspace.StudyWorkspaceTests.setUp
    sign_in = test_workspace.StudyWorkspaceTests.sign_in
    post = test_workspace.StudyWorkspaceTests.post
    html = test_workspace.StudyWorkspaceTests.html

    def generate(self, content, n, difficulty, language, **kwargs):
        return [
            dict(self.items[0], question=f"{content[:10]} {i}?", quote=content.strip())
            for i in range(n)
        ]

    def add_note(self, course=1):
        mid = self.execute(
            """INSERT INTO materials(course_id,filename,content,pdf_data,page_count)
             VALUES(?,'Week 2','COMMIT makes a change permanent.',X'',0)""",
            (course,),
        ).lastrowid
        self.conn.commit()
        return mid

    def pdf(self):
        with pymupdf.open() as doc:
            doc.new_page()
            doc.new_page().insert_text((65, 65), "A foreign key references another table.")
            return io.BytesIO(doc.tobytes())

    def test_study_without_diagnostic_or_ai(self):
        self.execute("DELETE FROM quizzes")
        self.execute("DELETE FROM flashcards")
        self.conn.commit()
        with patch("app.generate_quiz") as generate:
            self.post(
                "/courses/1/materials",
                material_type="text",
                note_title="Isolation",
                note_content="1. Isolation\nIsolation prevents concurrent transactions from interfering.",
            )
            page = self.html("/courses/1/materials")
            self.assertIn("Optional level check", page)
            self.assertIn("Start focus session", page)
            self.assertIn(
                "Isolation", [t[0] for t in self.execute("SELECT title FROM study_topics")]
            )
            self.post("/courses/1/sessions", minutes=15)
            kinds = [r[0] for r in self.execute("SELECT kind FROM run_steps")]
            self.assertIn("read", kinds)
            self.assertIn("recall", kinds)
            self.assertEqual(self.execute("SELECT count(*) FROM quizzes").fetchone()[0], 0)
            generate.assert_not_called()

    def test_diagnostic_is_explicit_and_drafts_do_not_count(self):
        with patch("app.generate_quiz", side_effect=self.generate) as g:
            res = self.post(
                "/quizzes", kind="diagnostic", material_id=1, question_count=20, difficulty="Hard"
            )
            self.assertEqual(g.call_args.args[1:3], (5, "Medium"))
            self.assertTrue(g.call_args.kwargs["diagnostic"])
            self.assertIn("return to your course", self.html(res.location))
            self.post(res.location + "/draft", question_0=0)
            self.assertIn("Resume level check", self.html("/courses/1/materials"))
            self.assertIn("Start focus session", self.html("/courses/1/materials"))
            self.assertEqual(len(overview(self.conn, 1)["focus"]["bank"]), 3)
            self.post(res.location, **{f"question_{i}": 0 for i in range(5)})
            self.assertIn(
                "Suggested starting difficulty · Hard", self.html(res.location + "/result")
            )
            self.assertIn("View results", self.html("/courses/1/materials"))
            self.assertNotIn("Resume level check", self.html("/courses/1/materials"))
            self.post("/quizzes", material_id=1, difficulty="Easy")
            self.assertEqual(g.call_args.args[2], "Easy")
            self.assertFalse(g.call_args.kwargs.get("diagnostic"))

    def test_adaptive_distribution_and_level(self):
        mid = self.add_note()
        self.execute("UPDATE quizzes SET student_answers='[1,1,1]'")
        self.conn.commit()
        with patch("app.generate_quiz", side_effect=self.generate) as g:
            res = self.post(
                "/quizzes", material_id=1, extra_id=mid, difficulty="Adaptive", question_count=10
            )
            first, second = g.call_args_list
            self.assertGreater(first.args[1], second.args[1])
            self.assertEqual(first.args[2], "Easy")
            self.assertEqual(first.kwargs["focus_topics"], ["Transactions"])
            self.assertEqual(second.args[2], "Medium")
            self.assertIn("Week 2", self.html("/quizzes"))
            self.assertIn("Week 2", self.html(res.location))
            self.assertEqual(res.status_code, 302)
        self.assertEqual(difficulty_for([dict(current=True)] * 3), "Hard")

    def test_batch_rejects_invalid_file_and_highlights_second_source_privately(self):
        self.post(
            "/courses/1/materials",
            pdf_file=[(self.pdf(), "first.pdf"), (io.BytesIO(b"oops"), "bad.pdf")],
        )
        self.assertEqual(self.execute("SELECT count(*) FROM materials").fetchone()[0], 1)
        self.post(
            "/courses/1/materials", pdf_file=[(self.pdf(), "Keys.pdf"), (self.pdf(), "Copy.pdf")]
        )
        raw = self.execute("SELECT pdf_data FROM materials WHERE id=2").fetchone()[0]
        quote = "A foreign key references another table."
        with patch("app.answer_question", return_value="Another table.\nEVIDENCE: " + quote):
            self.post("/assistant/1", extra_id=2, question="What is referenced?")
        self.assertIn("/sources/chat/1#page=2", self.html("/assistant/1"))
        self.assertEqual(self.execute("SELECT citation_id FROM chat_history").fetchone()[0], 2)
        with patch("app.generate_quiz", side_effect=self.generate):
            self.post("/quizzes", material_id=1, extra_id=2)
        self.assertEqual(self.client.get("/sources/quiz/2/3").status_code, 404)
        self.post("/quizzes/2", **{f"question_{i}": 1 for i in range(5)})
        for route in ["/sources/chat/1", "/sources/quiz/2/3"]:
            response = self.client.get(route)
            self.assertEqual(response.mimetype, "application/pdf")
            with pymupdf.open(stream=response.data, filetype="pdf") as doc:
                page = doc[1]
                self.assertEqual(page.first_annot.type[1], "Highlight")
        self.assertEqual(
            raw, self.execute("SELECT pdf_data FROM materials WHERE id=2").fetchone()[0]
        )
        self.sign_in(2)
        self.assertEqual(self.client.get("/sources/chat/1").status_code, 404)
        self.assertEqual(self.client.get("/sources/quiz/2/3").status_code, 404)

    def test_cache_history_and_deletion_are_scoped_to_sources(self):
        mid = self.add_note()
        with patch("app.generate_summary", return_value="Overview") as generate:
            self.post("/materials/1/summary")
            for _ in range(2):
                self.post("/materials/1/summary", extra_id=mid)
            self.assertEqual(generate.call_count, 2)
            self.assertIn("COMMIT", generate.call_args.args[0])
            self.assertIn("Week 2", self.html("/summaries"))
        with patch("app.answer_question", return_value="OK") as chat:
            self.post("/assistant/1", question="Only one")
            self.post("/assistant/1", question="Both", extra_id=mid)
            self.assertEqual(chat.call_args.args[3], "")
            self.post("/assistant/1", question="Again", extra_id=mid)
            self.assertIn("Both", chat.call_args.args[3])
        self.post("/materials/delete/2")
        for table in ("chat_history", "summaries"):
            self.assertEqual(self.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 1)

    def test_cannot_mix_owners_or_courses(self):
        foreign = self.add_note(2)
        self.execute("INSERT INTO courses(user_id,name,code) VALUES(1,'Other','OT')")
        other = self.add_note(3)
        for mid in (other, foreign):
            for route in ("/assistant/1", "/quizzes", "/materials/1/summary"):
                self.assertEqual(
                    self.post(route, material_id=1, extra_id=mid, question="Test").status_code, 404
                )

    def answer_run(self, url, wrong_index=None):
        rid = int(url.split("/")[-1])
        for step in self.execute(
            "SELECT * FROM run_steps WHERE run_id=? ORDER BY id", (rid,)
        ).fetchall():
            answer = json.loads(step["arrangement"]).index(int(step["position"] == wrong_index))
            self.post(url, step_id=step["id"], value=answer)

    def test_mock_relapse_reopens_originally_correct_and_corrected_questions(self):
        for idx in (1, 0):
            result = self.post("/courses/1/sessions", mode="exam", minutes=0)
            self.answer_run(result.location, idx)
            course = overview(self.conn, 1)["focus"]
            self.assertEqual([q["idx"] for q in course["pending"]], [idx])
            self.assertTrue(course["pending"][0]["reopened"])
            self.assertIn("Reopened", self.html("/mistakes"))
            self.assertIn("Review My Mistakes", self.html("/dashboard"))
            retry = self.post("/courses/1/sessions", mode="retry", qid=1, pos=idx)
            self.answer_run(retry.location)
            course = overview(self.conn, 1)["focus"]
            self.assertEqual(course["pending"], [])
            self.assertEqual(course["accuracy"], 67)
            self.assertEqual(
                course["bank"][idx]["next_review"], (date.today() + timedelta(days=1)).isoformat()
            )
        with patch("attempts.date") as clock:
            clock.today.return_value = date.today() + timedelta(days=1)
            self.assertIn("Check recall", self.html("/dashboard"))

    def test_scenario_is_tied_to_the_same_concept(self):
        variant = dict(
            self.items[0], question="Which operation undoes a pending transfer?", quote=self.quote
        )
        with patch("workspace_routes.generate_quiz_batch", return_value=[variant]):
            res = self.post("/quizzes/1/0/similar")
        self.post(res.location, question_0=0)
        course = overview(self.conn, 1)["focus"]
        self.assertTrue(course["bank"][0]["checked"])
        self.assertEqual(len(course["bank"]), 3)
        self.assertEqual(course["accuracy"], 67)

    def week(self, minutes=30, day_off=None):
        return {f"day_{i}": 0 if i == day_off else minutes for i in range(7)}

    def add_plan(self, cid, days, items):
        due = (date.today() + timedelta(days=days)).isoformat()
        pid = self.execute(
            "INSERT INTO study_plans(course_id,exam_date,daily_minutes) VALUES(?,?,60)", (cid, due)
        ).lastrowid
        self.conn.executemany(
            """INSERT INTO study_plan_tasks(plan_id,title,study_date,duration,completed)
                         VALUES(?,?,'2020-01-01',?,?)""",
            [(pid, *item) for item in items],
        )
        self.conn.commit()
        return pid

    def test_week_balances_courses_skips_days_and_preserves_completed_tasks(self):
        self.execute("INSERT INTO courses(user_id,name,code) VALUES(1,'Python','PY')")
        self.add_plan(
            1,
            6,
            [
                ("Joins", 30, 0),
                ("Transactions", 30, 0),
                ("Done", 25, 1),
                ("Final Review & Quick Practice", 30, 0),
            ],
        )
        self.add_plan(3, 2, [("Functions", 30, 0)])
        self.add_plan(2, 2, [("Other account", 30, 0)])
        today = date.today()
        settings = self.week(30, day_off=today.weekday())
        self.post("/study-planner/availability", **settings)
        dates = dict(self.execute("SELECT title,study_date FROM study_plan_tasks"))
        self.assertEqual(dates["Other account"], "2020-01-01")
        self.assertEqual(dates["Done"], "2020-01-01")
        self.assertEqual(dates["Functions"], (today + timedelta(days=1)).isoformat())
        self.assertLess(dates["Transactions"], dates["Joins"])
        self.assertEqual(
            dates["Final Review & Quick Practice"], (today + timedelta(days=5)).isoformat()
        )
        self.assertIn("Day off", self.html("/study-planner"))
        self.assertIn("View week", self.html("/dashboard"))
        self.execute("UPDATE study_plan_tasks SET study_date='2020-01-02' WHERE title='Functions'")
        self.conn.commit()
        self.post("/study-planner/1/reorganize")
        self.assertEqual(dates, dict(self.execute("SELECT title,study_date FROM study_plan_tasks")))
        self.post("/study-planner/availability", disable=1)
        self.assertEqual(self.execute("SELECT count(*) FROM weekly_limits").fetchone()[0], 0)

    def test_rejected_week_keeps_settings_and_schedule(self):
        self.add_plan(1, 2, [("Transactions", 30, 0), ("Joins", 30, 0)])
        self.post("/study-planner/availability", **self.week(30))
        before = list(self.execute("SELECT * FROM study_plan_tasks"))
        self.post("/study-planner/availability", **self.week(15))
        self.assertIn("Could not fit", self.html("/study-planner"))
        self.assertEqual(before, list(self.execute("SELECT * FROM study_plan_tasks")))
        self.assertEqual(self.execute("SELECT sum(minutes) FROM weekly_limits").fetchone()[0], 210)
        self.assertEqual(self.post("/study-planner/availability", **self.week(-1)).status_code, 400)
        self.assertEqual(self.client.post("/study-planner/availability").status_code, 400)

    def test_new_plans_use_saved_limits_and_do_not_displace_done_work(self):
        self.post("/study-planner/availability", **self.week(15))
        self.execute("INSERT INTO study_topics(course_id,title) VALUES(1,'Transactions')")
        self.conn.commit()
        fields = dict(
            course_id=1, exam_date=(date.today() + timedelta(days=2)).isoformat(), daily_minutes=60
        )
        self.post("/study-planner", **fields)
        tasks = list(self.execute("SELECT * FROM study_plan_tasks"))
        self.assertEqual([t["duration"] for t in tasks], [15, 15])
        self.execute("UPDATE study_plan_tasks SET completed=1 WHERE id=1")
        self.conn.commit()
        self.post("/study-planner", **fields)
        self.assertEqual(self.execute("SELECT count(*) FROM study_plans").fetchone()[0], 1)
        self.assertEqual(
            self.execute("SELECT completed FROM study_plan_tasks WHERE id=1").fetchone()[0], 1
        )

    def test_optional_check_failure_does_not_block_focus(self):
        with patch("app.generate_quiz", side_effect=RuntimeError("offline")):
            result = self.post("/quizzes", material_id=1, kind="diagnostic")
        self.assertIn("/courses/1/materials", result.location)
        self.assertIn("Start focus session", self.html(result.location))
        self.assertEqual(
            self.execute("SELECT count(*) FROM quizzes WHERE kind='diagnostic'").fetchone()[0], 0
        )
        self.assertIn("/sessions/", self.post("/courses/1/sessions", minutes=5).location)

    def test_sparse_source_uses_shared_diagnostic_as_a_starting_level(self):
        mid = self.add_note()
        with patch("app.generate_quiz", side_effect=self.generate) as g:
            result = self.post("/quizzes", material_id=1, extra_id=mid, kind="diagnostic")
            self.post(result.location, **{f"question_{i}": 0 for i in range(5)})
            self.post("/quizzes", material_id=mid, difficulty="Adaptive")
            self.assertEqual(g.call_args.args[2], "Hard")
        self.post("/materials/delete/1")
        self.assertEqual(
            self.execute("SELECT count(*) FROM quizzes WHERE kind='diagnostic'").fetchone()[0], 0
        )
        self.assertEqual(
            self.execute("SELECT count(*) FROM quizzes WHERE material_id=?", (mid,)).fetchone()[0],
            1,
        )
        self.assertEqual(self.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_intervals_extend_after_success_and_reset_after_another_miss(self):
        from datetime import datetime

        from attempts import record_state

        events = []
        item = {}
        for i, (right, interval) in enumerate(
            [
                (False, None),
                (True, 1),
                (True, 3),
                (True, 7),
                (True, 14),
                (True, 30),
                (False, None),
                (True, 1),
            ]
        ):
            stamp = datetime(2026, 1, i + 1, 12)
            events.append(
                dict(right=right, time=int(stamp.timestamp()), id=i, order=i, type="session")
            )
            record_state(item, events, stamp.date())
            expected = (stamp.date() + timedelta(days=interval)).isoformat() if interval else None
            self.assertEqual(item["next_review"], expected)
