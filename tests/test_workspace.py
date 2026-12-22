import importlib
import json
import os
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pymupdf

import database
from learning import overview
from study_sources import grounded_answer, source_pages, verify


class StudyWorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(database, "DATABASE", Path(folder) / "test.db"))
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test-key"}),
            patch("dotenv.load_dotenv"),
        ):
            module = importlib.import_module("app")
        self.enterContext(patch.dict(module.app.config, TESTING=True))
        self.enterContext(
            patch(
                "ai_service.generate_ai_response",
                side_effect=AssertionError("Unexpected AI request"),
            )
        )
        database.init_db()
        self.conn = self.enterContext(closing(database.get_db_connection()))
        self.execute = self.conn.execute
        self.client = module.app.test_client()
        self.quote = "ROLLBACK undoes uncommitted changes."
        self.items = [
            {
                "question": f"Question {i}?",
                "options": ["Right", "B", "C", "D"],
                "correct_index": 0,
                "explanation": f"Secret explanation {i}",
                "topic": "Transactions",
            }
            for i in range(3)
        ]
        self.execute(
            "INSERT INTO users(name,email,password) VALUES ('Student','a@test','-'), ('Other','b@test','-')"
        )
        self.execute(
            "INSERT INTO courses(user_id,name,code) VALUES(1,'Databases','DB'),(2,'Private','P')"
        )
        self.execute(
            "INSERT INTO materials(course_id,filename,content,pdf_data,page_count) VALUES(1,'Week 1',?,X'',0)",
            (self.quote,),
        )
        self.execute(
            """INSERT INTO quizzes(material_id,language,difficulty,question_count,questions,
            student_answers,score,completed) VALUES(1,'English','Easy',3,?,'[1,0,0]',2,1)""",
            (json.dumps(self.items),),
        )
        self.execute(
            "INSERT INTO flashcards(material_id,question,answer) VALUES(1,'Term','Definition')"
        )
        self.conn.commit()
        self.sign_in(1)

    def sign_in(self, uid):
        with self.client.session_transaction() as s:
            s.update(user_id=uid, user_name="Student", csrf_token="test")

    def post(self, url, **fields):
        return self.client.post(url, data=dict(csrf_token="test", **fields))

    def html(self, url):
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200, url)
        return page.get_data(as_text=True)

    def test_empty_and_populated_views_are_private(self):
        for path in (
            "/dashboard",
            "/courses/1/materials",
            "/study-planner",
            "/study-tracker",
            "/progress",
            "/mistakes",
            "/exams",
            "/quizzes",
            "/flashcards",
            "/assistant/1",
            "/summaries",
        ):
            page = self.html(path)
            self.assertNotIn("bound method", page)
            self.assertNotIn("Private", page)
        self.assertIn("2/3 correct", self.html("/progress"))
        self.sign_in(2)
        for path in ("/dashboard", "/mistakes", "/progress", "/exams"):
            self.assertNotIn("Transactions", self.html(path))
        self.assertEqual(self.client.get("/progress?course_id=1").status_code, 404)

    def test_perfect_quiz_has_no_open_mistakes(self):
        self.execute("UPDATE quizzes SET score=3,student_answers='[0,0,0]'")
        self.conn.commit()
        self.assertIn("100%", self.html("/progress"))
        self.assertNotIn("Review My Mistakes", self.html("/dashboard"))
        self.assertIn("Strong", self.html("/progress"))

    def test_deadlines_and_active_errors_drive_focus(self):
        self.execute("INSERT INTO courses(user_id,name,code) VALUES(1,'Other course','AL')")
        self.execute(
            "INSERT INTO materials(course_id,filename,content,pdf_data,page_count) VALUES(3,'B','notes',X'',0)"
        )
        data = overview(self.conn, 1)
        self.assertEqual(data["focus"]["name"], "Databases")
        self.assertIn("1 missed question", data["focus"]["reason"])
        self.execute("UPDATE quizzes SET completed=0")
        self.execute(
            "INSERT INTO study_plans(course_id,exam_date,daily_minutes) VALUES(3,?,30)",
            ((date.today() + timedelta(days=1)).isoformat(),),
        )
        self.assertEqual(overview(self.conn, 1)["focus"]["id"], 3)

    def test_focus_budget_resume_and_corrected_mistake(self):
        for minutes in (5, 15, 30, 60):
            response = self.post("/courses/1/sessions", minutes=minutes)
            self.assertEqual(response.status_code, 302)
            rid = int(response.location.split("/")[-1])
            self.assertLessEqual(
                self.execute(
                    "SELECT sum(minutes) FROM run_steps WHERE run_id=?", (rid,)
                ).fetchone()[0],
                minutes,
            )
        self.assertIn("Question 0?", self.html("/sessions/1"))
        self.assertIn('href="/sessions/1"', self.html("/dashboard"))
        step = self.execute("SELECT * FROM run_steps WHERE run_id=1 ORDER BY id").fetchone()
        answer = json.loads(step["arrangement"]).index(0)
        self.post("/sessions/1", step_id=step["id"], value=answer)
        self.post("/sessions/1", step_id=step["id"], value=answer)
        self.assertEqual(
            self.execute("SELECT count(*) FROM run_steps WHERE answered IS NOT NULL").fetchone()[0],
            1,
        )
        self.assertIn("Corrected", self.html("/mistakes"))
        self.assertIn("67%", self.html("/progress"))
        self.assertNotIn("Review My Mistakes", self.html("/dashboard"))

    def test_timed_mock_hides_solutions_and_rejects_late_answers(self):
        self.post("/courses/1/sessions", mode="exam", minutes=5)
        page = self.html("/sessions/1")
        self.assertNotIn("Secret explanation", page)
        self.assertNotIn("correct_index", page)
        self.execute("UPDATE study_runs SET deadline=1")
        self.conn.commit()
        self.post("/sessions/1", step_id=1, value=0)
        result = self.html("/sessions/1")
        self.assertIn("0/3 correct", result)
        self.assertIn("Unanswered", result)
        self.assertIn("Secret explanation", result)
        self.assertEqual(
            self.execute("SELECT count(*) FROM run_steps WHERE answered IS NOT NULL").fetchone()[0],
            0,
        )

    def test_material_generation_adds_unique_due_cards(self):
        self.execute("UPDATE materials SET content='A variable is a name that refers to a value.'")
        self.conn.commit()
        for _ in range(2):
            self.post("/flashcards", material_id=1, card_count=5)
        count = self.execute("SELECT count(*) FROM flashcards WHERE question='Define: A variable'")
        self.assertEqual(count.fetchone()[0], 1)
        self.assertIn("Define: A variable", self.html("/flashcards?material_id=1"))

    def test_card_intervals_advance_and_reset(self):
        for rating, days in (("Good", 3), ("Easy", 9), ("Hard", 11), ("Again", 0)):
            self.assertTrue(self.post("/flashcards/1/progress", rating=rating).json["success"])
            card = self.execute("SELECT * FROM flashcards").fetchone()
            self.assertEqual(card["interval_days"], days)
            self.assertEqual(overview(self.conn, 1)["due_cards"], 0)
        self.assertEqual(self.post("/flashcards/1/progress", rating="bad").status_code, 400)
        for _ in range(2):
            self.post("/quizzes/1/0/card")
        self.assertEqual(self.execute("SELECT count(*) FROM flashcards").fetchone()[0], 2)

    def test_all_new_actions_require_ownership_and_csrf(self):
        self.post("/courses/1/sessions", minutes=5)
        self.execute(
            "INSERT INTO summaries(material_id,language,content) VALUES(1,'English','Private text')"
        )
        self.conn.commit()
        self.sign_in(2)
        for url in (
            "/courses/1/sessions",
            "/sessions/1",
            "/quizzes/1/0/card",
            "/quizzes/1/0/similar",
            "/quizzes/1/draft",
            "/flashcards/1/progress",
            "/study-planner/1/reorganize",
        ):
            self.assertEqual(self.client.post(url).status_code, 400, url)
            self.assertEqual(self.post(url).status_code, 404, url)
        self.assertEqual(self.client.get("/sessions/1").status_code, 404)
        self.assertEqual(self.client.get("/summaries/1/revision.pdf").status_code, 404)

    def test_quiz_draft_does_not_score_and_resumes(self):
        self.execute("UPDATE quizzes SET completed=0,score=NULL,student_answers=NULL")
        self.conn.commit()
        self.assertEqual(
            self.post("/quizzes/1/draft", question_0=2, question_1=99).status_code, 204
        )
        q = self.execute("SELECT * FROM quizzes").fetchone()
        self.assertEqual(json.loads(q["draft"]), {"0": 2})
        self.assertIsNone(q["score"])
        self.assertIn("checked", self.html("/quizzes/1"))
        self.post("/quizzes/1", question_0=0, question_1=0, question_2=0)
        self.assertIsNone(self.execute("SELECT draft FROM quizzes").fetchone()[0])

    def test_replanning_prioritizes_errors_and_preserves_done(self):
        for title in ("Joins", "Transactions", "Functions"):
            self.post("/study-tracker", action="add", course_id=1, title=title)
        exam = date.today() + timedelta(days=6)
        self.post("/study-planner", course_id=1, exam_date=exam.isoformat(), daily_minutes=30)
        self.assertEqual(
            self.execute("SELECT title FROM study_plan_tasks ORDER BY id").fetchone()[0],
            "Transactions",
        )
        self.execute("UPDATE study_plan_tasks SET study_date='2020-02-01'")
        self.execute("UPDATE study_plan_tasks SET completed=1 WHERE id=2")
        self.conn.commit()
        self.post("/study-planner/1/reorganize")
        dates = [r[0] for r in self.execute("SELECT study_date FROM study_plan_tasks ORDER BY id")]
        self.assertEqual(dates[:2], [date.today().isoformat(), "2020-02-01"])
        self.assertEqual(dates[-1], (exam - timedelta(days=1)).isoformat())
        self.execute(
            "UPDATE study_plans SET exam_date=?", ((date.today() + timedelta(days=1)).isoformat(),)
        )
        self.conn.commit()
        self.post("/study-planner/1/reorganize")
        self.assertEqual(
            dates,
            [r[0] for r in self.execute("SELECT study_date FROM study_plan_tasks ORDER BY id")],
        )

    def test_evidence_is_matched_to_real_pdf_page_or_rejected(self):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((40, 60), "First page")
            pdf.new_page().insert_text((40, 60), self.quote)
            material = dict(pdf_data=pdf.tobytes(), page_count=2)
        self.assertEqual(verify(self.quote, source_pages(material)), (self.quote, 2))
        bad = grounded_answer(
            "False.\nEVIDENCE: This fabricated quote is not in the document.", material, "English"
        )
        self.assertIsNone(bad[1])
        self.assertNotIn("False.", bad[0])
        with patch("app.answer_question", return_value="Undo.\nEVIDENCE: " + self.quote):
            self.post("/assistant/1", question="What is rollback?")
        self.assertIn("Open source", self.html("/assistant/1"))
        self.assertEqual(self.execute("SELECT quote FROM chat_history").fetchone()[0], self.quote)

    def test_summary_cache_and_pdf_keep_turkish_text(self):
        with patch("app.generate_summary", return_value="İşlem ve tutarlılık") as generate:
            for _ in range(2):
                self.post("/materials/1/summary", language="Turkish", format="Exam revision")
            generate.assert_called_once_with(self.quote, "Turkish", "Exam revision")
        response = self.client.get("/summaries/1/revision.pdf")
        self.assertEqual(response.mimetype, "application/pdf")
        with pymupdf.open(stream=response.data, filetype="pdf") as document:
            self.assertEqual(len(document), 1)
            self.assertIn("İşlem ve tutarlılık", document[0].get_text())
        response.close()

    def test_similar_question_preserves_original(self):
        variant = dict(self.items[0], question="A new scenario about a refund", quote=self.quote)
        with patch("workspace_routes.generate_quiz_batch", return_value=[variant]):
            self.assertEqual(self.post("/quizzes/1/0/similar").location, "/quizzes/2")
        self.assertEqual(self.execute("SELECT score FROM quizzes WHERE id=1").fetchone()[0], 2)
        with patch("workspace_routes.generate_quiz_batch", return_value=[self.items[0]]):
            self.post("/quizzes/1/0/similar")
        with patch(
            "workspace_routes.generate_quiz_batch", return_value=[dict(variant, correct_index=2)]
        ):
            self.post("/quizzes/1/0/similar")
        self.assertEqual(self.execute("SELECT count(*) FROM quizzes").fetchone()[0], 2)

    def test_existing_data_survives_multiple_migrations(self):
        self.execute("ALTER TABLE flashcards DROP COLUMN interval_days")
        self.execute("ALTER TABLE flashcards DROP COLUMN due_at")
        self.execute("UPDATE flashcards SET mastered=1")
        self.conn.commit()
        database.init_db()
        database.init_db()
        self.assertEqual(self.execute("SELECT interval_days FROM flashcards").fetchone()[0], 7)
        self.assertFalse(self.execute("PRAGMA foreign_key_check").fetchall())
