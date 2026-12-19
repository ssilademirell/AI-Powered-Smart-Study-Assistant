import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("GEMINI_API_KEY", "test-key")

import app as flask_app
from app import (
    validate_and_score_quiz,
    calculate_quiz_percentage
)

_TEMP_DB_PATH = None


def _temp_db_connection():
    conn = sqlite3.connect(_TEMP_DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

SAMPLE_QUIZ_QUESTIONS = [
    {
        "question": "Veritabanında bir işlemi geri almak için hangi komut kullanılır?",
        "options": ["COMMIT", "ROLLBACK", "SAVEPOINT", "TRUNCATE"],
        "correct_index": 1,
        "explanation": "ROLLBACK komutu tamamlanmamış işlemleri geri alır."
    },
    {
        "question": "Python'da liste sonuna eleman ekleyen metot hangisidir?",
        "options": ["add()", "insert()", "append()", "push()"],
        "correct_index": 2,
        "explanation": "append() metodu listenin sonuna eleman ekler."
    },
    {
        "question": "HTTP'de başarılı bir GET isteğinin durum kodu nedir?",
        "options": ["200", "404", "500", "302"],
        "correct_index": 0,
        "explanation": "200 OK başarılı isteği ifade eder."
    },
    {
        "question": "Git'te yeni bir dal oluşturup geçmek için ne kullanılır?",
        "options": ["git init", "git clone", "git checkout -b", "git merge"],
        "correct_index": 2,
        "explanation": "git checkout -b yeni dal oluşturur ve o dala geçer."
    },
    {
        "question": "SQL'de tablodaki tüm sütunları seçmek için hangi karakter kullanılır?",
        "options": ["#", "&", "*", "%"],
        "correct_index": 2,
        "explanation": "SELECT * tüm sütunları getirir."
    }
]

EXPECTED_CORRECT_ANSWERS = [1, 2, 0, 2, 2]
EXPECTED_FULL_SCORE = 5

# Demo scenario from docs/baslangic-notlari.md:
# 5 questions, 4 correct answers submitted -> result is 4/5.
DEMO_SCENARIO_ANSWERS = [1, 2, 0, 2, 0]
DEMO_SCENARIO_EXPECTED_SCORE = 4


class TestQuizValidationAndScoring(unittest.TestCase):

    def test_valid_full_score(self):
        is_valid, answers, score = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            EXPECTED_CORRECT_ANSWERS
        )
        self.assertTrue(is_valid)
        self.assertEqual(answers, EXPECTED_CORRECT_ANSWERS)
        self.assertEqual(score, EXPECTED_FULL_SCORE)

    def test_valid_partial_score(self):
        is_valid, answers, score = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            DEMO_SCENARIO_ANSWERS
        )
        self.assertTrue(is_valid)
        self.assertEqual(answers, DEMO_SCENARIO_ANSWERS)
        self.assertEqual(score, DEMO_SCENARIO_EXPECTED_SCORE)

    def test_zero_score_all_wrong(self):
        wrong_answers = [0, 0, 1, 0, 0]
        is_valid, cleaned, score = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            wrong_answers
        )
        self.assertTrue(is_valid)
        self.assertEqual(cleaned, wrong_answers)
        self.assertEqual(score, 0)

    def test_missing_answer_rejected(self):
        invalid_answers = [1, None, 0, 2, 2]
        is_valid, error_msg, score = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            invalid_answers
        )
        self.assertFalse(is_valid)
        self.assertIn("Question 2", error_msg)
        self.assertEqual(score, 0)

    def test_question_count_mismatch_fewer_and_more(self):
        fewer_answers = [1, 2, 0]
        is_valid_few, _, score_few = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            fewer_answers
        )
        self.assertFalse(is_valid_few)
        self.assertEqual(score_few, 0)

        more_answers = [1, 2, 0, 2, 2, 1]
        is_valid_more, _, score_more = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            more_answers
        )
        self.assertFalse(is_valid_more)
        self.assertEqual(score_more, 0)

    def test_empty_questions_rejected(self):
        is_valid, _, score = validate_and_score_quiz([], [])
        self.assertFalse(is_valid)
        self.assertEqual(score, 0)

    def test_out_of_range_and_negative_option_rejected(self):
        out_of_upper_bound = [1, 2, 4, 2, 2]
        is_valid_high, msg_high, score_high = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            out_of_upper_bound
        )
        self.assertFalse(is_valid_high)
        self.assertIn("Question 3", msg_high)
        self.assertEqual(score_high, 0)

        negative_option = [1, -1, 0, 2, 2]
        is_valid_neg, msg_neg, score_neg = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            negative_option
        )
        self.assertFalse(is_valid_neg)
        self.assertIn("Question 2", msg_neg)
        self.assertEqual(score_neg, 0)

    def test_boolean_option_rejected(self):
        bool_answers = [True, 2, 0, 2, 2]
        is_valid, msg, score = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            bool_answers
        )
        self.assertFalse(is_valid)
        self.assertIn("Question 1", msg)
        self.assertEqual(score, 0)

    def test_percentage_calculation_safe_for_zero_total(self):
        self.assertEqual(
            calculate_quiz_percentage(
                DEMO_SCENARIO_EXPECTED_SCORE,
                len(SAMPLE_QUIZ_QUESTIONS)
            ),
            80
        )
        self.assertEqual(calculate_quiz_percentage(0, 0), 0)
        self.assertEqual(calculate_quiz_percentage(5, 0), 0)
        self.assertEqual(calculate_quiz_percentage(0, None), 0)


