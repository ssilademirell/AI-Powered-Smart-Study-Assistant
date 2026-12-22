import json
import unittest
from datetime import date, timedelta

import test_workspace

from study_runs import enrich
from task_progress import link_existing_tasks


class StudyFlowTests(unittest.TestCase):
    setUp = test_workspace.StudyWorkspaceTests.setUp
    sign_in = test_workspace.StudyWorkspaceTests.sign_in
    post = test_workspace.StudyWorkspaceTests.post
    html = test_workspace.StudyWorkspaceTests.html

    def scalar(self, sql):
        return self.execute(sql).fetchone()[0]

    def test_search_by_title_course_and_code_is_scoped_to_student(self):
        self.execute("UPDATE materials SET filename='İşlem 1'")
        self.conn.commit()
        for term in ("işlem", "DATABASES", "db"):
            results = self.html("/find-materials?q=" + term)
            self.assertIn("İşlem 1", results)
            self.assertIn("/assistant/1", results)
            self.assertIn("flashcards?material_id=1", results)
        self.sign_in(2)
        self.assertNotIn("İşlem 1", self.html("/find-materials?q=db"))

    def test_all_misses_including_repeated_prompts_and_long_sets(self):
        self.execute(
            """UPDATE quizzes SET questions=?,question_count=12,score=0,student_answers=?""",
            (json.dumps([self.items[0]] * 12), json.dumps([1] * 12)),
        )
        self.conn.commit()
        self.assertIn("12 missed questions", self.html("/dashboard"))
        self.post("/courses/1/sessions", mode="retry", scope="mistakes")
        self.assertEqual(self.scalar("SELECT count(DISTINCT position) FROM run_steps"), 12)
        self.assertEqual(self.scalar("SELECT sum(minutes) FROM run_steps"), 24)
        self.assertEqual(
            self.post("/courses/2/sessions", mode="retry", scope="mistakes").status_code, 404
        )

    def test_correcting_a_miss_shows_first_and_current_results(self):
        run = self.post("/courses/1/sessions", mode="retry", scope="mistakes").location
        step = self.execute("SELECT * FROM run_steps").fetchone()
        self.post(run, step_id=step["id"], value=json.loads(step["arrangement"]).index(0))
        result = self.html(run)
        self.assertIn("First answers 2/3", result)
        self.assertIn("Latest answers 3/3", result)
        self.assertIn((date.today() + timedelta(days=1)).isoformat(), result)
        self.assertEqual(self.scalar("SELECT score FROM quizzes"), 2)
        self.assertNotIn("Course progress", self.html("/quizzes/1/result"))
        self.assertNotIn("1 missed question", self.html("/dashboard"))

    def test_verified_passage_and_focus_reading_share_exact_excerpt(self):
        self.items[0]["quote"] = self.quote
        self.execute("UPDATE quizzes SET questions=?", (json.dumps(self.items),))
        self.execute(
            "UPDATE materials SET content=?",
            ("irrelevant " * 900 + "Before. " + self.quote + " After.",),
        )
        self.conn.commit()
        url = "/sources/quiz/1/0?context=1"
        passage = self.client.get(url).get_json()
        self.assertEqual(passage["quote"], self.quote)
        self.assertTrue(passage["before"].endswith("Before."))
        self.assertLess(len(passage["before"].split()), 60)
        self.post("/courses/1/sessions", mode="focus", minutes=5)
        step = dict(self.execute("SELECT * FROM run_steps WHERE kind='read'").fetchone())
        enrich(self.conn, step)
        self.assertEqual(step["passage"]["quote"], self.quote)
        self.sign_in(2)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.sign_in(1)
        self.execute("UPDATE quizzes SET completed=0")
        self.conn.commit()
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_long_reading_only_advances_after_completion(self):
        self.execute("DELETE FROM quizzes")
        self.execute("DELETE FROM flashcards")
        self.execute("UPDATE materials SET content=?", (" ".join(f"unit{i}" for i in range(2000)),))
        self.conn.commit()

        def start():
            return self.post("/courses/1/sessions", mode="focus", minutes=5).location

        first = start()
        self.assertIn("unit0 unit1", self.html(first))
        self.assertIn("unit0 unit1", self.html(start()))
        self.post(first, step_id=1, value="done")
        self.assertIn("unit800 unit801", self.html(start()))

    def test_course_order_matches_the_report(self):
        self.make_plan()
        self.execute("INSERT INTO courses(user_id,name,code) VALUES(1,'Networks','N')")
        self.execute(
            "INSERT INTO study_plans(course_id,exam_date,daily_minutes) VALUES(3,?,30)",
            ((date.today() + timedelta(days=2)).isoformat(),),
        )
        self.conn.commit()
        exams = self.html("/exams")
        self.assertLess(exams.index("Networks"), exams.index("Databases"))
        mistakes = self.html("/mistakes")
        self.assertLess(mistakes.index("Databases"), mistakes.index("Networks"))
        self.assertNotIn("67% → 67%", exams)

    def make_plan(self):
        self.post("/study-tracker", action="add", course_id=1, title="Transactions")
        self.post(
            "/study-planner",
            course_id=1,
            exam_date=(date.today() + timedelta(days=5)).isoformat(),
            daily_minutes=30,
        )

    def test_dashboard_and_topic_tracker_share_progress(self):
        self.make_plan()
        self.assertEqual(self.scalar("SELECT topic_id FROM study_plan_tasks WHERE id=1"), 1)
        endpoint = "/study-planner/tasks/1/toggle"
        response = self.post(endpoint, completed=1, return_to="dashboard")
        self.assertEqual(response.location, "/dashboard")
        self.post(endpoint, completed=1, return_to="dashboard")
        self.assertEqual(self.scalar("SELECT completed FROM study_topics WHERE id=1"), 1)
        self.post("/study-tracker", course_id=1, action="toggle", topic_id=1, completed=0)
        self.assertEqual(self.scalar("SELECT completed FROM study_plan_tasks WHERE id=1"), 0)
        self.sign_in(2)
        self.post(endpoint, completed=1)
        self.assertEqual(self.scalar("SELECT completed FROM study_topics WHERE id=1"), 0)

    def test_link_older_plans_only_for_unambiguous_topics(self):
        self.make_plan()
        self.execute("UPDATE study_plan_tasks SET topic_id=NULL")
        self.execute("INSERT INTO study_topics(course_id,title) VALUES(2,'Transactions')")
        link_existing_tasks(self.conn)
        self.assertEqual(self.scalar("SELECT topic_id FROM study_plan_tasks WHERE id=1"), 1)
        self.execute("UPDATE study_plan_tasks SET topic_id=NULL")
        self.execute("INSERT INTO study_topics(course_id,title) VALUES(1,'Slide 2 Transactions')")
        link_existing_tasks(self.conn)
        self.assertIsNone(self.scalar("SELECT topic_id FROM study_plan_tasks WHERE id=1"))
