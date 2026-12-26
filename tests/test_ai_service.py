import importlib
import os
import unittest
from types import SimpleNamespace
from unittest.mock import call, patch


class ServiceUnavailable(Exception):
    code = 503


class AiServiceTests(unittest.TestCase):
    def test_text_response_falls_back_when_primary_model_is_unavailable(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test-key"}), patch("dotenv.load_dotenv"):
            ai_service = importlib.import_module("ai_service")

        with patch.object(ai_service, "client") as client:
            generate = client.models.generate_content
            generate.side_effect = [ServiceUnavailable(), SimpleNamespace(text="Rollback undoes changes.")]

            result = ai_service.generate_ai_response("Explain rollback.")

        self.assertEqual(result, "Rollback undoes changes.")
        self.assertEqual(generate.call_args_list, [
            call(
                model=ai_service.MODEL,
                contents="Explain rollback.",
                config={"http_options": {"timeout": ai_service.FALLBACK_TIMEOUT_MS}},
            ),
            call(model=ai_service.QUIZ_MODEL, contents="Explain rollback.", config=None),
        ])

    def test_only_the_model_with_a_backup_gets_the_short_deadline(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test-key"}), patch("dotenv.load_dotenv"):
            ai_service = importlib.import_module("ai_service")

        with patch.object(ai_service, "client") as client:
            generate = client.models.generate_content
            generate.side_effect = [ServiceUnavailable(), SimpleNamespace(text="{}")]

            ai_service.generate_ai_response("Make a quiz.", raw=True)

        first, second = generate.call_args_list
        self.assertEqual(first.kwargs["model"], ai_service.QUIZ_MODEL)
        self.assertEqual(first.kwargs["config"]["response_mime_type"], "application/json")
        self.assertEqual(first.kwargs["config"]["http_options"], {"timeout": ai_service.FALLBACK_TIMEOUT_MS})
        self.assertEqual(second.kwargs["model"], ai_service.MODEL)
        self.assertEqual(second.kwargs["config"], {"response_mime_type": "application/json"})


if __name__ == "__main__":
    unittest.main()
