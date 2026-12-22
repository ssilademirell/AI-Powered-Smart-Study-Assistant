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
            call(model=ai_service.MODEL, contents="Explain rollback.", config=None),
            call(model=ai_service.QUIZ_MODEL, contents="Explain rollback.", config=None),
        ])


if __name__ == "__main__":
    unittest.main()