class TestQuizGenerationRetryAndTempDB(unittest.TestCase):

    def setUp(self):
        global _TEMP_DB_PATH
        self._tmp_dir = tempfile.TemporaryDirectory()
        _TEMP_DB_PATH = Path(self._tmp_dir.name) / "test_study.db"

        self._app_db_patcher = patch("app.get_db_connection", side_effect=_temp_db_connection)
        self._db_patcher = patch("database.get_db_connection", side_effect=_temp_db_connection)
        self._app_db_patcher.start()
        self._db_patcher.start()

        flask_app.init_db()

        self.app = flask_app.app
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        self._app_db_patcher.stop()
        self._db_patcher.stop()
        self._tmp_dir.cleanup()

    def _login_and_create_material(self):
        conn = flask_app.get_db_connection()
        try:
            user = conn.execute(
                "SELECT id, name FROM users LIMIT 1"
            ).fetchone()
            if not user:
                conn.execute(
                    "INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
                    ("Test User", "quiz_test@example.com", "hashed_pw")
                )
                conn.commit()
                user = conn.execute(
                    "SELECT id, name FROM users WHERE email = ?",
                    ("quiz_test@example.com",)
                ).fetchone()

            course = conn.execute(
                "SELECT id FROM courses WHERE user_id = ? LIMIT 1",
                (user["id"],)
            ).fetchone()
            if not course:
                conn.execute(
                    "INSERT INTO courses (user_id, name, code, description) VALUES (?, ?, ?, ?)",
                    (user["id"], "Test Course", "SENG461", "Test desc")
                )
                conn.commit()
                course = conn.execute(
                    "SELECT id FROM courses WHERE user_id = ?",
                    (user["id"],)
                ).fetchone()

            conn.execute(
                "INSERT INTO materials (course_id, filename, content, pdf_data, page_count) VALUES (?, ?, ?, ?, ?)",
                (course["id"], "sample.pdf", "Sample study content about databases and SQL.", b"", 1)
            )
            conn.commit()
            material = conn.execute(
                "SELECT id FROM materials WHERE course_id = ? ORDER BY id DESC LIMIT 1",
                (course["id"],)
            ).fetchone()
        finally:
            conn.close()

        with self.client.session_transaction() as sess:
            sess["user_id"] = user["id"]
            sess["user_name"] = user["name"]
            sess["csrf_token"] = "test-csrf-token"

        return material["id"]

    def _count_quizzes(self, material_id):
        conn = flask_app.get_db_connection()
        try:
            return conn.execute(
                "SELECT COUNT(*) FROM quizzes WHERE material_id = ?",
                (material_id,)
            ).fetchone()[0]
        finally:
            conn.close()

    def _create_quiz(
        self,
        material_id,
        questions=None,
        completed=0,
        score=None,
        student_answers=None
    ):
        if questions is None:
            questions = [
                {
                    "question": f"Soru {i + 1}?",
                    "options": ["A", "B", "C", "D"],
                    "correct_index": 1,
                    "explanation": "Açıklama"
                }
                for i in range(5)
            ]

        conn = flask_app.get_db_connection()
        try:
            cursor = conn.execute(
                """
                INSERT INTO quizzes
                    (
                        material_id,
                        language,
                        difficulty,
                        question_count,
                        questions,
                        student_answers,
                        score,
                        completed
                    )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    material_id,
                    "English",
                    "Medium",
                    len(questions),
                    json.dumps(questions, ensure_ascii=False),
                    (
                        json.dumps(student_answers, ensure_ascii=False)
                        if student_answers is not None
                        else None
                    ),
                    score,
                    completed
                )
            )
            conn.commit()
            return cursor.lastrowid
        finally:
            conn.close()

    def test_first_invalid_second_valid_saves_quiz(self):
        material_id = self._login_and_create_material()
        before_count = self._count_quizzes(material_id)

        malformed_first = [{"question": "Eksik şıklı soru", "options": ["A", "B"], "correct_index": 0}]
        valid_second = [
            {
                "question": f"Soru {i + 1}?",
                "options": ["A", "B", "C", "D"],
                "correct_index": 1,
                "explanation": "Açıklama"
            }
            for i in range(5)
        ]

        with patch("app.generate_quiz", side_effect=[malformed_first, valid_second]) as mock_gen:
            response = self.client.post(
                "/quizzes",
                data={
                    "csrf_token": "test-csrf-token",
                    "material_id": str(material_id),
                    "question_count": "5",
                    "difficulty": "Medium",
                    "language": "English"
                },
                follow_redirects=False
            )

        self.assertEqual(mock_gen.call_count, 2)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/quizzes/", response.headers.get("Location", ""))
        self.assertEqual(self._count_quizzes(material_id), before_count + 1)

    def test_all_attempts_invalid_shows_error_without_partial_save(self):
        material_id = self._login_and_create_material()
        before_count = self._count_quizzes(material_id)

        malformed_response = [{"question": "Bozuk soru", "options": ["A", "A", "B", "C"], "correct_index": 5}]

        with patch("app.generate_quiz", return_value=malformed_response) as mock_gen:
            response = self.client.post(
                "/quizzes",
                data={
                    "csrf_token": "test-csrf-token",
                    "material_id": str(material_id),
                    "question_count": "5",
                    "difficulty": "Medium",
                    "language": "English"
                },
                follow_redirects=True
            )

        self.assertEqual(mock_gen.call_count, 3)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._count_quizzes(material_id), before_count)

    def test_three_missing_answer_submissions_do_not_complete_or_score_quiz(self):
        material_id = self._login_and_create_material()
        quiz_id = self._create_quiz(material_id)

        for _ in range(3):
            response = self.client.post(
                f"/quizzes/{quiz_id}",
                data={
                    "csrf_token": "test-csrf-token"
                },
                follow_redirects=False
            )
            self.assertEqual(response.status_code, 302)
            self.assertIn(
                f"/quizzes/{quiz_id}",
                response.headers.get("Location", "")
            )
            self.assertNotIn(
                f"/quizzes/{quiz_id}/result",
                response.headers.get("Location", "")
            )

        conn = flask_app.get_db_connection()
        try:
            quiz = conn.execute(
                "SELECT student_answers, score, completed FROM quizzes WHERE id = ?",
                (quiz_id,)
            ).fetchone()
        finally:
            conn.close()

        self.assertEqual(quiz["completed"], 0)
        self.assertIsNone(quiz["score"])
        self.assertIsNone(quiz["student_answers"])

        valid_answers = {
            f"question_{index}": 1
            for index in range(5)
        }
        response = self.client.post(
            f"/quizzes/{quiz_id}",
            data={
                "csrf_token": "test-csrf-token",
                **valid_answers
            },
            follow_redirects=False
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(
            f"/quizzes/{quiz_id}/result",
            response.headers.get("Location", "")
        )

        conn = flask_app.get_db_connection()
        try:
            quiz = conn.execute(
                "SELECT student_answers, score, completed FROM quizzes WHERE id = ?",
                (quiz_id,)
            ).fetchone()
        finally:
            conn.close()

        self.assertEqual(quiz["completed"], 1)
        self.assertEqual(quiz["score"], 5)
        self.assertEqual(json.loads(quiz["student_answers"]), [1] * 5)

    def test_take_quiz_page_renders_question_options(self):
        material_id = self._login_and_create_material()
        quiz_id = self._create_quiz(
            material_id,
            questions=SAMPLE_QUIZ_QUESTIONS
        )

        response = self.client.get(f"/quizzes/{quiz_id}")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn(SAMPLE_QUIZ_QUESTIONS[0]["question"], html)
        self.assertIn('name="question_0"', html)
        self.assertIn('name="question_4"', html)
        self.assertIn("A", html)
        self.assertIn("D", html)

    def test_demo_scenario_result_shows_expected_percentage(self):
        material_id = self._login_and_create_material()
        quiz_id = self._create_quiz(
            material_id,
            questions=SAMPLE_QUIZ_QUESTIONS,
            completed=1,
            score=DEMO_SCENARIO_EXPECTED_SCORE,
            student_answers=DEMO_SCENARIO_ANSWERS
        )

        response = self.client.get(f"/quizzes/{quiz_id}/result")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("80%", html)
        self.assertIn("You answered 4", html)
        self.assertNotIn("Unanswered", html)

    def test_result_page_handles_missing_student_answers(self):
        material_id = self._login_and_create_material()
        quiz_id = self._create_quiz(
            material_id,
            questions=SAMPLE_QUIZ_QUESTIONS,
            completed=1,
            score=0,
            student_answers=None
        )

        response = self.client.get(f"/quizzes/{quiz_id}/result")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("0%", html)
        self.assertIn("Unanswered", html)

    def test_result_page_handles_zero_question_count(self):
        material_id = self._login_and_create_material()
        quiz_id = self._create_quiz(
            material_id,
            questions=[],
            completed=1,
            score=0,
            student_answers=[]
        )

        response = self.client.get(f"/quizzes/{quiz_id}/result")
        self.assertEqual(response.status_code, 200)
        self.assertIn("0%", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
