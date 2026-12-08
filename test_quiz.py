import unittest
from app import validate_and_score_quiz, MAX_QUIZ_ATTEMPTS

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
        user_answers = [1, 2, 0, 2, 0]
        is_valid, _, score = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            user_answers
        )
        self.assertTrue(is_valid)
        self.assertEqual(score, 4)

    def test_missing_answer_rejected(self):
        invalid_answers = [1, None, 0, 2, 2]
        is_valid, error_msg, score = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            invalid_answers
        )
        self.assertFalse(is_valid)
        self.assertIn("Soru 2", error_msg)
        self.assertEqual(score, 0)

    def test_out_of_range_option_rejected(self):
        invalid_answers = [1, 2, 5, 2, 2]
        is_valid, error_msg, score = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            invalid_answers
        )
        self.assertFalse(is_valid)
        self.assertIn("Soru 3", error_msg)
        self.assertEqual(score, 0)

    def test_max_retry_limit_configured(self):
        self.assertEqual(MAX_QUIZ_ATTEMPTS, 3)


if __name__ == "__main__":
    unittest.main()