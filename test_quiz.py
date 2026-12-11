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
        self.assertIn("Soru 2", error_msg)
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
        self.assertIn("Soru 3", msg_high)
        self.assertEqual(score_high, 0)

        negative_option = [1, -1, 0, 2, 2]
        is_valid_neg, msg_neg, score_neg = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            negative_option
        )
        self.assertFalse(is_valid_neg)
        self.assertIn("Soru 2", msg_neg)
        self.assertEqual(score_neg, 0)

    def test_boolean_option_rejected(self):
        bool_answers = [True, 2, 0, 2, 2]
        is_valid, msg, score = validate_and_score_quiz(
            SAMPLE_QUIZ_QUESTIONS,
            bool_answers
        )
        self.assertFalse(is_valid)
        self.assertIn("Soru 1", msg)
        self.assertEqual(score, 0)

    def test_max_retry_limit_configured(self):
        self.assertEqual(MAX_QUIZ_ATTEMPTS, 3)


if __name__ == "__main__":
    unittest.main()