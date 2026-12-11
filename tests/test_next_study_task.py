import importlib
import os
import re
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import database


class NextStudyTaskTests(unittest.TestCase):
    csrf_token = "test-csrf-token"

    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(database, "DATABASE", Path(directory) / "study.db"))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test-key"}), patch("dotenv.load_dotenv"):
            app_module = importlib.import_module("app")

        self.enterContext(patch.dict(app_module.app.config, {"TESTING": True}))
        self.enterContext(patch("ai_service.generate_ai_response", side_effect=AssertionError("Unexpected AI request")))
        database.init_db()
        app_module.init_study_tracker()
        app_module.init_flashcards()
        app_module.init_study_planner()

        self.today = date.today()
        with closing(database.get_db_connection()) as connection:
            connection.executemany(
                "INSERT INTO users (id, name, email, password) VALUES (?, ?, ?, ?)",
                [(1, "Student", "student@example.test", "unused"), (2, "Other", "other@example.test", "unused")],
            )
            connection.executemany(
                "INSERT INTO courses (id, user_id, name, code) VALUES (?, ?, ?, ?)",
                [(1, 1, "Databases", "DB101"), (2, 1, "Algorithms", "ALG101"), (3, 2, "Other Course", "OTHER")],
            )
            connection.executemany(
                "INSERT INTO study_plans (id, course_id, exam_date, daily_minutes) VALUES (?, ?, ?, 60)",
                [(plan_id, plan_id, (self.today + timedelta(days=10)).isoformat()) for plan_id in (1, 2, 3)],
            )
            connection.commit()

        self.client = app_module.app.test_client()
        with self.client.session_transaction() as session:
            session.update(user_id=1, user_name="Student", csrf_token=self.csrf_token)

    def add_task(self, plan_id, title, days_ahead, *, completed=False):
        study_date = (self.today + timedelta(days=days_ahead)).isoformat()
        with closing(database.get_db_connection()) as connection:
            cursor = connection.execute(
                "INSERT INTO study_plan_tasks (plan_id, title, study_date, duration, completed) VALUES (?, ?, ?, 30, ?)",
                (plan_id, title, study_date, int(completed)),
            )
            connection.commit()
            return cursor.lastrowid

    def dashboard_html(self):
        response = self.client.get("/dashboard")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Next Study Task", html)
        return html

    def assert_action(self, html, href, label):
        self.assertRegex(html, rf'<a\b[^>]*href="{re.escape(href)}"[^>]*>\s*{re.escape(label)}\s*</a>')

    def complete_task(self, task_id, plan_id):
        response = self.client.post(
            f"/study-planner/tasks/{task_id}/toggle",
            data={"csrf_token": self.csrf_token, "completed": "1"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, f"/study-planner?plan_id={plan_id}")

    def test_dashboard_shows_the_earliest_incomplete_task_for_the_current_user(self):
        self.add_task(1, "Review SQL views", 4)
        self.add_task(2, "Practice graph searches", 2)
        self.add_task(2, "Review completed sorts", 0, completed=True)
        self.add_task(3, "Private study task", 1)

        html = self.dashboard_html()
        self.assertIn("Practice graph searches", html)
        self.assertIn("Algorithms", html)
        self.assertIn((self.today + timedelta(days=2)).isoformat(), html)
        self.assertIn("30 min", html)
        for title in ("Review SQL views", "Review completed sorts", "Private study task"):
            self.assertNotIn(title, html)
        self.assert_action(html, "/study-planner?plan_id=2", "Open Study Plan")

    def test_completing_tasks_advances_then_clears_the_card(self):
        first = self.add_task(2, "Practice graph searches", 1)
        second = self.add_task(1, "Review SQL views", 2)
        self.assertIn("Practice graph searches", self.dashboard_html())

        self.complete_task(first, 2)
        html = self.dashboard_html()
        self.assertNotIn("Practice graph searches", html)
        self.assertIn("Review SQL views", html)
        self.assert_action(html, "/study-planner?plan_id=1", "Open Study Plan")

        self.complete_task(second, 1)
        html = self.dashboard_html()
        self.assertNotIn("Review SQL views", html)
        self.assertIn("No pending study tasks.", html)
        self.assert_action(html, "/study-planner", "Open Study Planner")


if __name__ == "__main__":
    unittest.main()
